"""Phase 7 core reporting engine, dynamic field discovery & Excel export tests (P7-AC02..09)."""

from __future__ import annotations

import io
import json
import time

import openpyxl
import pytest
from openpyxl.utils import get_column_letter

from vieval_core.reporting import (
    BUILTIN_DEFAULT_14_TEMPLATE_ID,
    BUILTIN_DEFAULT_15_TEMPLATE_ID,
    BUILTIN_DEFAULT_TEMPLATE_ID,
    BUILTIN_DEFAULT_TEMPLATE_NAME,
    DEFAULT_14_HEADERS,
    DEFAULT_15_HEADERS,
    MENTOR_13_HEADERS,
    OVERFLOW_SHEET_NAME,
    ReportColumnSpec,
    ReportTemplateConfig,
    build_default_14_columns_preset,
    build_default_15_columns_preset,
    build_mentor_13_columns_preset,
    compute_run_report_metrics,
    discover_report_fields,
    extract_canonical_response_text,
    extract_verified_tool_calls,
    format_cell_value,
    format_multiturn_structured,
    format_multiturn_text,
    nearest_rank_percentile,
    normalize_report_status,
    reconstruct_overflow_payload,
    render_xlsx_bytes,
    resolve_report_table,
    resolve_verdict_bundle,
    sanitize_excel_formula,
)


def _make_sample_doc(
    *,
    case_key: str = "CASE-001",
    turn_index: int = 1,
    category: str = "DatMon",
    status: str = "PASS",
    pic: str = "Hybrid AI",
    reason: str = "Dung yeu cau",
    trace_id: str | None = "tr-ext-001",
    trace_status: str = "collected",
    latency_ms: float | None = 120.0,
    cost_usd: float | None = 0.0,
    cost_classification: str = "synthetic_zero",
    tokens_total: int | None = 150,
    extra_trace: dict | None = None,
    is_blind: bool = False,
) -> dict:
    return {
        "run": {"id": "run-1", "name": "FoodGo Run 1", "status": "completed"},
        "case": {
            "id": f"ce-{case_key}",
            "external_case_key": case_key,
            "title": f"Case {case_key}",
            "category": category,
            "section_name": category,
            "sheet_name": "OJT_Sheet_1",
            "user_id": f"u_{case_key}",
            "precond": "Nguoi dung da dang nhap",
            "metadata": {
                "user_id": f"u_{case_key}",
                "section_name": category,
                "custom_precond": "Nguoi dung da dang nhap",
                "sheet_name": "OJT_Sheet_1",
                "api_key": "sk-secret-must-strip",
            },
        },
        "turn": {
            "id": f"te-{case_key}-{turn_index}",
            "turn_index": turn_index,
            "status": "completed",
            "input_text": "Cho toi dat 2 phan bun bo Hue",
            "expected_behavior": "Xac nhan mon an va hoi dia chi giao hang",
            "attempt_count": 1,
            "latency_ms": latency_ms,
            "parse_status": "ok",
            "cost_usd": cost_usd,
            "cost_classification": cost_classification,
            "tokens_total": tokens_total,
            "is_blind_pending": is_blind,
        },
        "response": {
            "full_text": (
                "Da, quan da ghi nhan 2 phan bun bo Hue. "
                "Anh/chi cho xin dia chi giao hang a!"
            ),
            "preview": "Da, quan da ghi nhan 2 phan bun bo Hue...",
            "card_render_object": {"type": "menu_card", "items": ["Bun bo Hue"]},
            "suggestion": ["Xac nhan don", "Them tra da"],
        },
        "trace": {
            "trace_id": trace_id,
            "status": trace_status,
            "extracted": {
                "intent": "order_food",
                "model_name": "gpt-4o-mini",
                "custom_dynamic_slot": {"city": "Ha Noi", "count": 2},
                "bearer_token": "Bearer secret-should-never-appear",
                **(extra_trace or {}),
            },
        },
        "eval": {}
        if is_blind
        else {
            "hybrid_verdict": status,
            "hybrid_reason": reason,
            "hybrid_score": 0.95 if status == "PASS" else 0.2,
        },
        "qc": {"verdict": None, "reviewer": None, "reason": None},
        "verdict": {
            "status": "PENDING" if is_blind else status,
            "pic": "Đang chờ duyệt mù (Blind)" if is_blind else pic,
            "reason": "" if is_blind else reason,
            "score": None if is_blind else 0.95,
            "source": "blind_masked" if is_blind else "hybrid_ai",
            "verdict_grain": "turn",
            "is_blind_masked": is_blind,
        },
    }


