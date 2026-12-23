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


# --- Hotfix H03, H04, H05 Backend Negative & Regression Tests ---


def test_h03_cross_project_and_inline_conflict_integration_ids_rejected_atomically(
    client: TestClient,
) -> None:
    """IA402-03: cross-project IDs and inline+ID conflicts rejected before DB/artifact write."""
    client.app.state.artifact_store._max_bytes = 5 * 1024 * 1024  # type: ignore[attr-defined]
    seed_user(
        client,
        username="h03_user_a",
        email="h03_a@synthetic.local",
        password="H03SyntheticPass!123",
    )
    csrf = _login(client, "h03_user_a", "H03SyntheticPass!123")
    hdrs = _headers(csrf)

    proj_a = client.post(
        "/api/v1/projects",
        json={"name": "H03 Project A", "slug": "h03-proj-a"},
        headers=hdrs,
    ).json()["id"]
    proj_b = client.post(
        "/api/v1/projects",
        json={"name": "H03 Project B", "slug": "h03-proj-b"},
        headers=hdrs,
    ).json()["id"]

    ds_a = client.post(
        f"/api/v1/projects/{proj_a}/datasets",
        json={"name": "H03 Dataset A", "description": ""},
        headers=hdrs,
    ).json()
    ds_a_id = ds_a["id"]
    ver_a_id = ds_a["current_draft_version_id"]

    prof_a_cfg = build_company_six_field_template_profile().model_dump()
    prof_b_id = client.post(
        f"/api/v1/projects/{proj_b}/import-profiles",
        json={"config": prof_a_cfg},
        headers=hdrs,
    ).json()["id"]
    prof_a_id = client.post(
        f"/api/v1/projects/{proj_a}/import-profiles",
        json={"config": prof_a_cfg},
        headers=hdrs,
    ).json()["id"]

    schema_b_id = client.post(
        f"/api/v1/projects/{proj_b}/metadata-schemas",
        json={"schema_config": build_foodgo_synthetic_metadata_schema().model_dump()},
        headers=hdrs,
    ).json()["id"]
    pm_b_id = client.post(
        f"/api/v1/projects/{proj_b}/payload-mappings",
        json={"mapping_config": build_foodgo_synthetic_payload_mapping().model_dump()},
        headers=hdrs,
    ).json()["id"]

    fg_b64 = base64.b64encode(build_synthetic_foodgo_workbook_bytes()).decode("ascii")

    # 1. Cross-project import_profile_id + inline profile_config on preview & commit-draft -> 404
    r_prev_x = client.post(
        f"/api/v1/datasets/{ds_a_id}/workbook/preview",
        json={
            "filename": "fg.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": prof_b_id,
            "profile_config": prof_a_cfg,
            "sheet_name": "Test data",
        },
        headers=hdrs,
    )
    assert r_prev_x.status_code == 404

    r_commit_x_prof = client.post(
        f"/api/v1/datasets/{ds_a_id}/workbook/commit-draft",
        json={
            "filename": "fg.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": prof_b_id,
            "profile_config": prof_a_cfg,
            "sheet_name": "Test data",
        },
        headers=hdrs,
    )
    assert r_commit_x_prof.status_code == 404

    # 2. Cross-project metadata_schema_id + inline schema -> 404
    r_commit_x_schema = client.post(
        f"/api/v1/datasets/{ds_a_id}/workbook/commit-draft",
        json={
            "filename": "fg.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": prof_a_id,
            "metadata_schema_id": schema_b_id,
            "metadata_schema_config": build_foodgo_synthetic_metadata_schema().model_dump(),
            "sheet_name": "Test data",
        },
        headers=hdrs,
    )
    assert r_commit_x_schema.status_code == 404

    # 3. Cross-project payload_mapping_id on commit-draft AND dry-preview (inline+ID) -> 404
    r_commit_x_pm = client.post(
        f"/api/v1/datasets/{ds_a_id}/workbook/commit-draft",
        json={
            "filename": "fg.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": prof_a_id,
            "payload_mapping_id": pm_b_id,
            "sheet_name": "Test data",
        },
        headers=hdrs,
    )
    assert r_commit_x_pm.status_code == 404

    r_dry_x = client.post(
        f"/api/v1/projects/{proj_a}/payload-mappings/dry-preview",
        json={
            "mapping_id": pm_b_id,
            "mapping_config": build_foodgo_synthetic_payload_mapping().model_dump(),
            "turn_input": {"text": "hi"},
        },
        headers=hdrs,
    )
    assert r_dry_x.status_code == 404

    # 4. Same-project valid import_profile_id + conflicting inline profile_config -> 409
    mutated_prof = dict(prof_a_cfg)
    mutated_prof["name"] = "Conflicting Inline Name"
    r_conflict = client.post(
        f"/api/v1/datasets/{ds_a_id}/workbook/commit-draft",
        json={
            "filename": "fg.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": prof_a_id,
            "profile_config": mutated_prof,
            "sheet_name": "Test data",
        },
        headers=hdrs,
    )
    assert r_conflict.status_code == 409
    assert r_conflict.json()["error"]["code"] == "IMPORT_PROFILE_CONFLICT"

    # 4b. Different owner's project import_profile_id -> 404 sanitized
    seed_user(
        client,
        username="h03_other_owner",
        email="h03_other@synthetic.local",
        password="H03OtherPass!123",
    )
    csrf_other = _login(client, "h03_other_owner", "H03OtherPass!123")
    hdrs_other = _headers(csrf_other)
    proj_c = client.post(
        "/api/v1/projects",
        json={"name": "H03 Other Owner Proj", "slug": "h03-proj-c"},
        headers=hdrs_other,
    ).json()["id"]
    prof_c_id = client.post(
        f"/api/v1/projects/{proj_c}/import-profiles",
        json={"config": prof_a_cfg},
        headers=hdrs_other,
    ).json()["id"]
    # Log back in as h03_user_a and try referencing prof_c_id
    csrf = _login(client, "h03_user_a", "H03SyntheticPass!123")
    hdrs = _headers(csrf)
    r_other_owner = client.post(
        f"/api/v1/datasets/{ds_a_id}/workbook/preview",
        json={
            "filename": "fg.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": prof_c_id,
            "sheet_name": "Test data",
        },
        headers=hdrs,
    )
    assert r_other_owner.status_code == 404

    # Atomic unchanged state: no DatasetIntegrationConfig created on any rejected call!
    cfg_after = client.get(f"/api/v1/dataset-versions/{ver_a_id}/integration-config")
    assert cfg_after.status_code == 200
    assert cfg_after.json() is None


