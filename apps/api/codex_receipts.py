"""Private Codex thread and turn references, scoped to already authorized PAO objects."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from . import workspace_files as fs
from .runtime_contract import AdapterError, RuntimeScope


class Usage(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    outputTokens: int
    cachedInputTokens: int
    totalTokens: int

    def difference(self, previous):
        return Usage(
            **{
                key: value - getattr(previous, key)
                for key, value in self.model_dump().items()
            }
        )


ZERO_USAGE = Usage(outputTokens=0, cachedInputTokens=0, totalTokens=0)


class ThreadReference(BaseModel):
    scope: str
    thread_id: UUID
    last_usage: Usage | None = ZERO_USAGE


class TurnReference(BaseModel):
    scope: str
    thread_id: UUID
    turn_id: UUID
    usage: Usage | None = None


@dataclass(frozen=True)
class Receipts:
    root: Path

    def scope(self, target):
        scope = target.prepared.model_dump(
            mode="json",
            include=set(RuntimeScope.model_fields)
            | {"native_configuration", "permission_snapshot"},
        )
        value = json.dumps(
            [
                scope,
                target.session.pao_session_id.hex,
                target.session.workspace.model_dump(mode="json"),
            ],
            sort_keys=True,
        )
        return hashlib.sha256(value.encode()).hexdigest()

    def load(self, name, model):
        try:
            with fs.absolute_directory(self.root) as fd:
                data, _ = fs.regular(fd, name, limit=4096)
        except FileNotFoundError:
            return None
        return model.model_validate_json(data)

    def save(self, name, value, *, replace=False):
        with fs.absolute_directory(self.root) as fd:
            fs.publish(fd, name, value.model_dump_json().encode(), replace=replace)

    def thread_name(self, target):
        return f"thread-{target.session.pao_session_id}.json"

    def thread(self, target):
        row = self.load(self.thread_name(target), ThreadReference)
        if row is not None and (
            row.scope != self.scope(target)
            or target.session.native_session_id not in (None, str(row.thread_id))
        ):
            raise AdapterError("permission_denied", "Codex 原生线程与固定会话不匹配")
        return row

    def save_thread(self, target, row, *, replace=False):
        self.save(self.thread_name(target), row, replace=replace)

    def turn_name(self, invocation):
        return f"turn-{invocation.id}-{invocation.attempt}.json"

    def turn(self, invocation):
        target = invocation.target
        row = self.load(self.turn_name(invocation), TurnReference)
        if row is not None and (
            row.scope != self.scope(target)
            or target.session.native_session_id != str(row.thread_id)
        ):
            raise AdapterError("permission_denied", "Codex 原生轮次与原请求不匹配")
        return row

    def save_turn(self, invocation, row, *, replace=False):
        self.save(self.turn_name(invocation), row, replace=replace)
