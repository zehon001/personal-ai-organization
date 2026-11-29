"""Public receipts contain logical locations and provenance, never staged bytes."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class Entry(BaseModel):
    name: str
    directory: bool
    bytes: int
    modified_at: float | None
    mime: str | None


class FileStat(Entry):
    sha256: str | None
    stage_id: UUID | None = None


class TextFile(FileStat):
    sha256: str
    text: str


class StageReceipt(BaseModel):
    id: UUID
    state: Literal["staged", "committed", "cancelled", "expired"]
    path: str | None = None
    sha256: str | None = None
    bytes: int | None = None
    receipt_id: UUID | None = None
    version: int | None = None


class MoveReceipt(BaseModel):
    id: UUID
    receipt_id: UUID
    path: str
    sha256: str


class TrashEntry(BaseModel):
    id: UUID
    logical_path: str
    sha256: str


class Activity(BaseModel):
    id: UUID
    operation: str
    logical_path: str
    status: str
    actor: str
    sha256: str | None
    byte_count: int | None
    created_at: datetime


class Artifact(BaseModel):
    id: UUID
    name: str
    mime_type: str
    artifact_type: str
    bot_id: UUID
    bot_name: str
    project_id: str | None
    binding_id: UUID
    generation: int
    session_id: UUID | None
    task_run_id: UUID | None
    invocation_id: UUID | None
    conversation_id: UUID | None
    message_id: UUID | None
    logical_path: str
    operation_id: UUID
    sha256: str
    byte_count: int
    version: int
    validation_status: Literal["verified_local"]
    actor: str
    reason: str
    supersedes_artifact_id: UUID | None
    created_at: datetime
    visibility: Literal["bot_private", "project"]


class Preview(BaseModel):
    text: str
    sha256: str


class HistoricalArtifact(BaseModel):
    id: UUID
    task_id: UUID
    run_id: UUID
    name: str
    mime_type: str
    byte_count: int
    sha256: str
    verified: bool
    created_at: datetime
