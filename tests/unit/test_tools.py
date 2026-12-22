"""SAP-only tool registry ve temel is kurali testleri."""

from __future__ import annotations

import json
import zipfile

import pytest

from robotics_agent.tools import execute_tool, load_all_tools
from robotics_agent.tools.registry import REGISTRY


@pytest.fixture(autouse=True)
def _tools_loaded():
    load_all_tools()


def run(name: str, ctx, **kwargs) -> dict:
    payload, is_error = execute_tool(name, kwargs, ctx)
    assert not is_error, f"{name} hata dondurdu: {payload}"
    return json.loads(payload)




def test_every_tool_schema_and_risk_contract_is_valid():
    for spec in REGISTRY.values():
        schema = spec.input_schema
        assert schema["type"] == "object", spec.name
        assert "properties" in schema, spec.name
        for required in schema.get("required", []):
            assert required in schema["properties"], f"{spec.name}: {required}"
        assert len(spec.description) > 60
        assert spec.result_token_budget > 0
        if spec.risk_tier.is_mutating:
            assert spec.required_scopes
            assert spec.approval_policy != "none"
            assert spec.idempotent








def test_vendor_comparison_is_tco_ranked(ctx):
    result = run("sap_compare_vendors", ctx, material_id="ROB-6AX-20-1800", quantity=5)
    tcos = [row["total_cost_of_ownership"] for row in result["candidates"]]
    assert tcos == sorted(tcos)
    assert any(row["quality_cost"] > 0 for row in result["candidates"])


def test_pr_prepare_validates_without_writing(ctx):
    result = run(
        "sap_pr_prepare",
        ctx,
        items=[{"material_id": "SFT-SCN-270", "quantity": 1, "delivery_date": "2026-08-05"}],
        header_text="Test talebi",
    )
    assert result["written_to_sap"] is False
    assert result["payload_sha256"]
    assert result["diff"]
    assert result["findings"]








def test_sap_report_metni_excel_formulu_veya_url_yapmaz(ctx):
    result = run(
        "sap_generate_report",
        ctx,
        title="Guvenli Excel",
        format="xlsx",
        tables=[{
            "name": "Veri",
            "columns": ["Deger"],
            "rows": [["=1+1"], ["https://example.invalid/click"]],
        }],
        filename="sap_safe_strings",
    )

    with zipfile.ZipFile(result["created_files"][0]) as archive:
        worksheets = "".join(
            archive.read(name).decode("utf-8")
            for name in archive.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        )
        assert "<f>" not in worksheets
        assert "<hyperlink" not in worksheets