def test_h04_cow_clones_integration_config_and_republish_preserves_parent_immutability(
    client: TestClient,
) -> None:
    """IA402-04: COW retains integration config/provenance while keeping parent v1 immutable."""
    client.app.state.artifact_store._max_bytes = 5 * 1024 * 1024  # type: ignore[attr-defined]
    seed_user(
        client,
        username="h04_user",
        email="h04@synthetic.local",
        password="H04SyntheticPass!123",
    )
    csrf = _login(client, "h04_user", "H04SyntheticPass!123")
    hdrs = _headers(csrf)

    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "H04 COW Proj", "slug": "h04-cow-proj"},
        headers=hdrs,
    ).json()["id"]
    ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "H04 Dataset", "description": ""},
        headers=hdrs,
    ).json()["id"]

    prof_id = client.post(
        f"/api/v1/projects/{proj_id}/import-profiles",
        json={"config": build_company_six_field_template_profile().model_dump()},
        headers=hdrs,
    ).json()["id"]
    schema_id = client.post(
        f"/api/v1/projects/{proj_id}/metadata-schemas",
        json={"schema_config": build_foodgo_synthetic_metadata_schema().model_dump()},
        headers=hdrs,
    ).json()["id"]
    pm_id = client.post(
        f"/api/v1/projects/{proj_id}/payload-mappings",
        json={"mapping_config": build_foodgo_synthetic_payload_mapping().model_dump()},
        headers=hdrs,
    ).json()["id"]

    fg_b64 = base64.b64encode(build_synthetic_foodgo_workbook_bytes()).decode("ascii")
    commit1 = client.post(
        f"/api/v1/datasets/{ds_id}/workbook/commit-draft",
        json={
            "filename": "synthetic_foodgo.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": prof_id,
            "metadata_schema_id": schema_id,
            "payload_mapping_id": pm_id,
            "sheet_name": "Test data",
        },
        headers=hdrs,
    )
    assert commit1.status_code == 200
    v1_pub = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=hdrs)
    assert v1_pub.status_code == 200
    v1_id = v1_pub.json()["id"]
    v1_hash = v1_pub.json()["content_hash"]
    v1_cfg_before = client.get(f"/api/v1/dataset-versions/{v1_id}/integration-config").json()

    # Create v2 draft via COW
    v2_draft = client.post(f"/api/v1/datasets/{ds_id}/drafts", json={}, headers=hdrs)
    assert v2_draft.status_code == 201
    v2_id = v2_draft.json()["id"]

    v2_cfg = client.get(f"/api/v1/dataset-versions/{v2_id}/integration-config").json()
    assert v2_cfg is not None
    assert v2_cfg["id"] != v1_cfg_before["id"]
    assert v2_cfg["is_immutable"] is False
    assert v2_cfg["frozen_snapshot"] is None
    assert v2_cfg["import_profile_id"] == prof_id
    assert v2_cfg["metadata_schema_id"] == schema_id
    assert v2_cfg["payload_mapping_id"] == pm_id
    assert v2_cfg["source_checksum_sha256"] == v1_cfg_before["source_checksum_sha256"]

    # Edit a case in v2 draft & republish v2
    v2_cases = client.get(f"/api/v1/datasets/{ds_id}/cases?version_id={v2_id}").json()["items"]
    first_case = v2_cases[0]
    clean_turns = [
        {k: v for k, v in t.items() if k not in {"id", "test_case_id", "created_at", "updated_at"}}
        for t in first_case["turns"]
    ]
    upd = client.patch(
        f"/api/v1/datasets/{ds_id}/cases/{first_case['id']}",
        json={
            "title": "Edited Title in v2 COW Draft",
            "turns": clean_turns,
        },
        headers=hdrs,
    )
    assert upd.status_code == 200

    v2_pub = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=hdrs)
    assert v2_pub.status_code == 200
    assert v2_pub.json()["content_hash"] != v1_hash

    # Parent v1 snapshot & hash remain 100% immutable and unchanged
    v1_cfg_after = client.get(f"/api/v1/dataset-versions/{v1_id}/integration-config").json()
    assert v1_cfg_after["is_immutable"] is True
    assert v1_cfg_after["frozen_snapshot"] == v1_cfg_before["frozen_snapshot"]
    v2_cfg_pub = client.get(f"/api/v1/dataset-versions/{v2_id}/integration-config").json()
    assert v2_cfg_pub["is_immutable"] is True
    assert v2_cfg_pub["frozen_snapshot"]["import_profile"]["id"] == prof_id

    # Legacy non-integration dataset COW -> edit -> republish remains unaffected
    leg_ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "Legacy Manual Dataset", "description": ""},
        headers=hdrs,
    ).json()["id"]
    c_res = client.post(
        f"/api/v1/datasets/{leg_ds_id}/cases",
        json={
            "external_case_key": "LEG-1",
            "title": "Legacy Case",
            "turns": [{"turn_index": 1, "input_type": "text", "input_payload": {"text": "Hi"}}],
        },
        headers=hdrs,
    )
    assert c_res.status_code == 201
    leg_v1 = client.post(f"/api/v1/datasets/{leg_ds_id}/publish", json={}, headers=hdrs)
    assert leg_v1.status_code == 200
    leg_v2 = client.post(f"/api/v1/datasets/{leg_ds_id}/drafts", json={}, headers=hdrs)
    assert leg_v2.status_code == 201
    assert (
        client.get(f"/api/v1/dataset-versions/{leg_v2.json()['id']}/integration-config").json()
        is None
    )
    leg_v2_pub = client.post(f"/api/v1/datasets/{leg_ds_id}/publish", json={}, headers=hdrs)
    assert leg_v2_pub.status_code == 200


