"""Gemini adaptorunun sozlesme testleri (canli anahtar gerektirmez).

SDK gercek, ag sahte: ``client`` disaridan verilir. Test edilenler
saglayiciya ozgu ve kritik olan seyler:

  * otomatik fonksiyon yurutme HER ZAMAN kapali,
  * Gemini 3'te kaldirilan orneklem parametreleri GONDERILMEZ,
  * function call/response esleme (call_id + isim) dogru,
  * thought signature korunur ama loglanmaz/audit'e yazilmaz,
  * Developer ve Vertex istemci yapilandirmalari,
  * hata siniflandirmasi (tekrar denenebilir mi).
"""

from __future__ import annotations

import pytest

pytest.importorskip("google.genai")

from certaops.providers.contracts import (  # noqa: E402
    FunctionCall,
    FunctionDeclaration,
    FunctionResult,
    ModelMessage,
    ModelRequest,
)
from certaops.providers.gemini import (  # noqa: E402
    GeminiProvider,
)


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeClient:
    def __init__(self, responses):
        self.models = FakeModels(responses)


def _response(parts, *, finish="STOP", usage=None):
    from google.genai import types

    candidate = types.Candidate(
        content=types.Content(role="model", parts=parts), finish_reason=finish
    )
    return types.GenerateContentResponse(
        candidates=[candidate],
        usage_metadata=usage
        or types.GenerateContentResponseUsageMetadata(
            prompt_token_count=120, candidates_token_count=40, thoughts_token_count=15
        ),
    )


def _provider(responses):
    client = FakeClient(responses)
    return GeminiProvider(model="gemini-3.7-flash", client=client, sleep=lambda _: None), client


REQUEST = ModelRequest(
    system="sistem talimati",
    messages=[ModelMessage(role="user", text="stok durumu")],
    functions=[
        FunctionDeclaration(
            name="sap_stock_overview",
            description="Stok",
            parameters={"type": "object", "properties": {"material_ids": {"type": "array"}}},
        )
    ],
)


# --- 5. Otomatik fonksiyon yurutme kapali -----------------------------------
def test_otomatik_fonksiyon_yurutme_her_zaman_kapali():
    """SDK bir SAP handler'ini dogrudan calistiramaz."""
    from google.genai import types

    provider, client = _provider([_response([types.Part(text="tamam")])])
    provider.generate(REQUEST)
    config = client.models.calls[0]["config"]
    assert config.automatic_function_calling.disable is True
    assert config.automatic_function_calling.maximum_remote_calls == 0






# --- 13. call_id ve function name eslemesi ---------------------------------


def test_function_response_ayni_id_ve_adla_geri_gonderilir():
    from google.genai import types

    provider, client = _provider([_response([types.Part(text="ozet")])])
    provider.generate(
        ModelRequest(
            system="s",
            messages=[
                ModelMessage(role="user", text="stok"),
                ModelMessage(
                    role="assistant",
                    function_calls=(
                        FunctionCall(id="fc-42", name="sap_stock_overview", arguments={}),
                    ),
                ),
                ModelMessage(
                    role="tool",
                    function_results=(
                        FunctionResult(
                            call_id="fc-42", name="sap_stock_overview", content='{"ok":true}'
                        ),
                    ),
                ),
            ],
        )
    )
    contents = client.models.calls[0]["contents"]
    responses = [
        part.function_response
        for content in contents
        for part in (content.parts or [])
        if part.function_response is not None
    ]
    assert len(responses) == 1
    assert responses[0].id == "fc-42"
    assert responses[0].name == "sap_stock_overview"
    assert responses[0].response == {"ok": True}


# --- Thought signature: korunur, sizmaz -------------------------------------
def test_thought_signature_korunur_ama_audit_e_yazilmaz():
    from google.genai import types

    part = types.Part(
        function_call=types.FunctionCall(id="fc-1", name="sap_stock_overview", args={})
    )
    part.thought_signature = b"gizli-imza"
    provider, _ = _provider([_response([part])])
    response = provider.generate(REQUEST)
    call = response.function_calls[0]
    assert call.provider_state == b"gizli-imza"
    # Audit ve repr sizdirmaz.
    assert "gizli-imza" not in repr(call)
    assert "provider_state" not in call.to_audit_dict()
    assert "gizli-imza" not in str(response.to_audit_dict())








# --- Streaming (opsiyonel) ---------------------------------------------------
class StreamingModels(FakeModels):
    def generate_content_stream(self, **kwargs):
        self.calls.append(kwargs)
        return iter(self.responses.pop(0))


def test_streaming_metni_parca_parca_iletir_function_call_i_sonda_verir():
    """Yarim argumanla SAP yazmasi calistirilamaz: call'lar akis bitince gelir."""
    from google.genai import types

    client = FakeClient([])
    client.models = StreamingModels(
        [
            [
                _response([types.Part(text="ilk ")]),
                _response([types.Part(text="parca")]),
                _response(
                    [
                        types.Part(
                            function_call=types.FunctionCall(
                                id="fc-9", name="sap_stock_overview", args={}
                            )
                        )
                    ]
                ),
            ]
        ]
    )
    provider = GeminiProvider(model="gemini-3.7-flash", client=client, sleep=lambda _: None)
    chunks: list[str] = []
    response = provider.generate(
        ModelRequest(
            system="s",
            messages=[ModelMessage(role="user", text="stok")],
            stream=True,
        ),
        on_text=chunks.append,
    )
    assert chunks == ["ilk ", "parca"]
    assert response.text == "ilk parca"
    assert [c.name for c in response.function_calls] == ["sap_stock_overview"]
    assert response.stop_reason == "tool_use"
