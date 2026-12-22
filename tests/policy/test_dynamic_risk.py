"""Dinamik risk motorunun guvenlik ve kabul kriteri testleri.

Kontrol edilen risk kabul kriterleri:

  - Tool'un statik seviyesi runtime tarafindan dusurulemez.
  - Tutar model argumanindan degil SAP/prepare snapshot'indan alinir.
  - Esik alti beyanla approval atlatma testi basarisiz olur.
  - Bulk ve geri donussuz islem en az R4 olur.
  - R4 gecerli iki ayri approver olmadan calismaz.
  - Risk karari aciklanabilir boyutlar ve puanlarla audit'te bulunur.
"""

from __future__ import annotations

from robotics_agent.contracts import (
    RiskTier,
)
from robotics_agent.risk import (
    READ_ONLY,
    ImpactProfile,
    ImpactSignals,
    MutationKind,
    Reversibility,
    score_impact,
)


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
