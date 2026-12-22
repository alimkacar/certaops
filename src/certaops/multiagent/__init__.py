"""Istege bagli multi-agent katmani (orchestrator-worker), salt okunur.

Varsayilan yol tek ``SAPAgentRuntime``dir; bu paket yalnizca
``/investigate`` uzerinden ve cok alanli sorularda devreye girer.
Bkz. docs/MULTI_AGENT.md.
"""

from .orchestrator import InvestigationResult, investigate

__all__ = ["InvestigationResult", "investigate"]
