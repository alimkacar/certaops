"""DLP, maskeleme, sifreleme, saklama ve akis temizleme."""

from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta, timezone

import pytest

from certaops.adapters.sap import SAPError
from certaops.config import get_settings
from certaops.contracts import (
    SCOPE_DATA_CONFIDENTIAL,
    ActorContext,
)
from certaops.core import get_state_db
from certaops.observability import context as log_ctx
from certaops.observability.logging import (
    TextFormatter,
)
from certaops.observability.masking import MASK, mask_payload, mask_text
from certaops.privacy import (
    DataClass,
    DataPolicy,
    DLPEngine,
    FieldAccessPolicy,
    Pseudonymizer,
    RetentionSweeper,
    StreamSanitizer,
    build_dlp_engine,
    sanitize_for_client,
)
from certaops.security_at_rest import (
    AtRestConfigError,
    RecordCipher,
    maybe_cipher,
)
from certaops.tools import ToolContext, execute_tool, load_all_tools
from certaops.tools.registry import REGISTRY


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


@pytest.fixture
def db(tmp_path):
    return get_state_db(tmp_path / "retention.sqlite3")


def _iso(delta_minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=delta_minutes)).isoformat()


def _seed_session(db, session_id: str, *, age_minutes: int) -> None:
    with db.write() as conn:
        conn.execute(
            "INSERT INTO sessions (session_id, tenant, subject, created_at, last_seen) "
            "VALUES (?,?,?,?,?)",
            (session_id, "100", "a@firma.test", _iso(-age_minutes), _iso(-age_minutes)),
        )


def _count(db, table: str) -> int:
    return db.query_one(f"SELECT COUNT(*) AS n FROM {table}")["n"]  # noqa: S608


# --- Silme davranisi -------------------------------------------------------
def test_expired_sessions_are_purged(db):
    _seed_session(db, "eski", age_minutes=48 * 60)
    _seed_session(db, "taze", age_minutes=10)

    report = RetentionSweeper(db).sweep()
    assert report.deleted.get("session") == 1
    assert _count(db, "sessions") == 1


def test_audit_entries_are_never_purged(db):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO audit_entries (entry_hash, prev_hash, recorded_at, event, body_json) "
            "VALUES (?,?,?,?,?)",
            ("h1", "", _iso(-365 * 24 * 60), "tool.completed", "{}"),
        )
    RetentionSweeper(db).sweep()
    assert _count(db, "audit_entries") == 1


# Gercek bir SAP hata govdesinde bulunabilecek degerler.
IBAN = "TR330006100519786457841326"
EPOSTA = "muhasebe@acme-robotik.com"
VKN = "1234567890"
HASSAS = (
    f"Tedarikci V-100 (iletisim: {EPOSTA}, IBAN {IBAN}) icin odeme blokaji var. "
    f"Vergi no: {VKN} (VKN). Fatura 5105551 tutari 1.190,00 EUR."
)


@pytest.fixture(autouse=True)
def _tools():
    load_all_tools()


@pytest.fixture
def ctx(settings, purchaser) -> ToolContext:
    return ToolContext(settings=settings, actor=purchaser)


def _patch_handler(name: str, handler):
    """Bir tool'un handler'ini gecici olarak degistirir."""
    import dataclasses

    base = REGISTRY[name]
    REGISTRY[name] = dataclasses.replace(base, handler=handler)
    return base


def _restore(name: str, base) -> None:
    REGISTRY[name] = base


def _run_failing(ctx: ToolContext, exc: Exception) -> str:
    def handler(ctx, **kw):
        raise exc

    base = _patch_handler("sap_supplier_score_360", handler)
    try:
        payload, is_error = execute_tool("sap_supplier_score_360", {"vendor_ids": ["V-100"]}, ctx)
    finally:
        _restore("sap_supplier_score_360", base)
    assert is_error
    return payload


def _leaks(text: str) -> list[str]:
    return [needle for needle in (IBAN, EPOSTA, VKN) if needle in text]


# ---------------------------------------------------------------------------
# LLM02 - hata govdesi modele ham gitmemeli
# ---------------------------------------------------------------------------
def test_sap_hatasi_modele_ham_gitmez(ctx):
    payload = _run_failing(ctx, SAPError(HASSAS, code="ME_SUPPLIER_BLOCKED"))
    assert _leaks(payload) == [], f"hassas deger DLP'siz modele ulasti: {_leaks(payload)}"


# ---------------------------------------------------------------------------
# LLM05 - model cevabi zero-trust ile ele alinmali
# ---------------------------------------------------------------------------
def test_model_cevabi_istemciye_verilmeden_once_temizlenir(settings, purchaser):
    """Model ciktisi bir kullanici girdisi gibi gorulmeli (zero-trust).

    Model normalde D3 gormez ama prompt injection veya model hatasi sonucu
    cevabina hassas veri yazabilir. Son kapi burasidir.

    Dikkat: `client` sink'i `model` sink'inden **bilerek daha gevsektir**.
    Veri minimizasyonu modele uygulanir (fiyati hesaplamak icin e-postaya
    ihtiyaci yok); yetkili insan operatore uygulanmaz. Bu yuzden burada
    beklenen sey "her sey maskelensin" degil, "D3 gecmesin"dir.
    """
    from certaops.privacy import sanitize_for_client

    temiz = sanitize_for_client(
        f"Tedarikci IBAN'i {IBAN}, vergi no {VKN} (VKN).",
        actor=purchaser,
        settings=settings,
    )
    assert IBAN not in temiz, "D3 banka bilgisi istemciye ham gitmemeli"
    assert VKN not in temiz, "D3 vergi kimligi istemciye ham gitmemeli"
    assert "Tedarikci" in temiz, "is metni korunmali"