def test_h05_per_turn_payload_validation_stale_draft_edit_and_inline_config_freeze(
    client: TestClient,
) -> None:
    """IA402-05: bad turn 2 blocks publish, edited draft cannot bypass, inline config frozen."""
    client.app.state.artifact_store._max_bytes = 5 * 1024 * 1024  # type: ignore[attr-defined]
    seed_user(
        client,
        username="h05_user",
        email="h05@synthetic.local",
        password="H05SyntheticPass!123",
    )
    csrf = _login(client, "h05_user", "H05SyntheticPass!123")
    hdrs = _headers(csrf)

    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "H05 Val Proj", "slug": "h05-val-proj"},
        headers=hdrs,
    ).json()["id"]
    ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "H05 Dataset", "description": ""},
        headers=hdrs,
    ).json()["id"]

    # 1. Workbook with valid Turn 1 and invalid Turn 2 (missing required current_location)
    wb_bad_t2 = openpyxl.Workbook()
    ws_pre = wb_bad_t2.active
    assert ws_pre is not None
    ws_pre.title = "PRECONDITIONS"
    ws_pre.append(["key", "json"])
    ws_pre.append(
        [
            "_USER_METADATA_GOOD",
            '{"external_user_id":"u1","current_location":{"lat":10.7,"long":106.7,"title":"D1"}}',
        ]
    )
    ws_pre.append(["_USER_METADATA_NO_LOC", '{"external_user_id":"u1"}'])
    ws_data = wb_bad_t2.create_sheet("Test data")
    ws_data.append(["id", "section_name", "custom_preconds", "custom_nlp_sample"])
    ws_data.append(["T1", "Sec", "$RESET _USER_METADATA_GOOD", "First valid turn"])
    ws_data.append(["T2", "Sec", "_USER_METADATA_NO_LOC", "Second turn missing location"])
    buf_t2 = io.BytesIO()
    wb_bad_t2.save(buf_t2)
    b64_t2 = base64.b64encode(buf_t2.getvalue()).decode("ascii")

    # Commit with inline configs ONLY (no saved IDs) + payload mapping
    prof_inline = build_company_six_field_template_profile().model_dump()
    pm_inline = build_foodgo_synthetic_payload_mapping().model_dump()
    commit_bad_t2 = client.post(
        f"/api/v1/datasets/{ds_id}/workbook/commit-draft",
        json={
            "filename": "bad_t2.xlsx",
            "content_base64": b64_t2,
            "profile_config": prof_inline,
            "payload_mapping_config": pm_inline,
            "sheet_name": "Test data",
            "replace_existing_cases": True,
        },
        headers=hdrs,
    )
    assert commit_bad_t2.status_code == 200
    assert commit_bad_t2.json()["can_publish"] is False
    assert commit_bad_t2.json()["blocking_issue_count"] >= 1

    pub_fail_t2 = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=hdrs)
    assert pub_fail_t2.status_code == 409

    # 2. Commit clean FoodGo workbook using INLINE-ONLY configs (no saved IDs)
    fg_b64 = base64.b64encode(build_synthetic_foodgo_workbook_bytes()).decode("ascii")
    schema_inline = build_foodgo_synthetic_metadata_schema().model_dump()
    commit_inline_ok = client.post(
        f"/api/v1/datasets/{ds_id}/workbook/commit-draft",
        json={
            "filename": "synthetic_foodgo.xlsx",
            "content_base64": fg_b64,
            "profile_config": prof_inline,
            "metadata_schema_config": schema_inline,
            "payload_mapping_config": pm_inline,
            "sheet_name": "Test data",
            "replace_existing_cases": True,
        },
        headers=hdrs,
    )
    assert commit_inline_ok.status_code == 200
    assert commit_inline_ok.json()["can_publish"] is True

    # 3. Edit Turn 2 AFTER commit to corrupt resolved_metadata -> publish MUST block!
    cases_now = client.get(f"/api/v1/datasets/{ds_id}/cases").json()["items"]
    conv1_case = next(c for c in cases_now if len(c["turns"]) == 2)
    orig_clean_turns = [
        {k: v for k, v in t.items() if k not in {"id", "test_case_id", "created_at", "updated_at"}}
        for t in conv1_case["turns"]
    ]
    broken_turns = [dict(t) for t in orig_clean_turns]
    broken_turns[1]["preconditions"] = {
        "raw": "",
        "entries": [],
        "resolved_metadata": {"external_user_id": 12345},  # wrong type + missing current_location
    }
    upd_bad = client.patch(
        f"/api/v1/datasets/{ds_id}/cases/{conv1_case['id']}",
        json={"title": conv1_case["title"], "turns": broken_turns},
        headers=hdrs,
    )
    assert upd_bad.status_code == 200

    pub_blocked_stale = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=hdrs)
    assert pub_blocked_stale.status_code == 409
    assert pub_blocked_stale.json()["error"]["code"] in (
        "DATASET_PAYLOAD_VALIDATION_FAILED",
        "DATASET_BLOCKING_ISSUES_PRESENT",
    )

    # 4. Restore valid Turn 2 and publish -> inline configs MUST be frozen (not null-dropped!)
    upd_fix = client.patch(
        f"/api/v1/datasets/{ds_id}/cases/{conv1_case['id']}",
        json={"title": conv1_case["title"], "turns": orig_clean_turns},
        headers=hdrs,
    )
    assert upd_fix.status_code == 200

    pub_inline = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=hdrs)
    assert pub_inline.status_code == 200
    pub_ver_id = pub_inline.json()["id"]
    snap = client.get(f"/api/v1/dataset-versions/{pub_ver_id}/integration-config").json()
    assert snap["is_immutable"] is True
    assert snap["frozen_snapshot"]["import_profile"] is not None
    assert snap["frozen_snapshot"]["import_profile"]["source"] == "inline"
    assert snap["frozen_snapshot"]["metadata_schema"] is not None
    assert snap["frozen_snapshot"]["metadata_schema"]["source"] == "inline"
    assert snap["frozen_snapshot"]["payload_mapping"] is not None
    assert snap["frozen_snapshot"]["payload_mapping"]["source"] == "inline"


