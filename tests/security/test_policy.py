"""Politika kapisi: yetki, org kapsami, risk ve onay."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from certaops.contracts import (
    ORG_WILDCARD,
    SCOPE_PR_APPROVE,
    SCOPE_PR_WRITE,
    SCOPE_SAP_PREPARE,
    SCOPE_SAP_READ,
    ActorContext,
    ExecutionContext,
    RiskTier,
)
from certaops.core import (
    OBLIGATION_IDEMPOTENCY,
    OBLIGATION_READ_AFTER_WRITE,
    ApprovalStore,
    OrgDefaults,
    PolicyDecisionPoint,
    agent_catalogue,
    approval_payload_for,
    get_state_db,
)
from certaops.core.approvals import ApprovalError, require_approver_org_scope
from certaops.privacy import HANDOFF_FIELD_ALLOWLIST
from certaops.risk import (
    READ_ONLY,
    ImpactProfile,
    ImpactSignals,
    MutationKind,
    Reversibility,
    score_impact,
)
from certaops.sap import build_backend
from certaops.tools import REGISTRY, ToolContext, execute_tool, load_all_tools


class _Spec:
    """Test icin minimal tool sozlesmesi."""

    def __init__(
        self,
        *,
        name="sap_pr_submit",
        risk_tier=RiskTier.R3,
        required_scopes=(SCOPE_PR_WRITE,),
        approval_policy="always",
        idempotent=True,
    ) -> None:
        self.name = name
        self.risk_tier = risk_tier
        self.required_scopes = required_scopes
        self.approval_policy = approval_policy
        self.approve_scope = SCOPE_PR_APPROVE
        self.idempotent = idempotent


@pytest.fixture
def store(tmp_path) -> ApprovalStore:
    return ApprovalStore(get_state_db(tmp_path / "state.sqlite3"), default_ttl_minutes=30)


@pytest.fixture
def pdp(store) -> PolicyDecisionPoint:
    return PolicyDecisionPoint(approvals=store, forced_dry_run=False, approval_threshold=25_000.0)


def _execution(actor: ActorContext) -> ExecutionContext:
    return ExecutionContext(actor=actor, system_alias="S4-TEST", dry_run=False)


# --- Deny by default -------------------------------------------------------


def test_missing_scope_is_denied(pdp, engineer):
    # ENGINEER'in sap.pr.write kapsami yok.
    decision = pdp.evaluate(_Spec(), {}, _execution(engineer))
    assert decision.denial_code == "MISSING_SCOPE"
    assert SCOPE_PR_WRITE in decision.missing_scopes


# --- Onay ------------------------------------------------------------------
def test_r3_without_approval_is_denied(pdp, purchaser):
    decision = pdp.evaluate(_Spec(), {"items": []}, _execution(purchaser))
    assert decision.denial_code == "APPROVAL_REQUIRED"


def test_valid_approval_allows_and_sets_obligations(pdp, store, purchaser, approver):
    arguments = {"items": [{"material_id": "X", "quantity": 1}]}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
        requested_by=purchaser.subject,
    )
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    assert decision.allowed
    assert decision.requires(OBLIGATION_READ_AFTER_WRITE)
    assert decision.requires(OBLIGATION_IDEMPOTENCY)


def test_approval_is_bound_to_payload(pdp, store, purchaser, approver):
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for({"items": [{"material_id": "X", "quantity": 1}]}),
        tenant="100",
        approvers=[approver],
    )
    # Miktar degistirildi: ayni onay kullanilamaz.
    decision = pdp.evaluate(
        _Spec(),
        {"items": [{"material_id": "X", "quantity": 99}], "approval_id": record.approval_id},
        _execution(purchaser),
    )
    assert decision.denial_code == "APPROVAL_INVALID"
    assert "payload" in " ".join(decision.reasons).lower()


def test_consumed_approval_cannot_be_replayed(pdp, store, purchaser, approver):
    arguments = {"items": [{"material_id": "X", "quantity": 1}]}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
    )
    store.consume(record.approval_id, execution_id="exec-1")
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    # Tuketilmis onay ayri bir koda ayrilir: cagirici basarili bir yazmayi
    # tekrar deniyor olabilir; dogru yonlendirme mutabakattir, yeni onay degil.
    assert decision.denial_code == "APPROVAL_CONSUMED"
    assert "kullanildi" in " ".join(decision.reasons)
    assert "sap_reconcile_execution" in decision.as_error()["remediation"]


def test_sod_blocks_self_approval(pdp, store, approver):
    """Onaylayan kisi ayni islemi yurutemez."""
    executor = ActorContext(
        subject=approver.subject,
        tenant="100",
        roles=("APPROVER", "PURCHASER"),
        plants=frozenset({"1100"}),
    )
    arguments = {"items": []}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
    )
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(executor)
    )
    assert decision.denial_code == "APPROVAL_INVALID"
    assert "SoD" in " ".join(decision.reasons)


def test_r4_requires_two_approvers(pdp, store, purchaser, approver):
    spec = _Spec(risk_tier=RiskTier.R4, approval_policy="dual")
    arguments = {"items": []}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
    )
    decision = pdp.evaluate(
        spec, {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    assert decision.denial_code == "APPROVAL_INVALID"
    assert "cift onay" in " ".join(decision.reasons)


def test_cross_tenant_approval_is_rejected(pdp, store, purchaser, approver):
    arguments = {"items": []}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="200",
        approvers=[approver],
    )
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    assert decision.denial_code == "APPROVAL_INVALID"


# --- Kayit defteri tutarliligi --------------------------------------------
def test_every_registered_mutating_tool_declares_full_contract():
    load_all_tools()
    for spec in REGISTRY.values():
        if not spec.risk_tier.is_mutating:
            continue
        assert spec.required_scopes, spec.name
        assert spec.approval_policy in {"threshold", "always", "dual"}, spec.name
        assert spec.idempotent, spec.name
        assert "idempotency_key" in spec.input_schema["properties"], spec.name


class _Spec_org:
    def __init__(
        self,
        *,
        name="sap_stock_overview",
        risk_tier=RiskTier.R0,
        required_scopes=(SCOPE_SAP_READ,),
        applies_org_defaults=True,
    ) -> None:
        self.name = name
        self.risk_tier = risk_tier
        self.required_scopes = required_scopes
        self.approval_policy = "none"
        self.approve_scope = "sap.pr.approve"
        self.idempotent = False
        self.applies_org_defaults = applies_org_defaults


@pytest.fixture
def pdp_org() -> PolicyDecisionPoint:
    return PolicyDecisionPoint(
        forced_dry_run=True,
        org_defaults=OrgDefaults(plant="1100", company_code="1000", purchasing_org="1000"),
    )


def _execution_org(actor: ActorContext) -> ExecutionContext:
    return ExecutionContext(actor=actor, system_alias="S4-TEST", dry_run=True)


@pytest.fixture
def restricted() -> ActorContext:
    """Yalniz 2200 tesisine yetkili actor.

    Sirket kodu / satinalma organizasyonu bilerek serbest birakildi; boylece
    testler tek bir degiskeni (tesis) izole eder. Sirket kodu kisiti ayri bir
    testte dogrulanir.
    """
    return ActorContext(
        subject="kisitli@firma.test",
        tenant="100",
        roles=("PURCHASER",),
        plants=frozenset({"2200"}),
        company_codes=frozenset({ORG_WILDCARD}),
        purchasing_orgs=frozenset({ORG_WILDCARD}),
        auth_method="test",
    )


# --- Ic ice alanlar ---------------------------------------------------------


def test_mixed_plants_deny_if_any_is_unauthorized(pdp_org, restricted):
    decision = pdp_org.evaluate(
        _Spec_org(
            name="sap_pr_prepare", required_scopes=(SCOPE_SAP_PREPARE,), risk_tier=RiskTier.R2
        ),
        {
            "items": [
                {"material_id": "A", "quantity": 1, "plant": "2200"},
                {"material_id": "B", "quantity": 1, "plant": "1100"},
            ]
        },
        _execution_org(restricted),
    )
    assert decision.denial_code == "ORG_SCOPE"


def test_actor_without_org_scope_is_denied_for_sap_tools(pdp_org):
    """Bos kapsam 'her sey serbest' degil, 'hicbir sey' demektir."""
    actor = ActorContext(subject="bos@firma.test", tenant="100", roles=("PURCHASER",))
    assert not actor.has_any_org_scope
    decision = pdp_org.evaluate(_Spec_org(), {"material_ids": ["X"]}, _execution_org(actor))
    assert decision.denial_code == "ORG_SCOPE"


# --- Uctan uca: gercek tool cagrisi -----------------------------------------


@pytest.mark.parametrize(
    "bare",
    [
        {"material_id": "SFT-SCN-270", "quantity": 1},
        {"material_id": "SFT-SCN-270", "quantity": 1, "plant": ""},
        # Handler yalniz `plant` anahtarini okur; `PLANT` varsayilana duser.
        {"material_id": "SFT-SCN-270", "quantity": 1, "PLANT": "2200"},
    ],
)
def test_sibling_item_plant_does_not_hide_default_plant(pdp_org, settings, restricted, bare):
    """Bir kalemin tesis vermesi, digerinin varsayilan tesisini gizleyemez.

    Sonuc kapisi (`result_org_violations`) yazmada gec kalir: karar handler'dan
    ONCE verilmelidir. Onaylayan icin de ayni kural gecerlidir.
    """
    payload = {"items": [{"material_id": "SFT-SCN-270", "quantity": 1, "plant": "2200"}, bare]}
    decision = pdp_org.evaluate(_Spec_org(), payload, _execution_org(restricted))
    assert decision.denial_code == "ORG_SCOPE"
    with pytest.raises(ApprovalError) as exc:
        require_approver_org_scope(restricted, payload, settings=settings)
    assert exc.value.code == "ORG_SCOPE"


def test_registered_sap_tools_declare_org_scope():
    """SAP verisine dokunan her tool org-scoped olmali (fail-closed varsayilan)."""
    from certaops.tools import REGISTRY

    load_all_tools()
    for spec in REGISTRY.values():
        touches_sap = SCOPE_SAP_READ in spec.required_scopes or spec.risk_tier.is_mutating
        if touches_sap:
            assert spec.applies_org_defaults, spec.name


# --- Statik taban korunur --------------------------------------------------
def test_runtime_can_never_lower_the_declared_tier():
    """Runtime degerlendirmesi tool'un bildirdigi statik risk tabanini dusuremez."""
    assessment = score_impact(READ_ONLY, ImpactSignals(), declared_tier=RiskTier.R3)
    assert assessment.runtime_tier is RiskTier.R0
    assert assessment.effective_tier is RiskTier.R3