def test_yetkisiz_actor_icin_d3_tokenlestirilir(settings, purchaser):
    """PURCHASER `sap.data.restricted` tasimaz -> D3 tokenlestirilir."""
    from certaops.contracts import SCOPE_DATA_RESTRICTED
    from certaops.privacy import sanitize_for_client

    assert not purchaser.has_scope(SCOPE_DATA_RESTRICTED), "test on kosulu"
    temiz = sanitize_for_client(f"IBAN {IBAN}", actor=purchaser, settings=settings)
    assert IBAN not in temiz


@pytest.fixture
def akis_actor() -> ActorContext:
    return ActorContext(subject="a@firma.test", tenant="100", auth_method="test")


def _sanitizer(actor, **kwargs) -> StreamSanitizer:
    settings = get_settings()
    return StreamSanitizer(actor=actor, settings=settings, dlp=build_dlp_engine(settings), **kwargs)


def _topla(sanitizer: StreamSanitizer, parcalar: list[str]) -> str:
    out = "".join(sanitizer.feed(p) for p in parcalar)
    return out + sanitizer.flush()


def test_temiz_metin_bozulmadan_gecer(akis_actor):
    metin = "Malzeme HD-GEAR-CSF25-100 icin serbest stok 11 adet, emniyet stogu 18."
    assert _topla(_sanitizer(akis_actor), [metin]) == metin


# --- Regresyon: tampon sabit noktadan kesilip parcalar AYRI temizleniyordu ---
_IBAN = "TR330006100519786457841326"
_BEARER = "abcdefghijklmnopqrstuvwxyz012345"


def _tek_seferlik(metin, actor):
    return sanitize_for_client(metin, actor=actor, settings=get_settings())


def test_rastgele_bilesim_ve_bolunmeler_tek_seferlikle_ayni(akis_actor):
    """Sir, sayi ve baglam sozcuklerinin rastgele komsuluklari."""
    atomlar = [
        _IBAN,
        "TR33",
        "0006",
        "1005",
        "Bearer",
        "basic",
        _BEARER,
        "4111",
        "1111",
        "1234567890",
        "12",
        "34",
        "vergi",
        "tax",
        "no:",
        "kimlik",
        "+90",
        "(532)",
        "123",
        "a@b.com",
        "malzeme",
        "ve",
        ".",
        "-",
        ",",
        "HD-GEAR",
        "px_1234",
    ]
    rng = random.Random(20261222)
    for _ in range(600):
        metin = "".join(
            rng.choice(atomlar) + rng.choice([" ", " ", " ", "", "\n"])
            for _ in range(rng.randint(3, 25))
        )
        kesimler = sorted(rng.sample(range(len(metin) + 1), min(8, len(metin) + 1)))
        sinirlar = [0, *kesimler, len(metin)]
        parcalar = [metin[a:b] for a, b in zip(sinirlar, sinirlar[1:], strict=False)]
        sanitizer = _sanitizer(akis_actor, lookbehind=rng.choice([0, 4, 24]))
        toplam = _topla(sanitizer, parcalar)
        assert toplam == _tek_seferlik(metin, akis_actor), f"parcalar={parcalar!r}"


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
    from certaops.contracts import ActorContext, Evidence, SQLiteEvidenceStore
    from certaops.core import get_state_db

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


def test_belge_kimligi_alanlari_maskelenmez():
    row = {"po_id": "4500019014", "element_id": "4500019014", "invoice_id": "5105600123"}
    assert mask_payload({"orders": [row]}) == {"orders": [row]}


@pytest.mark.parametrize(
    "text", ["+90 532 123 45 67", "0212 555 12 34", "05321234567", "5321234567"]
)
def test_telefon_hala_maskelenir(text):
    assert mask_text(text) == MASK
    assert mask_payload({"note": text}) == {"note": MASK}


@pytest.fixture(autouse=True)
def _isolated_logging():
    """Her test kendi loglama kurulumuyla calisir ve arkasini toplar."""
    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    saved_level = root.level
    log_ctx.clear()
    yield
    log_ctx.clear()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    for handler in saved_handlers:
        root.addHandler(handler)
    root.setLevel(saved_level)


def _record(message: str, *args, level: int = logging.INFO, exc_info=None) -> logging.LogRecord:
    return logging.LogRecord(
        name="certaops.test",
        level=level,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=args,
        exc_info=exc_info,
    )


# --- Maskeleme -------------------------------------------------------------


def test_traceback_is_masked():
    try:
        raise ValueError("iletisim: ali@firma.test")
    except ValueError:
        import sys

        record = _record("patladi", level=logging.ERROR, exc_info=sys.exc_info())
    line = TextFormatter(mask=True).format(record)
    assert "ali@firma.test" not in line
    assert "ValueError" in line