def test_status_normalization_and_nearest_rank_percentiles() -> None:
    assert normalize_report_status("pass") == "PASS"
    assert normalize_report_status("failed") == "FAIL"
    assert normalize_report_status("error") == "ERROR"
    assert normalize_report_status("blocked") == "BLOCKED"
    assert normalize_report_status("uncertain") == "UNCERTAIN"
    assert normalize_report_status("cancelled") == "CANCELLED"
    assert normalize_report_status("pending") == "PENDING"
    assert normalize_report_status("not_evaluated") == "NOT_EVALUATED"
    assert normalize_report_status("excluded") == "N/A"
    assert normalize_report_status(None) == "NOT_EVALUATED"

    vals = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    assert nearest_rank_percentile(vals, 50) == 50.0
    assert nearest_rank_percentile(vals, 95) == 100.0
    assert nearest_rank_percentile(vals, 99) == 100.0
    assert nearest_rank_percentile([], 95) is None


def test_metrics_exact_denominators_zero_denom_and_honest_unknown_cost() -> None:
    # Zero evaluated items -> pass_rate is None (never 0/0 crash or fake 0%)
    unevaluated = [
        _make_sample_doc(
            case_key="C1",
            status="NOT_EVALUATED",
            cost_usd=None,
            cost_classification="unknown",
            tokens_total=None,
            trace_id=None,
            trace_status="missing",
        )
    ]
    m0 = compute_run_report_metrics(unevaluated)
    assert m0["evaluated_count"] == 0
    assert m0["pass_rate"] is None
    assert m0["cost_and_tokens"]["cost_usd"]["status"] == "unknown"
    assert m0["cost_and_tokens"]["cost_usd"]["total"] is None
    assert m0["cost_and_tokens"]["tokens"]["status"] == "unknown"
    assert m0["trace_coverage"]["coverage_rate"] == 0.0

    # Mixed statuses + partial cost
    docs = [
        _make_sample_doc(
            case_key="C1",
            category="Order",
            status="PASS",
            latency_ms=100,
            cost_usd=0.01,
            cost_classification="known",
        ),
        _make_sample_doc(
            case_key="C2",
            category="Order",
            status="FAIL",
            latency_ms=250,
            cost_usd=None,
            cost_classification="unknown",
        ),
        _make_sample_doc(
            case_key="C3",
            category="FAQ",
            status="ERROR",
            latency_ms=500,
            cost_usd=0.0,
            cost_classification="synthetic_zero",
        ),
        _make_sample_doc(
            case_key="C4",
            category="FAQ",
            status="N/A",
            latency_ms=80,
            cost_usd=0.0,
            cost_classification="synthetic_zero",
        ),
    ]
    m = compute_run_report_metrics(docs)
    assert m["total_items"] == 4
    # Evaluated denominator = PASS + FAIL + ERROR = 3 (excludes N/A)
    assert m["evaluated_count"] == 3
    assert m["pass_count"] == 1
    assert m["fail_count"] == 1
    assert m["pass_rate"] == pytest.approx(1 / 3)
    assert m["cost_and_tokens"]["cost_usd"]["status"] == "partial"
    assert m["latency_ms"]["p50"] == 100.0
    assert m["latency_ms"]["p95"] == 500.0