# --- Tutar dogrulamasi -----------------------------------------------------


def test_verified_value_escalates_the_tier():
    """Dogrulanmis SAP tutari etkili risk seviyesini yukseltebilir."""
    profile = ImpactProfile(
        mutation=MutationKind.WRITE,
        reversible=Reversibility.COMPENSATING,
        financial_fields=("total_value",),
        external_commitment=True,
    )
    signals = ImpactSignals.from_arguments(profile, {"total_value": 100.0})
    before = score_impact(profile, signals, declared_tier=RiskTier.R3)
    after = score_impact(
        profile,
        signals.verified_with(total_value=2_400_000.0, currency="EUR", record_count=120),
        declared_tier=RiskTier.R3,
    )
    assert before.effective_tier is RiskTier.R3
    assert after.effective_tier is RiskTier.R4
    assert after.value_verified and after.escalated


MATERIAL = "HD-GEAR-CSF25-100"


@pytest.fixture(autouse=True)
def _tools(settings):
    object.__setattr__(settings.sap, "read_only", False)
    object.__setattr__(settings.sap, "dry_run", False)
    load_all_tools()


def _ctx(settings, actor: ActorContext) -> ToolContext:
    return ToolContext(settings=settings, sap=build_backend(settings), actor=actor)


def _items(quantity: float) -> list[dict]:
    return [{"material_id": MATERIAL, "quantity": quantity, "plant": "1100"}]


