"""Capability declarations for Target Adapters (RES01, R03)."""

from pydantic import BaseModel, ConfigDict


class AdapterCapabilities(BaseModel):
    """Explicit capabilities declared by a TargetAdapter version."""

    model_config = ConfigDict(frozen=True)

    supports_multi_turn: bool = True
    supports_session_reset: bool = True
    supports_session_continuity_check: bool = False
    supports_fixture_hooks: bool = False
    exposes_tool_trace: bool = False
    exposes_retrieval_context: bool = False
    exposes_workflow_steps: bool = False
    supports_idempotency_key: bool = False
    has_business_side_effects: bool = False
    has_conversation_state: bool = True