def test_verdict_bundle_single_winner_and_case_level_qc_label() -> None:
    # QC override on a turn row must annotate (QC cấp Case)
    bundle = resolve_verdict_bundle(
        verdict_source="qc_override_or_ai",
        row_granularity="turn",
        execution_status="completed",
        hybrid_verdict="FAIL",
        hybrid_reason="AI sai",
        hybrid_score=0.2,
        rule_verdict="FAIL",
        rule_reason="Rule sai",
        judge_verdict="FAIL",
        judge_reason="Judge sai",
        judge_score=0.2,
        qc_verdict="PASS",
        qc_reviewer="Nguyen QC",
        qc_reason="Thuc te bot tra loi dung",
        is_blind_pending=False,
    )
    assert bundle["status"] == "PASS"
    assert "Nguyen QC" in bundle["pic"]
    assert "(QC cấp Case)" in bundle["pic"]
    assert bundle["verdict_grain"] == "case_level_qc"

    # Blind pending must completely mask AI verdict/reason/score
    blind = resolve_verdict_bundle(
        verdict_source="hybrid_ai",
        row_granularity="turn",
        execution_status="completed",
        hybrid_verdict="FAIL",
        hybrid_reason="Sensitive AI fail reason",
        hybrid_score=0.1,
        rule_verdict="FAIL",
        rule_reason="Rule fail",
        judge_verdict="FAIL",
        judge_reason="Judge fail",
        judge_score=0.1,
        qc_verdict=None,
        qc_reviewer=None,
        qc_reason=None,
        is_blind_pending=True,
    )
    assert blind["status"] == "PENDING"
    assert blind["reason"] == ""
    assert blind["score"] is None
    assert blind["is_blind_masked"] is True


def test_mentor_13_columns_preset_exact_order_and_xlsx_readback() -> None:
    preset = build_mentor_13_columns_preset()
    assert [c.header for c in preset.columns] == list(MENTOR_13_HEADERS)

    docs = [
        _make_sample_doc(
            case_key="CASE-VI-01",
            reason="=SUM(A1:A5) Phản hồi đúng tiếng Việt có dấu",
        )
    ]
    table = resolve_report_table(docs, preset)
    assert table["headers"] == list(MENTOR_13_HEADERS)
    assert len(table["rows"]) == 1
    # Formula injection neutralized with leading single quote
    assert table["rows"][0][-1].startswith("'=SUM(A1:A5)")

    xlsx_bytes = render_xlsx_bytes(headers=table["headers"], rows=table["rows"])
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True)
    ws = wb["Report"]
    read_rows = list(ws.iter_rows(values_only=True))
    wb.close()

    assert list(read_rows[0]) == list(MENTOR_13_HEADERS)
    assert read_rows[1][0] == "u_CASE-VI-01"
    assert read_rows[1][9] == "tr-ext-001"
    assert read_rows[1][12].startswith("'=SUM(A1:A5)")
    assert "tiếng Việt có dấu" in read_rows[1][12]


def test_dynamic_field_discovery_finds_unknown_trace_strips_secrets_and_blind() -> None:
    docs = [
        _make_sample_doc(
            case_key="C1",
            extra_trace={"brand_new_tool_latency": 42, "nested_obj": {"score_v2": 99}},
        ),
        _make_sample_doc(case_key="C2", extra_trace={}),
    ]
    disc = discover_report_fields(
        docs,
        is_blind_active=False,
        configured_trace_fields=["trace.extracted.configured_but_missing"],
    )
    paths = {f["path"]: f for f in disc["fields"]}
    assert "trace.extracted.brand_new_tool_latency" in paths
    assert paths["trace.extracted.brand_new_tool_latency"]["non_empty_count"] == 1
    assert paths["trace.extracted.brand_new_tool_latency"]["total_scanned"] == 2
    assert "trace.extracted.nested_obj.score_v2" in paths
    assert "trace.extracted.configured_but_missing" in paths
    assert paths["trace.extracted.configured_but_missing"]["is_configured_missing"] is True

    # Secret keys must be stripped
    assert not any("api_key" in p or "bearer_token" in p for p in paths)

    # Blind mode must strip all eval.* and verdict.* paths
    disc_blind = discover_report_fields(docs, is_blind_active=True)
    blind_paths = {f["path"] for f in disc_blind["fields"]}
    assert not any(p.startswith(("eval.", "verdict.")) for p in blind_paths)


def test_formula_injection_and_overflow_sanitization() -> None:
    assert sanitize_excel_formula('=HYPERLINK("http://evil")').startswith("'")
    assert sanitize_excel_formula("+cmd|' /C calc'!A0").startswith("'")
    assert sanitize_excel_formula("-2+3").startswith("'")
    assert sanitize_excel_formula("@SUM(A1)").startswith("'")
    assert sanitize_excel_formula("\t=1+1").startswith("'")
    assert sanitize_excel_formula("Normal text") == "Normal text"

    # >32,767-char payload is NOT blindly truncated; flagged for _Payload_Overflow
    huge = "x" * 35_000
    val, is_ovf = format_cell_value(huge)
    assert is_ovf is True
    assert len(val) == 35_000


