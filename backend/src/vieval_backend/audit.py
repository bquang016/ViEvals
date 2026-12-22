"""Append-only sanitized audit logging helper (SEC08, P2.7, P2-AC19)."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from vieval_backend.models import AuditLog
from vieval_core.logging import correlation_id_ctx, redact_sensitive_data


def record_audit_event(
    db: Session,
    *,
    actor_user_id: str,
    entity_type: str,
    entity_id: str,
    action: str,
    project_id: str | None = None,
    summary: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an append-only audit log entry with automatic secret/PII redaction."""
    sanitized = redact_sensitive_data(summary or {})
    entry = AuditLog(
        actor_user_id=actor_user_id,
        project_id=project_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        correlation_id=correlation_id_ctx.get(),
        summary_json=json.dumps(sanitized, sort_keys=True),
    )
    db.add(entry)
    return entry
