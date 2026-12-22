"""Provider egress ve terminal durumlari icin runtime guvenlik testleri."""

from __future__ import annotations

import json

from certaops.providers import FakeModelProvider, FunctionCall, ModelResponse
from certaops.runtime import SAPAgentRuntime


def _disable_direct_answers(settings) -> None:
    object.__setattr__(settings.agent, "direct_answers_enabled", False)


def test_persisted_history_is_dlp_cleaned_again_at_provider_egress(settings, purchaser) -> None:
    secret = "Bearer abcdefghijklmnopqrstuvwxyz123456"
    iban = "TR330006100519786457841326"
    provider = FakeModelProvider([ModelResponse(text="Tamam.", status="completed")])
    runtime = SAPAgentRuntime(settings, actor=purchaser, provider=provider)
    _disable_direct_answers(settings)
    # Eski veya disaridan yuklenmis oturum kaydi daha once DLP'den gecmemis
    # olabilir. Provider siniri bu kayda guvenmemelidir.
    runtime.messages = [
        {"role": "user", "content": f"Onceki secret: {secret}"},
        {
            "role": "assistant",
            "content": {
                "type": "text",
                "text": f"Onceki IBAN: {iban}",
                "authorization": "hunter2",
            },
        },
    ]

    runtime.chat("Onceki konusmayi guvenli bicimde ozetle")

    egress = json.dumps(provider.requests[0].messages, ensure_ascii=False, default=str)
    assert secret not in egress
    assert iban not in egress
    assert "hunter2" not in egress






def test_max_tokens_truncation_never_executes_partial_function_calls(
    settings, purchaser
) -> None:
    """Token siniri yuzunden kesilen yanit `status=completed` ile gelir.

    Yalniz `status`a bakan bir kontrol bunu kacirir; argumanlar yarim
    kalmis olabilecegi icin hicbir cagri calistirilmamalidir.
    """
    provider = FakeModelProvider(
        [
            ModelResponse(
                text="Kesilmis yanit.",
                function_calls=(FunctionCall("trunc-1", "sap_connection_health", {}),),
                status="completed",
                stop_reason="max_tokens",
            )
        ]
    )
    runtime = SAPAgentRuntime(settings, actor=purchaser, provider=provider)
    _disable_direct_answers(settings)

    turn = runtime.chat("Baglanti sagligini kontrol et")

    assert turn.tool_calls == []
    assert turn.needs_review is True
    assert turn.stop_reason == "max_tokens"
    assert "tamamlanmis sayilmadi" in turn.text