def test_excel_professional_styling_widths_native_numbers_leading_zeros_and_json_overflow() -> None:
    nested_card = {
        "type": "order_summary",
        "title": "Đơn hàng Bún bò Huế\nGiao nhanh",
        "items": [{"name": "Bún bò đặc biệt", "qty": 2, "price": 60000, "spicy": True}],
        "nested": {"district": "Cầu Giấy", "escapes": 'quote"and\\slash'},
    }
    oversize_json = {
        "kind": "full_span_tree",
        "note": "Tiếng Việt có dấu",
        "spans": [{"idx": i, "payload": "dữ_liệu_trace_" * 20} for i in range(130)],
    }
    raw_oversize_expected = json.dumps(
        oversize_json, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    assert len(raw_oversize_expected) > 32_767

    doc = _make_sample_doc(
        case_key="00123",
        status="PASS",
        latency_ms=142.75,
        cost_usd=0.0025,
        cost_classification="known",
        tokens_total=456,
        extra_trace={"oversize_blob": oversize_json},
    )
    doc["case"]["user_id"] = "00123"
    doc["response"]["card_render_object"] = nested_card

    cfg = ReportTemplateConfig(
        name="Executive Styled Test",
        builder_mode="custom",
        columns=[
            ReportColumnSpec(
                key="uid", header="user_id", field_path="case.user_id", formatter="text"
            ),
            ReportColumnSpec(
                key="lat", header="Latency (ms)", field_path="turn.latency_ms", formatter="number"
            ),
            ReportColumnSpec(
                key="tok", header="Total Tokens", field_path="turn.tokens_total", formatter="number"
            ),
            ReportColumnSpec(
                key="cost", header="Cost (USD)", field_path="turn.cost_usd", formatter="number"
            ),
            ReportColumnSpec(
                key="st",
                header="eval_final_status",
                field_path="verdict.status",
                formatter="status",
            ),
            ReportColumnSpec(
                key="card",
                header="card_render_object",
                field_path="response.card_render_object",
                formatter="json",
            ),
            ReportColumnSpec(
                key="ovf",
                header="oversize_trace_json",
                field_path="trace.extracted.oversize_blob",
                formatter="json",
            ),
        ],
    )
    table = resolve_report_table([doc], cfg)
    xlsx_bytes = render_xlsx_bytes(
        headers=table["headers"],
        rows=table["rows"],
        column_specs=table["column_specs"],
    )

    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=False)
    ws = wb["Report"]

    # 1. Header single-line wrap=False, contrast style, height, and filter-aware widths
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:G2"
    assert ws.row_dimensions[1].height == 28
    for col_idx, header in enumerate(table["headers"], start=1):
        h_cell = ws.cell(row=1, column=col_idx)
        assert h_cell.value == header
        assert not h_cell.alignment.wrap_text
        assert h_cell.font.bold is True
        assert h_cell.font.color.rgb.endswith("FFFFFF")
        assert h_cell.fill.start_color.rgb.endswith("18181B")
        width = ws.column_dimensions[get_column_letter(col_idx)].width
        assert width >= len(header) + 6

    # 2. Leading-zero ID preserved as text '@'
    uid_cell = ws.cell(row=2, column=1)
    assert uid_cell.value == "00123"
    assert uid_cell.number_format == "@"

    # 3. Native numeric cells (float/int, NOT str!)
    lat_cell = ws.cell(row=2, column=2)
    tok_cell = ws.cell(row=2, column=3)
    cost_cell = ws.cell(row=2, column=4)
    assert isinstance(lat_cell.value, float) and lat_cell.value == pytest.approx(142.75)
    assert isinstance(tok_cell.value, int) and tok_cell.value == 456
    assert isinstance(cost_cell.value, float) and cost_cell.value == pytest.approx(0.0025)

    # 4. Semantic status cell fill + text preserved
    st_cell = ws.cell(row=2, column=5)
    assert st_cell.value == "PASS"
    assert st_cell.fill.start_color.rgb.endswith("DCFCE7")
    assert st_cell.font.color.rgb.endswith("166534")

    # 5. Valid nested Unicode JSON deep equality (zero double-encoding)
    card_cell = ws.cell(row=2, column=6)
    assert json.loads(card_cell.value) == nested_card

    # 6. >32,767-char payload stored in _Payload_Overflow with valid JSON ref & SHA-256 round-trip
    assert OVERFLOW_SHEET_NAME in wb.sheetnames
    ovf_cell = ws.cell(row=2, column=7)
    ovf_ref = json.loads(ovf_cell.value)
    assert ovf_ref["_overflow"] is True
    assert ovf_ref["sheet"] == OVERFLOW_SHEET_NAME
    assert ovf_ref["chunks"] >= 2
    reconstructed = reconstruct_overflow_payload(wb, ovf_cell.value)
    assert json.loads(reconstructed) == oversize_json
    wb.close()