def test_f02_ia403_02_api_publish_blocks_empty_edited_metadata_when_schema_requires_fields(
    client: TestClient,
) -> None:
    """IA403-02: clearing turn resolved_metadata to {} in draft fails schema check on publish."""
    client.app.state.artifact_store._max_bytes = 5 * 1024 * 1024  # type: ignore[attr-defined]
    seed_user(
        client,
        username="f02_user",
        email="f02@synthetic.local",
        password="F02SyntheticPass!123",
    )
    csrf = _login(client, "f02_user", "F02SyntheticPass!123")
    hdrs = _headers(csrf)

    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "F02 Meta Proj", "slug": "f02-meta-proj"},
        headers=hdrs,
    ).json()["id"]
    ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "F02 Dataset", "description": ""},
        headers=hdrs,
    ).json()["id"]

    schema_id = client.post(
        f"/api/v1/projects/{proj_id}/metadata-schemas",
        json={"schema_config": build_foodgo_synthetic_metadata_schema().model_dump()},
        headers=hdrs,
    ).json()["id"]
    prof_id = client.post(
        f"/api/v1/projects/{proj_id}/import-profiles",
        json={"config": build_company_six_field_template_profile().model_dump()},
        headers=hdrs,
    ).json()["id"]

    # Commit valid FoodGo workbook with metadata schema ONLY (no payload mapping, so only metadata
    # schema guards required fields!)
    fg_b64 = base64.b64encode(build_synthetic_foodgo_workbook_bytes()).decode("ascii")
    commit_ok = client.post(
        f"/api/v1/datasets/{ds_id}/workbook/commit-draft",
        json={
            "filename": "synthetic_foodgo.xlsx",
            "content_base64": fg_b64,
            "import_profile_id": prof_id,
            "metadata_schema_id": schema_id,
            "sheet_name": "Test data",
        },
        headers=hdrs,
    )
    assert commit_ok.status_code == 200
    assert commit_ok.json()["can_publish"] is True

    # Edit Turn 2 to have EMPTY resolved_metadata {} -> publish MUST block (IA403-02)!
    cases_now = client.get(f"/api/v1/datasets/{ds_id}/cases").json()["items"]
    conv1_case = next(c for c in cases_now if len(c["turns"]) == 2)
    orig_clean_turns = [
        {k: v for k, v in t.items() if k not in {"id", "test_case_id", "created_at", "updated_at"}}
        for t in conv1_case["turns"]
    ]
    empty_meta_turns = [dict(t) for t in orig_clean_turns]
    empty_meta_turns[1]["preconditions"] = {
        "raw": "",
        "entries": [],
        "resolved_metadata": {},
    }
    upd = client.patch(
        f"/api/v1/datasets/{ds_id}/cases/{conv1_case['id']}",
        json={"title": conv1_case["title"], "turns": empty_meta_turns},
        headers=hdrs,
    )
    assert upd.status_code == 200

    pub_blocked = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=hdrs)
    assert pub_blocked.status_code == 409
    assert pub_blocked.json()["error"]["code"] == "DATASET_BLOCKING_ISSUES_PRESENT"

    # Restore valid metadata and verify publish succeeds
    upd_ok = client.patch(
        f"/api/v1/datasets/{ds_id}/cases/{conv1_case['id']}",
        json={"title": conv1_case["title"], "turns": orig_clean_turns},
        headers=hdrs,
    )
    assert upd_ok.status_code == 200
    pub_ok = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=hdrs)
    assert pub_ok.status_code == 200
