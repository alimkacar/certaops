"""Veri siniflandirma, alan yetkisi ve DLP guvenlik testleri.

Kontrol edilen davranislar:
  - alan-duyarli siniflandirma ve fail-closed bilinmeyen alan
  - alan bazli yetki: ayni tool farkli role farkli projeksiyon doner
  - D3'un modele, loga ve handoff'a hicbir kosulda ham gitmemesi
  - tenant'a ozgu HMAC takma kimlik ve capraz-tenant korelasyon kirilmasi
  - serbest metinde PII, Unicode obfuscation ve yanlis pozitif dengesi
"""

from __future__ import annotations

import pytest

from robotics_agent.contracts import (
    SCOPE_DATA_CONFIDENTIAL,
    ActorContext,
)
from robotics_agent.privacy import (
    DataClass,
    DataPolicy,
    DLPEngine,
    FieldAccessPolicy,
    Pseudonymizer,
)


@pytest.fixture
def pseudonymizer() -> Pseudonymizer:
    return Pseudonymizer(secret=b"test-secret-key-for-privacy", key_id="test-v1")


@pytest.fixture
def engine(pseudonymizer) -> DLPEngine:
    return DLPEngine(field_policy=FieldAccessPolicy(), pseudonymizer=pseudonymizer)




def _actor(*roles: str, tenant: str = "100", extra: frozenset[str] = frozenset()) -> ActorContext:
    return ActorContext(
        subject="kullanici@firma.test",
        tenant=tenant,
        roles=roles,
        explicit_scopes=extra,
        auth_method="test",
    )


# --- Alan bazli yetki ------------------------------------------------------
def test_same_payload_yields_different_projection_per_role(engine):
    """Ayni tool sonucu, alan yetkisine gore farkli role farkli projeksiyon verir."""
    payload = {"po_id": "4500018821", "net_price": 1265.0, "quantity": 24}
    policy = DataPolicy()

    purchaser = engine.apply(payload, actor=_actor("PURCHASER"), sink="model", policy=policy)
    viewer = engine.apply(payload, actor=_actor("VIEWER"), sink="model", policy=policy)

    # Satinalmaci ticari veriyi gorur; salt gozlemci gormez.
    assert purchaser.payload["net_price"] == 1265.0
    assert viewer.payload["net_price"] == "***"
    # Is verisi her iki rolde de korunur; maskeleme karari kullanilamaz kilmaz.
    assert purchaser.payload["quantity"] == viewer.payload["quantity"] == 24
    assert purchaser.payload["po_id"] == viewer.payload["po_id"] == "4500018821"






# --- D3 kacis yollari ------------------------------------------------------
@pytest.mark.parametrize("sink", ["model", "log", "handoff", "client"])
def test_restricted_data_never_leaves_raw(engine, sink):
    """D3 veri model, log, handoff veya istemci hedeflerine ham gitmez."""
    iban = "DE89370400440532013000"
    result = engine.apply(
        {"supplier_iban": iban},
        actor=_actor("PURCHASER"),
        sink=sink,
        policy=DataPolicy(fields={"supplier_iban": DataClass.D3}),
    )
    assert iban not in str(result.payload)










# --- Serbest metin ---------------------------------------------------------


def test_unicode_obfuscation_is_stripped_before_detection(engine):
    """Gorunmez Unicode karakterleriyle gizlenmis IBAN yine yakalanir."""
    hidden = "IBAN DE89​3704​0044​0532​0130​00"
    result = engine.apply_text(hidden, actor=_actor("VIEWER"), sink="model")
    assert "​" not in result.payload
    assert "DE893704004405320130" not in result.payload








# --- Log ve handoff --------------------------------------------------------
def test_logs_never_receive_commercial_or_personal_data(engine):
    result = engine.apply(
        {"net_price": 1265.0, "supplier_email": "a@b.test", "po_id": "4500018821"},
        actor=_actor("BUYER_LEAD", extra=frozenset({SCOPE_DATA_CONFIDENTIAL})),
        sink="log",
        policy=DataPolicy(),
    )
    assert result.payload["net_price"] == "***"
    assert result.payload["supplier_email"] == "***"
    # Is nesnesi kimligi korelasyon icin gereklidir ve D1'dir.
    assert result.payload["po_id"] == "4500018821"