@pytest.mark.parametrize("force_write_only", [False, True])
def test_overflow_boundary_formula_and_error_literal_cells_both_modes(
    force_write_only: bool,
) -> None:
    """P1 AC04: verify '=...' at 30k, '#N/A' at 60k & ordinary '#N/A' stay literal 's'."""
    import zipfile

    # Build valid JSON whose 30k chunk 2 starts with '=' and 60k chunk 3 starts with '#N/A'
    prefix = '{"a":"'
    pad1 = "A" * (30_000 - len(prefix))
    chunk2_body = "=SUM(A1:A5)" + ("B" * (30_000 - len("=SUM(A1:A5)")))
    chunk3_body = "#N/A\nTiếng Việt\x00\x07\x1b"
    hostile_obj = {"a": pad1 + chunk2_body + chunk3_body}

    json_str = json.dumps(hostile_obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert json_str[30_000:].startswith("=SUM(A1:A5)")
    assert json_str[60_000:].startswith("#N/A")

    xlsx_bytes = render_xlsx_bytes(
        headers=["#N/A", "error_literal", "hostile_overflow", "native_num", "raw_ctrl"],
        rows=[["#N/A", "#REF!", json_str, 42.5, "plain\x00\x07\x1btext"]],
        force_write_only=force_write_only,
    )

    # 1. Inspect raw worksheet XML inside .xlsx ZIP: ZERO <f> tags and ZERO t="e" cells
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        sheet_xmls = [
            zf.read(name).decode("utf-8")
            for name in zf.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        ]
        assert len(sheet_xmls) == 2
        for xml in sheet_xmls:
            assert "<f>" not in xml and "<f " not in xml
            assert 't="e"' not in xml

    # 2. Load back with openpyxl and assert data_type never 'f' or 'e' in any sheet
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=False)
    for ws_name in wb.sheetnames:
        ws_cur = wb[ws_name]
        for row in ws_cur.iter_rows():
            for cell in row:
                assert cell.data_type not in {"f", "e"}, (
                    f"{ws_name}!{cell.coordinate} data_type={cell.data_type!r} val={cell.value!r}"
                )

    ws = wb["Report"]
    assert ws.cell(row=1, column=1).value == "#N/A"
    assert ws.cell(row=1, column=1).data_type == "s"
    assert ws.cell(row=2, column=1).value == "#N/A"
    assert ws.cell(row=2, column=1).data_type == "s"
    assert ws.cell(row=2, column=2).value == "#REF!"
    assert ws.cell(row=2, column=2).data_type == "s"
    assert isinstance(ws.cell(row=2, column=4).value, float)
    assert ws.cell(row=2, column=4).value == pytest.approx(42.5)

    # 3. Verify exact SHA-256 + JSON deep equality reconstruction from _Payload_Overflow
    ws_ovf = wb[OVERFLOW_SHEET_NAME]
    assert ws_ovf.cell(row=3, column=9).value.startswith("=SUM(A1:A5)")
    assert ws_ovf.cell(row=3, column=9).data_type == "s"
    assert ws_ovf.cell(row=4, column=9).value.startswith("#N/A")
    assert ws_ovf.cell(row=4, column=9).data_type == "s"

    assert ws.cell(row=2, column=5).value == "plain\\u0000\\u0007\\u001btext"
    assert ws.cell(row=2, column=5).data_type == "s"

    reconstructed = reconstruct_overflow_payload(wb, ws.cell(row=2, column=3).value)
    assert json.loads(reconstructed) == hostile_obj
    wb.close()