def test_verified_value_escalates_past_single_r3_approval(settings, purchaser, grant_approval):
    """Tam bulgu senaryosu: max_value'suz tek onay + milyonluk SAP tutari."""
    ctx = _ctx(settings, purchaser)
    arguments = {
        "items": _items(5_000),  # SAP fiyati ~1.180 EUR/adet -> ~5.900.000 EUR
        "header_text": "Yukseltme kapisi",
        "idempotency_key": "escalation-gate-1",
    }
    # max_value=None: onay kaydi tutar tavani tasimiyor. Eski davranista
    # `require_approval_for_value` burada None donup yazmayi geciriyordu.
    arguments["approval_id"] = grant_approval(
        ctx, tool="sap_pr_submit", arguments=arguments, max_value=None
    )

    payload, is_error = execute_tool("sap_pr_submit", arguments, ctx)
    body = json.loads(payload)

    assert is_error, f"milyonluk yazma tek R3 onayiyla gecti: {payload[:400]}"
    assert body["denial_code"] == "RISK_ESCALATED"
    assert body["effective_tier"] == "R4"
    assert body["declared_tier"] == "R3"
    assert body["total_value"] > 1_000_000
    assert not body.get("business_object_id"), "SAP'a belge yazilmis olmamali"


def test_dual_approval_clears_the_gate(settings, purchaser, approver, grant_approval):
    """Kapi mesru akisi kesmiyor: iki ayri onaylayan varsa yazma gecer."""
    ctx = _ctx(settings, purchaser)
    second = ActorContext(
        subject="ikinci.onay@firma.test",
        tenant=approver.tenant,
        roles=approver.roles,
        plants=approver.plants,
        auth_method="test",
    )
    arguments = {
        "items": _items(5_000),
        "header_text": "Cift onay",
        "idempotency_key": "escalation-gate-3",
    }
    arguments["approval_id"] = grant_approval(
        ctx,
        tool="sap_pr_submit",
        arguments=arguments,
        max_value=None,
        approvers=[approver, second],
    )

    payload, is_error = execute_tool("sap_pr_submit", arguments, ctx)
    body = json.loads(payload)

    assert not is_error, f"iki onaylayanli mesru yazma engellendi: {payload[:400]}"
    assert body.get("denial_code") != "RISK_ESCALATED"


