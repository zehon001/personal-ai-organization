"""The in-process DEMO adapter has no network, filesystem or tool permissions."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field

from .db import OWNER, emit


class RuntimeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^demo-receipt\.md$")
    mime_type: str = Field(pattern=r"^text/markdown$")
    content: str = Field(min_length=1, max_length=24000)
    source: str = Field(pattern="^DEMO$")


class DemoRuntime:
    name = "demo-local"

    def capabilities(self):
        return {
            "streaming": False,
            "tool_calling": False,
            "file_io": False,
            "interrupt": True,
            "resume": True,
            "structured_output": True,
            "vision": False,
            "code_execution": False,
        }

    def health_check(self):
        return "available_demo"

    def create_session(self, envelope):
        return "demo:" + envelope["idempotency_key"]

    def dispatch(self, session, envelope):
        """Pure dispatch allows replay after process loss with the exact same receipt."""
        if session != self.create_session(envelope):
            raise ValueError("会话与任务快照不匹配")
        return {
            "source": "DEMO",
            "name": "demo-receipt.md",
            "mime_type": "text/markdown",
            "content": "# DEMO 运行回执\n\n目标："
            + envelope["objective"]
            + "\n\n工作区已验证本地任务编排链路。本次运行没有访问真实业务数据，业务结论待核验。",
        }

    def send_message(self, slug):
        if slug == "sdk-qa":
            return "DEMO · 当前答案未知。本地演示 Runtime 没有可引用的业务记录，可从这条消息发起调查。"
        return "DEMO · 已收到消息。可引用消息创建任务，查看本地运行记录与演示交付物。"

    def stream_events(self, output):
        yield {"type": "output.final", "output": output}

    def interrupt(self, session):
        return {"session": session, "interrupted": True}

    def get_status(self, session):
        return {"session": session, "resumable": True}

    def close_session(self, session):
        return {"session": session, "closed": True}


adapter = DemoRuntime()


def snapshot(task, profile_id, run_id):
    task_id = str(task["id"])
    return {
        "task_id": task_id,
        "request_id": str(task["request_id"]),
        "correlation_id": str(task["request_id"]),
        "idempotency_key": str(run_id),
        "bot_id": str(task["assignee_bot_id"]),
        "profile_version_id": str(profile_id),
        "scope": {"project_id": task["project_id"], "domain_ids": ["engineering"]},
        "workspace_id": str(uuid5(OWNER, "workspace:" + task["project_id"])),
        "objective": task["objective"],
        "acceptance_criteria": task["acceptance_criteria"],
        "input_artifacts": [],
        "allowed_tools": [],
        "denied_actions": ["external_write", "external_read", "shell", "publish"],
        "risk_level": task["risk_level"],
        "deadline": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "budget": {
            "max_tokens": 0,
            "max_tool_calls": 0,
            "max_runtime_seconds": 60,
            "max_cost": 0,
        },
        "memory_refs": [],
        "knowledge_refs": [],
        "skill_version_ids": [],
        "context_snapshot_id": str(uuid4()),
        "output_contract": RuntimeOutput.model_json_schema(),
    }


def digest(content):
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def demo_receipt(c, run):
    value = adapter.dispatch(run["runtime_session_ref"], run["input_snapshot"])
    gate = c.execute(
        "SELECT input_answer FROM task_requirements WHERE task_id=%s", (run["task_id"],)
    ).fetchone()
    if gate and gate["input_answer"]:
        value["content"] += "\n\n所有者补充（节选）：" + gate["input_answer"][:1000]
    return RuntimeOutput.model_validate(value)


def deliver_output(
    conn, task, run, output, artifact_type, source_ref, source_checksum=None
):
    artifact = conn.execute(
        """INSERT INTO artifacts(task_id,run_id,name,mime_type,content,checksum,artifact_type,project_id)
                               VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            task["id"],
            run["id"],
            output.name,
            output.mime_type,
            output.content,
            digest(output.content),
            artifact_type,
            task["project_id"],
        ),
    ).fetchone()
    emit(
        conn,
        "artifact.created",
        "task",
        task["id"],
        project=task["project_id"],
        actor="worker",
        correlation=task["request_id"],
        payload={"artifact_id": artifact["id"], "source": output.source},
    )
    evidence = conn.execute(
        """INSERT INTO run_evidence(task_id,artifact_id,project_id,source_type,source_ref,source_checksum,artifact_checksum,verification_status)
                            VALUES(%s,%s,%s,%s,%s,%s,%s,'verified_local') RETURNING id""",
        (
            task["id"],
            artifact["id"],
            task["project_id"],
            run["runtime_adapter"],
            source_ref,
            source_checksum,
            digest(output.content),
        ),
    ).fetchone()
    emit(
        conn,
        "evidence.created",
        "task",
        task["id"],
        project=task["project_id"],
        actor="worker",
        correlation=task["request_id"],
        payload={
            "evidence_id": evidence["id"],
            "artifact_id": artifact["id"],
            "runtime": run["runtime_adapter"],
            "artifact_checksum": digest(output.content),
            "source_ref": source_ref,
        },
    )