@pytest.mark.parametrize("row_count", [100, 1000])
def test_scale_streaming_xlsx_100_and_1000_rows(row_count: int) -> None:
    preset = build_mentor_13_columns_preset()
    custom_cfg = ReportTemplateConfig(
        name="Scale Custom",
        builder_mode="expanded_13_plus",
        columns=[
            *preset.columns,
            ReportColumnSpec(
                key="intent",
                header="Detected Intent",
                field_path="trace.extracted.intent",
            ),
        ],
    )
    docs = [_make_sample_doc(case_key=f"SCALE-{i:04d}") for i in range(row_count)]
    t0 = time.perf_counter()
    table = resolve_report_table(docs, custom_cfg)
    xlsx_bytes = render_xlsx_bytes(headers=table["headers"], rows=table["rows"])
    elapsed = time.perf_counter() - t0

    assert elapsed < 15.0
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True)
    ws = wb["Report"]
    rows_read = list(ws.iter_rows(values_only=True))
    wb.close()
    assert len(rows_read) == row_count + 1
    assert rows_read[0][-1] == "Detected Intent"
    assert rows_read[-1][0] == f"u_SCALE-{row_count - 1:04d}"


def test_default_14_columns_preset_includes_actual_tool_calls() -> None:
    preset15 = build_default_15_columns_preset()
    assert BUILTIN_DEFAULT_TEMPLATE_ID == BUILTIN_DEFAULT_15_TEMPLATE_ID
    assert BUILTIN_DEFAULT_15_TEMPLATE_ID == "builtin:default_15_columns"
    assert BUILTIN_DEFAULT_TEMPLATE_NAME == "Mặc định"
    assert preset15.name == "Mặc định"
    assert preset15.builder_mode == "default_15"
    assert len(preset15.columns) == 15
    assert [c.header for c in preset15.columns] == list(DEFAULT_15_HEADERS)
    assert preset15.columns[0].key == "case_key"
    assert preset15.columns[0].field_path == "case.case_key"
    assert preset15.columns[10].key == "actual_tool_calls"

    preset14 = build_default_14_columns_preset()
    assert BUILTIN_DEFAULT_14_TEMPLATE_ID == "builtin:default_14_columns"
    assert preset14.builder_mode == "default_14"
    assert len(preset14.columns) == 14
    assert [c.header for c in preset14.columns] == list(DEFAULT_14_HEADERS)
    assert preset14.columns[9].key == "actual_tool_calls"
    assert preset14.columns[9].field_path == "trace.actual_tool_calls"


def test_extract_canonical_response_text_langflow_rest_and_unextractable() -> None:
    lf_envelope = {
        "session_id": "sess-1",
        "outputs": [
            {
                "inputs": {"input_value": "User prompt that must not be extracted"},
                "outputs": [
                    {
                        "results": {
                            "message": {
                                "text": "User prompt that must not be extracted",
                                "sender": "User",
                            }
                        }
                    },
                    {
                        "results": {
                            "message": {
                                "text": "First assistant draft",
                                "data": {"sender": "Machine", "text": "First assistant draft"},
                            }
                        }
                    },
                ],
            },
            {
                "inputs": {"input_value": "Ignored"},
                "outputs": [
                    {
                        "results": {
                            "message": {
                                "text_key": "text",
                                "data": {
                                    "sender": "Machine",
                                    "text": "Quán Sen ở Hoàn Kiếm giá 35.000đ/người.",
                                },
                                "text": "Quán Sen ở Hoàn Kiếm giá 35.000đ/người.",
                            }
                        }
                    }
                ],
            },
        ],
    }
    raw_lf = json.dumps(lf_envelope, ensure_ascii=False)
    text, status = extract_canonical_response_text(raw_lf, lf_envelope)
    assert status == "extracted_langflow"
    assert text == "Quán Sen ở Hoàn Kiếm giá 35.000đ/người."
    assert not text.startswith("{")

    rest_obj = {"data": {"reply": "Xin chào từ REST API"}}
    r_text, r_status = extract_canonical_response_text(json.dumps(rest_obj), rest_obj)
    assert r_status == "extracted_rest_json"
    assert r_text == "Xin chào từ REST API"

    p_text, p_status = extract_canonical_response_text("Plain chatbot answer", None)
    assert p_status == "extracted_plain_text"
    assert p_text == "Plain chatbot answer"

    unknown_obj = {
        "session_id": "s1",
        "outputs": [{"inputs": {"input_value": "hi"}, "outputs": []}],
    }
    u_text, u_status = extract_canonical_response_text(json.dumps(unknown_obj), unknown_obj)
    assert u_status == "unextractable_envelope"
    assert u_text == ""