MATERIAL_price = "HD-GEAR-CSF25-100"


def pr_items(quantity: float, net_price: float | None = None) -> list[dict]:
    item: dict = {"material_id": MATERIAL_price, "quantity": quantity, "plant": "1100"}
    if net_price is not None:
        item["net_price"] = net_price
    return [item]


# --- Uctan uca --------------------------------------------------------------


@pytest.fixture(autouse=True)
def _tools_price(settings):
    # Bu modul gelecek write paketinin fiyat/onay degismezini sinar.
    object.__setattr__(settings.sap, "read_only", False)
    load_all_tools()


def test_underdeclared_price_still_requires_approval(settings, purchaser):
    """Esigi asan talep, dusuk fiyat bildirilerek onaysiz gecemez."""
    from certaops.sap import build_backend
    from certaops.tools import ToolContext

    object.__setattr__(settings.sap, "dry_run", False)
    ctx = ToolContext(settings=settings, sap=build_backend(settings), actor=purchaser)

    payload, is_error = execute_tool(
        "sap_pr_submit",
        {
            "items": pr_items(50, net_price=1.0),
            "header_text": "Dusuk beyan denemesi",
            "idempotency_key": "guard-underdeclared",
        },
        ctx,
    )
    body = json.loads(payload)

    assert is_error, f"dusuk fiyat beyani esigi atlatti: {payload[:300]}"
    assert body["denial_code"] in {
        "APPROVAL_REQUIRED",
        "APPROVAL_SCOPE_EXCEEDED",
        "APPROVAL_INVALID",
        # SAP fiyatlandirmasi tutari R4'e cikardiginda yukseltme kapisi onay
        # kapisindan once devreye girer; korunan ozellik ayni: yazma olmaz.
        "RISK_ESCALATED",
    }
    assert not body.get("business_object_id"), "SAP'a belge yazilmis olmamali"


def _declared_pairs() -> list[tuple[str, str]]:
    return sorted(
        {
            (spec["agent"], target)
            for spec in agent_catalogue()
            for target in spec.get("handoff_targets", [])
        }
    )


def test_bildirilen_her_devir_cifti_allowlistte_tanimli():
    """Katalogdaki her `handoff_targets` girdisinin karsiligi olmali."""
    eksik = [pair for pair in _declared_pairs() if pair not in HANDOFF_FIELD_ALLOWLIST]
    assert eksik == [], (
        "Allowlist'te tanimsiz devir cifti var; bu ciftler fail-closed yedege "
        f"duser ve is nesnesi kimliklerini sessizce dusurur: {eksik}"
    )


def test_expired_approval_is_rejected(store, purchaser, approver):
    pdp = PolicyDecisionPoint(approvals=store, forced_dry_run=False)
    arguments = {"items": []}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
        ttl_minutes=1,
    )
    # Kaydin suresini elle gecmise cek.
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    with store._db.write() as conn:  # noqa: SLF001 - testte dogrudan durum kurgusu
        conn.execute(
            "UPDATE approvals SET expires_at = ? WHERE approval_id = ?", (past, record.approval_id)
        )
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    assert decision.denial_code == "APPROVAL_INVALID"


def test_read_only_gate_denies_writes_before_the_handler(store, purchaser):
    """Arka uctaki kilitlerden bagimsiz: yazma daha kapida durur."""
    pdp = PolicyDecisionPoint(approvals=store, forced_dry_run=False, read_only=True)
    assert (
        pdp.evaluate(_Spec(), {"items": []}, _execution(purchaser)).denial_code == "READ_ONLY_MODE"
    )
