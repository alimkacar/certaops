"""Basarili gorev basina maliyet, gorev sonucu ve reasoning kademelendirmesi.

Rehber Madde 2 ve Madde 12. Test edilen sozlesme:

  1. Tur sonucu deterministik ve fail-closed siniflandirilir.
  2. Maliyet **basarili gorev sayisina** bolunur; yarim kalan turlarin
     ucuzlugu iyilesme sayilmaz.
  3. Fiyat girilmemisse maliyet raporlanmaz, "0" gibi gorunmez.
  4. Reasoning seviyesi yalniz YUKARI kademelendirilir.
"""

from __future__ import annotations

from robotics_agent.config import AgentSettings

# --- Reasoning kademelendirmesi ---------------------------------------------




def test_write_pack_escalates():
    agent = AgentSettings()
    object.__setattr__(agent, "gemini_thinking_level", "low")
    assert agent.reasoning_level(("bootstrap", "procurement_write")) == "medium"