def test_extract_verified_tool_calls_order_repetition_and_missing_trace() -> None:
    trace_with_tools = {
        "full_trace": {
            "spans": [
                {
                    "name": "FoodGo Gemini Agent",
                    "outputs": {
                        "agent_result": {
                            "data": {
                                "trace": {
                                    "tools_called": [
                                        {"tool": "search_restaurants", "path": "/search"},
                                        {"tool": "check_menu", "path": "/menu"},
                                        {"tool": "search_restaurants", "path": "/search"},
                                    ]
                                }
                            }
                        }
                    },
                }
            ]
        }
    }
    tools, st = extract_verified_tool_calls(trace_with_tools, trace_status="collected")
    assert st == "verified_trace"
    assert tools == ["search_restaurants", "check_menu", "search_restaurants"]

    trace_empty = {
        "full_trace": {
            "spans": [
                {
                    "name": "FoodGo Gemini Agent",
                    "outputs": {"agent_result": {"data": {"trace": {"tools_called": []}}}},
                }
            ]
        }
    }
    empty_tools, empty_st = extract_verified_tool_calls(trace_empty, trace_status="collected")
    assert empty_st == "verified_trace"
    assert empty_tools == []

    unk_tools, unk_st = extract_verified_tool_calls({}, trace_status="missing")
    assert unk_st == "unknown_missing_trace"
    assert unk_tools is None


def test_multiturn_alignment_helpers_single_vs_multi() -> None:
    assert format_multiturn_text([(1, "Tìm quán phở")]) == "Tìm quán phở"
    assert format_multiturn_text([(1, "Tìm quán phở"), (2, ""), (3, "Đặt 1 phần")]) == (
        "[Turn 1] Tìm quán phở\n[Turn 2] —\n[Turn 3] Đặt 1 phần"
    )
    assert format_multiturn_text([(1, ""), (2, None)]) == ""

    assert format_multiturn_structured([(1, ["search_restaurants"])]) == ["search_restaurants"]
    multi_struct = format_multiturn_structured(
        [(1, ["search_restaurants"]), (2, []), (3, ["get_saved_addresses"])],
        preserve_empty_lists=True,
    )
    assert multi_struct == [
        {"turn_index": 1, "value": ["search_restaurants"]},
        {"turn_index": 2, "value": []},
        {"turn_index": 3, "value": ["get_saved_addresses"]},
    ]
    assert format_multiturn_structured([(1, None), (2, None)], preserve_empty_lists=True) is None


def test_f01_verified_tool_calls_strict_status_no_fabrication_and_no_dup() -> None:
    # 1. Collected trace with NO explicit tool-recording field -> None (unknown), NOT []
    val, st = extract_verified_tool_calls(
        {"observed_response": "hello", "full_trace": {"spans": [{"name": "Chat Output"}]}},
        trace_status="collected",
    )
    assert val is None
    assert st == "unknown_no_tool_evidence"

    # 2. Unverified/missing trace status must NOT accept trace-derived tool lists
    val2, st2 = extract_verified_tool_calls(
        {"actual_tool_calls": ["search_restaurants"]},
        trace_status="missing",
    )
    assert val2 is None
    assert st2 == "unknown_missing_trace"

    # 3. Authoritative tools_called list + TOOL span for same turn must NOT duplicate
    dual_trace = {
        "full_trace": {
            "spans": [
                {
                    "id": "sp-agent",
                    "name": "Agent",
                    "outputs": {
                        "agent_result": {
                            "data": {"trace": {"tools_called": [{"tool": "search_restaurants"}]}}
                        }
                    },
                },
                {"id": "sp-tool-1", "name": "search_restaurants", "type": "tool"},
            ]
        }
    }
    val3, st3 = extract_verified_tool_calls(dual_trace, trace_status="collected")
    assert st3 == "verified_trace"
    assert val3 == ["search_restaurants"]

    # 4. TOOL spans dedup by span id while preserving true repeats (distinct span ids)
    span_only = {
        "full_trace": {
            "spans": [
                {"id": "sp-1", "name": "search_restaurants", "type": "tool"},
                {"id": "sp-1", "name": "search_restaurants", "type": "tool"},
                {"id": "sp-2", "name": "search_restaurants", "type": "tool"},
            ]
        }
    }
    val4, st4 = extract_verified_tool_calls(span_only, trace_status="collected")
    assert st4 == "verified_trace"
    assert val4 == ["search_restaurants", "search_restaurants"]


