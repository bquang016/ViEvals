"""Phase 4.0 Backend API Integration Tests (CP01-CP10, P40-AC01..P40-AC33)."""

from __future__ import annotations

import base64
import io

import openpyxl
from conftest import TEST_ORIGIN, seed_user
from fastapi.testclient import TestClient

from vieval_core.synthetic_fixtures import (
    build_foodgo_synthetic_metadata_schema,
    build_foodgo_synthetic_payload_mapping,
    build_it_helpdesk_metadata_schema,
    build_it_helpdesk_payload_mapping,
    build_synthetic_foodgo_workbook_bytes,
    build_synthetic_it_helpdesk_workbook_bytes,
)
from vieval_core.workbook_profiles import (
    build_company_six_field_template_profile,
    build_helpdesk_template_profile,
)


def _login(client: TestClient, username: str, password: str) -> str:
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    r = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={"X-CSRF-Token": csrf, "Origin": TEST_ORIGIN},
    )
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def _headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Origin": TEST_ORIGIN}


def test_p40_full_api_workflow_profiles_metadata_payload_blocking_and_immutable_publish(
    client: TestClient,
) -> None:
    # Allow realistic multi-sheet XLSX artifact size in test fixture
    client.app.state.artifact_store._max_bytes = 5 * 1024 * 1024  # type: ignore[attr-defined]
    seed_user(
        client,
        username="p40_qa_user",
        email="p40_qa@synthetic.local",
        password="P40SyntheticPass!123",
    )
    csrf = _login(client, "p40_qa_user", "P40SyntheticPass!123")
    hdrs = _headers(csrf)

    # Create project & dataset
    proj = client.post(
        "/api/v1/projects",
        json={"name": "P40 QA Integration", "slug": "p40-qa-integration"},
        headers=hdrs,
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    ds = client.post(
        f"/api/v1/projects/{project_id}/datasets",
        json={"name": "FoodGo Synthetic QA", "description": "P4.0 test"},
        headers=hdrs,
    )
    assert ds.status_code == 201
    dataset_id = ds.json()["id"]

    # 1. Templates & dual synthetic mock bundles (CP10, P40-AC21)
    tpl = client.get("/api/v1/integration-prep/templates")
    assert tpl.status_code == 200
    tpl_body = tpl.json()
    assert tpl_body["foodgo_synthetic_bundle"]["target_id"] == "synthetic_foodgo_mock"
    assert tpl_body["it_helpdesk_synthetic_bundle"]["target_id"] == "synthetic_it_helpdesk_json"
    assert tpl_body["it_helpdesk_synthetic_bundle"]["requires_langfuse"] is False
    assert len(tpl_body["p7_report_columns"]) == 13

    # 2. Multi-sheet workbook inspect (CP01, P40-AC01)
    fg_b64 = base64.b64encode(build_synthetic_foodgo_workbook_bytes()).decode("ascii")
    insp = client.post(
        f"/api/v1/projects/{project_id}/workbook/inspect",
        json={"filename": "synthetic_foodgo.xlsx", "content_base64": fg_b64},
        headers=hdrs,
    )
    assert insp.status_code == 200
    assert insp.json()["sheet_names"] == ["PRECONDITIONS", "Test data", "Traceability"]

    # 3. Versioned Import Profile v1 (CP02, P40-AC03, AC04)
    prof_cfg = build_company_six_field_template_profile().model_dump()
    p1 = client.post(
        f"/api/v1/projects/{project_id}/import-profiles",
        json={"config": prof_cfg},
        headers=hdrs,
    )
    assert p1.status_code == 201
    assert p1.json()["version_number"] == 1
    profile_v1_id = p1.json()["id"]

    # 4. Versioned Metadata Schema Profile & lossless roundtrip (CP05, P40-AC09-AC12)
    meta_cfg = build_foodgo_synthetic_metadata_schema().model_dump()
    ms = client.post(
        f"/api/v1/projects/{project_id}/metadata-schemas",
        json={"schema_config": meta_cfg},
        headers=hdrs,
    )
    assert ms.status_code == 201
    schema_id = ms.json()["id"]

    rt = client.post(
        f"/api/v1/projects/{project_id}/metadata-schemas/roundtrip",
        json={"mode": "from_json_schema", "json_schema": ms.json()["json_schema"]},
        headers=hdrs,
    )
    assert rt.status_code == 200
    assert rt.json()["schema_config"]["schema_key"] == "foodgo_user_metadata_v1"

    # 5. Versioned Target Payload Mapping & Zero-Network Dry Preview (CP08, P40-AC16, AC17)
    pm_cfg = build_foodgo_synthetic_payload_mapping().model_dump()
    pm = client.post(
        f"/api/v1/projects/{project_id}/payload-mappings",
        json={"mapping_config": pm_cfg},
        headers=hdrs,
    )
    assert pm.status_code == 201
    pm_id = pm.json()["id"]

    dry = client.post(
        f"/api/v1/projects/{project_id}/payload-mappings/dry-preview",
        json={
            "mapping_id": pm_id,
            "turn_input": {"text": "Goi y bun bo nong"},
            "resolved_metadata": {
                "external_user_id": "syn_u1",
                "current_location": {"lat": 10.77, "long": 106.7, "title": "Syn D1"},
            },
            "session_policy": "new_session",
            "conversation_key": "conv_0001",
            "turn_index": 1,
        },
        headers=hdrs,
    )
    assert dry.status_code == 200
    assert dry.json()["is_valid"] is True
    assert dry.json()["network_calls_made"] == 0

    # 6. Blocking workbook draft -> allowed in draft, BLOCKED on publish (CP09, P40-AC18, AC19)
    wb_bad = openpyxl.Workbook()
    ws_bad = wb_bad.active
    assert ws_bad is not None
    ws_bad.title = "Test data"
    ws_bad.append(["id", "section_name", "custom_preconds", "custom_nlp_sample"])
    ws_bad.append(["BAD-1", "Sec", "$UNKNOWN_TOKEN", "Hello"])
    buf_bad = io.BytesIO()
    wb_bad.save(buf_bad)
    bad_b64 = base64.b64encode(buf_bad.getvalue()).decode("ascii")

    bad_commit = client.post(
        f"/api/v1/datasets/{dataset_id}/workbook/commit-draft",
        json={
            "filename": "blocking.xlsx",
            "content_base64": bad_b64,
            "import_profile_id": profile_v1_id,
            "sheet_name": "Test data",
            "header_row": 1,
            "replace_existing_cases": True,
        },
        headers=hdrs,
    )
    assert bad_commit.status_code == 200
    assert bad_commit.json()["blocking_issue_count"] >= 2
    assert bad_commit.json()["can_publish"] is False

    pub_blocked = client.post(
        f"/api/v1/datasets/{dataset_id}/publish",
        json={},
        headers=hdrs,
    )
    assert pub_blocked.status_code == 409
    assert pub_blocked.json()["error"]["code"] == "DATASET_BLOCKING_ISSUES_PRESENT"

    # 7. Clean FoodGo workbook commit & immutable publish (P40-AC02, AC20, AC26-AC31)
    good_commit = client.post(
        f"/api/v1/datasets/{dataset_id}/workbook/commit-draft",
        json={
            "filename": "synthetic_foodgo.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": profile_v1_id,
            "metadata_schema_id": schema_id,
            "payload_mapping_id": pm_id,
            "sheet_name": "Test data",
            "header_row": 1,
            "replace_existing_cases": True,
        },
        headers=hdrs,
    )
    assert good_commit.status_code == 200
    assert good_commit.json()["blocking_issue_count"] == 0
    assert good_commit.json()["can_publish"] is True
    assert good_commit.json()["source_artifact_ref_id"] is not None

    pub_ok = client.post(
        f"/api/v1/datasets/{dataset_id}/publish",
        json={},
        headers=hdrs,
    )
    assert pub_ok.status_code == 200
    pub_ver_id = pub_ok.json()["id"]
    assert pub_ok.json()["is_immutable"] is True

    # 8. Creating Import Profile v2 MUST NOT mutate published dataset snapshot (P40-AC04, AC20)
    prof_cfg_v2 = dict(prof_cfg)
    prof_cfg_v2["name"] = "Updated Profile v2"
    p2 = client.post(
        f"/api/v1/projects/{project_id}/import-profiles",
        json={"config": prof_cfg_v2},
        headers=hdrs,
    )
    assert p2.status_code == 201
    assert p2.json()["version_number"] == 2

    snap = client.get(f"/api/v1/dataset-versions/{pub_ver_id}/integration-config")
    assert snap.status_code == 200
    snap_body = snap.json()
    assert snap_body["is_immutable"] is True
    assert snap_body["frozen_snapshot"]["import_profile"]["version_number"] == 1
    assert snap_body["frozen_snapshot"]["compiled_preview"]["conversation_count"] == 2

    # 9. Independent IT Helpdesk Assistant dataset end-to-end (CP10, P40-AC21, AC33)
    ds_hd = client.post(
        f"/api/v1/projects/{project_id}/datasets",
        json={"name": "IT Helpdesk Synthetic", "description": "Independent JSON target"},
        headers=hdrs,
    )
    assert ds_hd.status_code == 201
    hd_dataset_id = ds_hd.json()["id"]

    hd_prof = client.post(
        f"/api/v1/projects/{project_id}/import-profiles",
        json={"config": build_helpdesk_template_profile().model_dump()},
        headers=hdrs,
    )
    assert hd_prof.status_code == 201
    hd_schema = client.post(
        f"/api/v1/projects/{project_id}/metadata-schemas",
        json={"schema_config": build_it_helpdesk_metadata_schema().model_dump()},
        headers=hdrs,
    )
    assert hd_schema.status_code == 201
    hd_pm = client.post(
        f"/api/v1/projects/{project_id}/payload-mappings",
        json={"mapping_config": build_it_helpdesk_payload_mapping().model_dump()},
        headers=hdrs,
    )
    assert hd_pm.status_code == 201

    hd_b64 = base64.b64encode(build_synthetic_it_helpdesk_workbook_bytes()).decode("ascii")
    hd_commit = client.post(
        f"/api/v1/datasets/{hd_dataset_id}/workbook/commit-draft",
        json={
            "filename": "helpdesk.xlsx",
            "content_base64": hd_b64,
            "import_profile_id": hd_prof.json()["id"],
            "metadata_schema_id": hd_schema.json()["id"],
            "payload_mapping_id": hd_pm.json()["id"],
            "sheet_name": "Helpdesk Cases",
            "header_row": 1,
        },
        headers=hdrs,
    )
    assert hd_commit.status_code == 200
    assert hd_commit.json()["can_publish"] is True

    hd_pub = client.post(f"/api/v1/datasets/{hd_dataset_id}/publish", json={}, headers=hdrs)
    assert hd_pub.status_code == 200
    assert hd_pub.json()["is_immutable"] is True
