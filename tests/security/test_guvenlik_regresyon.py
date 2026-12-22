"""Bulgu defteri: tanımlı ama devrede olmayan güvenlik kontrolleri.

Ortak sınıf: **kapı yazılmış, ama kimse ondan geçmiyor.** Bir ayar `true`
yapılabiliyor ama hiçbir yerde okunmuyor; bir gate fonksiyonu test edilmiş
ama `src/` içinde çağıranı yok; bir tip kontrolü doğru görünüyor ama akış
değişince ölü dala dönüşmüş.

Bu testler kapıların **gerçekten akışta** olduğunu sabitler.
"""

from __future__ import annotations

import pytest

from robotics_agent.security_at_rest import (
    AtRestConfigError,
    RecordCipher,
    maybe_cipher,
)


def _key() -> bytes:
    return b"0123456789abcdef0123456789abcdef"


# --- 1. Şifreleme ayarı "açık ama etkisiz" olamaz --------------------------
def test_sifreleme_acik_ama_anahtar_yoksa_baslamaz(monkeypatch):
    """İşlevsiz bir güvenlik ayarı, olmayan bir ayardan daha kötüdür.

    `AGENT_EVIDENCE_ENCRYPTION=true` yapan operatör kayıtların diskte şifreli
    durduğunu sanıyordu; ayar hiçbir yerde okunmuyordu. Artık fail-closed.
    """
    monkeypatch.delenv("AGENT_AT_REST_KEY", raising=False)
    with pytest.raises(AtRestConfigError, match="AGENT_AT_REST_KEY"):
        maybe_cipher(True, purpose="evidence")




















def test_evidence_deposu_diske_sifreli_yazar(tmp_path):
    """Uçtan uca: SQLite dosyasında düz metin iş verisi kalmamalı."""
    from robotics_agent.contracts import ActorContext, Evidence, SQLiteEvidenceStore
    from robotics_agent.core import get_state_db

    db = get_state_db(tmp_path / "ev.sqlite3")
    actor = ActorContext(subject="a@firma.test", tenant="100", auth_method="test")
    store = SQLiteEvidenceStore(db, cipher=RecordCipher(_key(), purpose="evidence"))

    handle = store.put(
        {"vendor_name": "GIZLI-TEDARIKCI-AS"},
        actor=actor,
        tool="sap_material_360",
        evidence=Evidence(source_system="S4", source_api="test"),
    )

    raw = (tmp_path / "ev.sqlite3").read_bytes()
    assert b"GIZLI-TEDARIKCI-AS" not in raw, "is verisi diske duz metin yazildi"
    # Sahibi yine okuyabilmeli: sifreleme erisimi degil DEPOLAMAYI degistirir.
    assert store.get(handle, actor=actor)["payload"] == {"vendor_name": "GIZLI-TEDARIKCI-AS"}
