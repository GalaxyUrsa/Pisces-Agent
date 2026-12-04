from typing import TypedDict

from .local_inputs import LocalInput


class AgentState(TypedDict, total=False):
    knowledge_version: str
    knowledge_name: str
    goal: str
    status: str
    answers: list[dict]
    steps: list[dict]
    tool_calls: int
    model_calls: int
    decision: dict | None
    observation: dict | None
    question: dict | None
    table_evidence: list[dict]
    comparison_checks: list[dict]
    outputs: list[dict]
    answer: str
    sources: list[dict]
    error: str | None
    error_code: str
    error_details: dict
    action_error: str | None
    uploads: dict[str, bytes | dict]
    local_files: dict[str, LocalInput]
    local_file_issues: list[str]
    required_artifacts: dict[str, int]
    planned_artifacts: dict[str, int]
    explicit_requirements: bool
    artifacts: list[dict]
    supersedes_task_id: str
    inherited_answers: int
    retry_of: str
    retry_reason: str
    task_id: str
    route: dict
    route_error: str
    execution_mode: str
    plan: dict
    plan_only: bool
    workflow_report: bool
    report_prompt: bool
    analysis_ready: bool
    workflow_version: int
    intent: dict
    grid_resolution: dict
    standard_blocked: bool
    standard_bindings: list[dict]
