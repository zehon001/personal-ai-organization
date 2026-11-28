"""Public response contracts for the read-only pilot and the local change gateway."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class Report(BaseModel):
    id: UUID
    project_id: str
    appname: str
    app_label: str
    platform: Literal["android", "ios"]
    begin_time: datetime
    end_time: datetime
    event_total: int
    error_total: int
    distribution: dict[str, int]
    source_digest: str
    source_mode: Literal["archive", "live"]
    collected_at: datetime
    imported_at: datetime


class RecordID(BaseModel):
    id: UUID


class Clarification(BaseModel):
    status: Literal["needs_input"]
    answer: str


class ConfirmedAnswer(RecordID):
    status: Literal["confirmed"]
    answer: str
    certainty: Literal["owner_confirmed"]
    source_ref: str
    confirmed_at: datetime
    valid_until: datetime


class KnowledgeGap(BaseModel):
    status: Literal["unknown"]
    answer: str
    gap_id: UUID


class ReportScope(BaseModel):
    project: str
    platform: Literal["android", "ios"]
    appname: str
    begin_time: str
    end_time: str


class Finding(RecordID):
    issue: str
    scope: ReportScope
    symptoms: str
    evidence_refs: list[str]
    steps: list[str]
    certainty: Literal["unknown"]
    root_cause: None
    ruled_out: list[str]
    unknowns: list[str]
    recommendation: str
    repair_needed: Literal["unknown"]
    decision: Literal["need_more_evidence"]


class LabelChange(BaseModel):
    label: str


class ProposalRecord(RecordID):
    finding_id: UUID
    project_id: str
    summary: str
    reason: str
    validation_plan: str
    rollback_plan: str
    risk: Literal["R2"]
    action: Literal["sandbox.set_label"]
    target: UUID
    parameters: LabelChange
    digest: str
    expires_at: datetime
    execute_after: datetime
    status: Literal[
        "pending",
        "deferred",
        "needs_input",
        "approved",
        "rejected",
        "executed",
        "rolled_back",
    ]
    created_at: datetime


class ChangeDecision(BaseModel):
    status: Literal["approved", "rejected", "deferred", "needs_input"]


class ChangeReceipt(BaseModel):
    status: Literal["executed", "rolled_back"]
    replay: bool = False