def test_f02_langflow_competing_outputs_whitespace_and_unextractable_preview() -> None:
    # Competing outputs: ChatOutput wins over arbitrary artifacts/tool/user & preserves whitespace
    exact_reply = "  Dòng 1\n- Mục 2\n"
    competing = {
        "outputs": [
            {
                "outputs": [
                    {
                        "component_display_name": "Chat Output",
                        "results": {
                            "message": {
                                "sender": "Machine",
                                "text": exact_reply,
                            }
                        },
                        "artifacts": {"message": "Arbitrary artifact must not win"},
                    },
                    {
                        "component_display_name": "Tool Node",
                        "results": {
                            "message": {
                                "sender": "tool",
                                "text": "Tool raw output must be ignored",
                            }
                        },
                    },
                ]
            }
        ]
    }
    txt, st = extract_canonical_response_text(json.dumps(competing), competing)
    assert st == "extracted_langflow"
    assert txt == exact_reply

    # Raw JSON artifact exists but unextractable: must NOT silently return fallback_preview as full
    unext = {"session_id": "s1", "outputs": [{"outputs": []}]}
    txt2, st2 = extract_canonical_response_text(
        json.dumps(unext),
        unext,
        fallback_preview="Truncated preview text",
    )
    assert st2 == "unextractable_envelope"
    assert txt2 == ""


def test_b02_tool_calls_no_cross_span_dup_conflicting_and_malformed() -> None:
    # Duplicate identical summaries echoed across two spans -> single list (no doubling)
    echoed_trace = {
        "full_trace": {
            "spans": [
                {
                    "name": "Agent",
                    "outputs": {
                        "agent_result": {
                            "data": {"trace": {"tools_called": [{"tool": "search_restaurants"}]}}
                        }
                    },
                },
                {
                    "name": "Output Guardrail",
                    "outputs": {
                        "guard_result": {
                            "data": {"trace": {"tools_called": [{"tool": "search_restaurants"}]}}
                        }
                    },
                },
            ]
        }
    }
    v_echo, st_echo = extract_verified_tool_calls(echoed_trace, trace_status="collected")
    assert st_echo == "verified_trace"
    assert v_echo == ["search_restaurants"]

    # Conflicting summaries across spans -> unknown (None), never merged or false []
    conflict_trace = {
        "full_trace": {
            "spans": [
                {"outputs": {"a": {"data": {"tools_called": ["search_restaurants"]}}}},
                {"outputs": {"b": {"data": {"tools_called": ["check_menu"]}}}},
            ]
        }
    }
    v_conf, st_conf = extract_verified_tool_calls(conflict_trace, trace_status="collected")
    assert v_conf is None
    assert st_conf == "conflicting_tool_evidence"

    # Malformed non-empty list -> invalid (None), NEVER false confirmed []
    v_bad, st_bad = extract_verified_tool_calls(
        {"actual_tool_calls": [{"unknown_key": 123}]},
        trace_status="collected",
    )
    assert v_bad is None
    assert st_bad == "invalid_tool_evidence"


def test_b03_format_multiturn_text_preserves_exact_whitespace() -> None:
    exact_single = "  Dòng 1\n- Mục 2\n"
    assert format_multiturn_text([(1, exact_single)]) == exact_single
    exact_multi = format_multiturn_text([(1, "  A  "), (2, "   "), (3, "B\n")])
    assert exact_multi == "[Turn 1]   A  \n[Turn 2] —\n[Turn 3] B\n"
