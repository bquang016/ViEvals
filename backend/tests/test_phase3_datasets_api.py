"""Phase 3 Backend API Integration Tests (P3-AC02 through P3-AC14, P3.13)."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta

from conftest import TEST_ORIGIN, login_client, seed_user
from fastapi.testclient import TestClient
from sqlalchemy import select

from vieval_backend.models import DatasetImportPreview, DatasetVersion
from vieval_core.dataset_import import generate_import_template


def _headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Origin": TEST_ORIGIN}


def test_p3_dataset_crud_cases_turns_immutability_and_cow(client: TestClient) -> None:
    seed_user(client, username="alice", email="alice@example.com", password="AlicePass!123")
    seed_user(client, username="bob", email="bob@example.com", password="BobPass!123")
    csrf_a = login_client(client, username="alice", password="AlicePass!123")
    proj_a = client.post(
        "/api/v1/projects",
        json={"name": "P3 Alpha", "slug": "p3-alpha"},
        headers=_headers(csrf_a),
    ).json()

    # Extra field rejected (extra='forbid')
    bad_extra = client.post(
        f"/api/v1/projects/{proj_a['id']}/datasets",
        json={"name": "DS1", "unexpected_field": "nope"},
        headers=_headers(csrf_a),
    )
    assert bad_extra.status_code == 422
    assert bad_extra.json()["error"]["code"] == "VALIDATION_ERROR"

    # Create dataset (starts with Draft v1)
    ds_res = client.post(
        f"/api/v1/projects/{proj_a['id']}/datasets",
        json={
            "name": "FoodGo Core",
            "description": "Synthetic QA",
            "variables": {"currency": "VND"},
        },
        headers=_headers(csrf_a),
    )
    assert ds_res.status_code == 201
    ds = ds_res.json()
    assert ds["current_draft_version_id"] is not None

    # Create Persona, Fixture, Document, RuleVersion in Project A
    persona = client.post(
        f"/api/v1/projects/{proj_a['id']}/personas",
        json={
            "persona_key": "vip_user",
            "name": "VIP Customer",
            "attributes": {"tier": "platinum"},
        },
        headers=_headers(csrf_a),
    ).json()
    fixture = client.post(
        f"/api/v1/projects/{proj_a['id']}/fixtures",
        json={
            "fixture_key": "seed_order",
            "name": "Seed Pending Order",
            "setup_spec": {"order_id": "ORD-777"},
            "manual_instructions": "Ensure mock order ORD-777 exists before run.",
            "supports_automated_setup": False,
        },
        headers=_headers(csrf_a),
    ).json()
    assert fixture["capabilities"]["manual_required"] is True
    assert fixture["capabilities"]["hook_execution_phase"] == "phase4_deferred"

    doc = client.post(
        f"/api/v1/projects/{proj_a['id']}/documents",
        json={"title": "Cancel Policy", "version_label": "v1.0", "content_text": "Must confirm."},
        headers=_headers(csrf_a),
    ).json()
    doc_ver_id = doc["versions"][0]["id"]
    rule = client.post(
        f"/api/v1/projects/{proj_a['id']}/rules",
        json={
            "document_version_id": doc_ver_id,
            "rule_code": "R-CANCEL-1",
            "title": "Confirm before cancel",
            "severity": "critical",
        },
        headers=_headers(csrf_a),
    ).json()

    # Create multi-turn case (text + json) with persona, fixture, rule refs
    case_res = client.post(
        f"/api/v1/datasets/{ds['id']}/cases",
        json={
            "external_case_key": "TC-001",
            "title": "Cancel order multi-turn",
            "lifecycle_status": "ready",
            "business_domain": "order_support",
            "persona_id": persona["id"],
            "fixture_id": fixture["id"],
            "variables": {"reason": "wrong_address"},
            "case_expected": {"must_confirm": True},
            "rule_version_ids": [rule["id"]],
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Cancel {{fixture.order_id}} for {{persona.tier}}"},
                    "expected_behavior": "Ask confirmation",
                    "rule_version_ids": [rule["id"]],
                },
                {
                    "turn_index": 2,
                    "input_type": "json",
                    "input_payload": {
                        "confirm": True,
                        "reason": "{{reason}}",
                        "currency": "{{currency}}",
                    },
                    "expected_output": {"status": "cancelled"},
                    "structured_assertions": [
                        {"type": "eq", "field": "status", "value": "cancelled"}
                    ],
                },
            ],
        },
        headers=_headers(csrf_a),
    )
    assert case_res.status_code == 201
    case = case_res.json()
    assert len(case["turns"]) == 2
    assert case["turns"][0]["turn_index"] == 1
    assert case["turns"][1]["turn_index"] == 2

    # Duplicate turn_index rejected
    dup_turn = client.post(
        f"/api/v1/cases/{case['id']}/turns",
        json={"turn_index": 1, "input_type": "text", "input_payload": {"text": "dup"}},
        headers=_headers(csrf_a),
    )
    assert dup_turn.status_code == 409
    assert dup_turn.json()["error"]["code"] == "DUPLICATE_TURN_INDEX"

    # Variable preview on Draft
    prev_draft = client.post(
        f"/api/v1/dataset-versions/{ds['current_draft_version_id']}/preview-variables",
        json={"case_id": case["id"]},
        headers=_headers(csrf_a),
    )
    assert prev_draft.status_code == 200
    pv = prev_draft.json()
    assert pv["all_valid"] is True
    assert pv["cases"][0]["fixture_manual_required"] is True
    assert pv["cases"][0]["turns"][0]["resolved_input"]["text"] == "Cancel ORD-777 for platinum"
    assert pv["cases"][0]["turns"][1]["resolved_input"]["currency"] == "VND"

    # Publish Draft -> Immutable Snapshot v1
    pub_res = client.post(
        f"/api/v1/datasets/{ds['id']}/publish",
        json={},
        headers=_headers(csrf_a),
    )
    assert pub_res.status_code == 200
    pub_v1 = pub_res.json()
    assert pub_v1["status"] == "published"
    assert pub_v1["is_immutable"] is True
    assert pub_v1["content_hash"] and len(pub_v1["content_hash"]) == 64

    # All nested mutation routes on published snapshot MUST be rejected (P3-AC11)
    assert (
        client.patch(
            f"/api/v1/datasets/{ds['id']}/cases/{case['id']}",
            json={"title": "Mutated"},
            headers=_headers(csrf_a),
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/api/v1/datasets/{ds['id']}/cases/{case['id']}",
            headers=_headers(csrf_a),
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/cases/{case['id']}/turns",
            json={"turn_index": 3, "input_type": "text", "input_payload": {"text": "extra"}},
            headers=_headers(csrf_a),
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/v1/cases/{case['id']}/turns/{case['turns'][0]['id']}",
            json={"expected_behavior": "hacked"},
            headers=_headers(csrf_a),
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/api/v1/cases/{case['id']}/turns/{case['turns'][0]['id']}",
            headers=_headers(csrf_a),
        ).status_code
        == 409
    )

    # Archiving persona/fixture & creating v2 persona does NOT mutate published v1 preview or hash
    client.post(f"/api/v1/personas/{persona['id']}/archive", headers=_headers(csrf_a))
    client.post(
        f"/api/v1/projects/{proj_a['id']}/personas",
        json={"persona_key": "vip_user", "name": "VIP v2", "attributes": {"tier": "diamond"}},
        headers=_headers(csrf_a),
    )
    prev_pub = client.post(
        f"/api/v1/dataset-versions/{pub_v1['id']}/preview-variables",
        json={"case_id": case["id"]},
        headers=_headers(csrf_a),
    )
    assert prev_pub.status_code == 200
    assert (
        prev_pub.json()["cases"][0]["turns"][0]["resolved_input"]["text"]
        == "Cancel ORD-777 for platinum"
    )

    # Copy-on-write new draft (v2)
    cow_res = client.post(
        f"/api/v1/datasets/{ds['id']}/drafts",
        json={},
        headers=_headers(csrf_a),
    )
    assert cow_res.status_code == 201
    draft_v2 = cow_res.json()
    assert draft_v2["version_number"] == 2
    assert draft_v2["status"] == "draft"
    assert draft_v2["case_count"] == 1

    # OCC conflict on draft variables update
    occ_fail = client.patch(
        f"/api/v1/datasets/{ds['id']}/draft/variables",
        json={"variables": {"currency": "USD"}, "expected_draft_revision": 99},
        headers=_headers(csrf_a),
    )
    assert occ_fail.status_code == 409
    assert occ_fail.json()["error"]["code"] == "DRAFT_REVISION_CONFLICT"

    # Cross-user ownership boundary check (Bob cannot access Alice's dataset)
    csrf_b = login_client(client, username="bob", password="BobPass!123")
    assert client.get(f"/api/v1/datasets/{ds['id']}").status_code == 403
    assert (
        client.post(
            f"/api/v1/datasets/{ds['id']}/publish",
            json={},
            headers=_headers(csrf_b),
        ).status_code
        == 403
    )


def test_p3_import_preview_token_security_commit_export_and_suites(client: TestClient) -> None:
    seed_user(client, username="alice", email="alice2@example.com", password="AlicePass!123")
    csrf = login_client(client, username="alice", password="AlicePass!123")
    proj = client.post(
        "/api/v1/projects",
        json={"name": "P3 Import Suite", "slug": "p3-import-suite"},
        headers=_headers(csrf),
    ).json()
    ds = client.post(
        f"/api/v1/projects/{proj['id']}/datasets",
        json={"name": "Importable DS"},
        headers=_headers(csrf),
    ).json()
    ds_other = client.post(
        f"/api/v1/projects/{proj['id']}/datasets",
        json={"name": "Other DS"},
        headers=_headers(csrf),
    ).json()

    # Upload XLSX template to preview -> MUST NOT write to DB yet (P3-AC08)
    xlsx_bytes, _, _ = generate_import_template("xlsx")
    prev_res = client.post(
        f"/api/v1/datasets/{ds['id']}/import/preview",
        json={"format": "xlsx", "content_base64": base64.b64encode(xlsx_bytes).decode("ascii")},
        headers=_headers(csrf),
    )
    assert prev_res.status_code == 200
    preview = prev_res.json()
    assert preview["valid_case_count"] == 2
    assert preview["preview_token"]

    # Confirm 0 cases in dataset before commit
    before = client.get(f"/api/v1/datasets/{ds['id']}/cases").json()
    assert before["total"] == 0

    # Foreign dataset token rejected
    foreign_commit = client.post(
        f"/api/v1/datasets/{ds_other['id']}/import/commit",
        json={"preview_token": preview["preview_token"], "confirm_valid_rows_only": True},
        headers=_headers(csrf),
    )
    assert foreign_commit.status_code == 403
    assert foreign_commit.json()["error"]["code"] == "IMPORT_TOKEN_SCOPE_MISMATCH"

    # Tampered token rejected
    tampered_commit = client.post(
        f"/api/v1/datasets/{ds['id']}/import/commit",
        json={
            "preview_token": preview["preview_token"] + "tampered",
            "confirm_valid_rows_only": True,
        },
        headers=_headers(csrf),
    )
    assert tampered_commit.status_code == 400
    assert tampered_commit.json()["error"]["code"] == "IMPORT_TOKEN_INVALID"

    # Valid atomic commit succeeds
    commit_res = client.post(
        f"/api/v1/datasets/{ds['id']}/import/commit",
        json={"preview_token": preview["preview_token"], "confirm_valid_rows_only": True},
        headers=_headers(csrf),
    )
    assert commit_res.status_code == 200
    assert commit_res.json()["imported_case_count"] == 2

    # Replay of same token MUST be rejected
    replay_res = client.post(
        f"/api/v1/datasets/{ds['id']}/import/commit",
        json={"preview_token": preview["preview_token"], "confirm_valid_rows_only": True},
        headers=_headers(csrf),
    )
    assert replay_res.status_code == 409
    assert replay_res.json()["error"]["code"] == "IMPORT_TOKEN_REPLAYED"

    # Expired token & stale draft_revision checks
    prev2 = client.post(
        f"/api/v1/datasets/{ds['id']}/import/preview",
        json={"format": "xlsx", "content_base64": base64.b64encode(xlsx_bytes).decode("ascii")},
        headers=_headers(csrf),
    ).json()
    assert prev2["duplicate_count"] == 2

    # Force-expire preview2 directly in DB to verify 410 IMPORT_TOKEN_EXPIRED
    with client.app.state.session_factory() as db:  # type: ignore[union-attr]
        row = (
            db.execute(
                select(DatasetImportPreview).order_by(DatasetImportPreview.created_at.desc())
            )
            .scalars()
            .first()
        )
        assert row is not None
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    exp_res = client.post(
        f"/api/v1/datasets/{ds['id']}/import/commit",
        json={"preview_token": prev2["preview_token"], "confirm_valid_rows_only": True},
        headers=_headers(csrf),
    )
    assert exp_res.status_code == 410
    assert exp_res.json()["error"]["code"] == "IMPORT_TOKEN_EXPIRED"

    # Stale draft_revision check
    prev3 = client.post(
        f"/api/v1/datasets/{ds['id']}/import/preview",
        json={"format": "xlsx", "content_base64": base64.b64encode(xlsx_bytes).decode("ascii")},
        headers=_headers(csrf),
    ).json()
    with client.app.state.session_factory() as db:  # type: ignore[union-attr]
        dv = db.get(DatasetVersion, ds["current_draft_version_id"])
        assert dv is not None
        dv.draft_revision += 1
        db.commit()
    stale_res = client.post(
        f"/api/v1/datasets/{ds['id']}/import/commit",
        json={"preview_token": prev3["preview_token"], "confirm_valid_rows_only": True},
        headers=_headers(csrf),
    )
    assert stale_res.status_code == 409
    assert stale_res.json()["error"]["code"] == "DRAFT_REVISION_CONFLICT"

    # Export in all 4 formats
    for fmt in ("xlsx", "csv", "json", "jsonl"):
        exp = client.get(
            f"/api/v1/dataset-versions/{ds['current_draft_version_id']}/export?format={fmt}"
        )
        assert exp.status_code == 200
        assert exp.headers["x-content-type-options"] == "nosniff"
        assert len(exp.content) > 0

    # Suites with safe typed filter DSL (P3-AC14)
    suite = client.post(
        f"/api/v1/projects/{proj['id']}/suites",
        json={
            "name": "Ready Smoke",
            "suite_type": "smoke",
            "filter_query": {
                "match_mode": "all",
                "rules": [{"field": "lifecycle_status", "op": "eq", "value": "ready"}],
            },
        },
        headers=_headers(csrf),
    )
    assert suite.status_code == 201
    suite_id = suite.json()["id"]
    resolved = client.post(
        f"/api/v1/suites/{suite_id}/resolve",
        json={"dataset_version_id": ds["current_draft_version_id"]},
        headers=_headers(csrf),
    )
    assert resolved.status_code == 200
    assert resolved.json()["matched_count"] == 1
    assert resolved.json()["matched_case_keys"] == ["TC-001"]
