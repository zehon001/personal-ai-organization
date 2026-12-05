"""Task input snapshots and provenance-preserving artifact delivery."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4, uuid5

from .db import OWNER, emit


def snapshot(task, profile_id, run_id):
    task_id = str(task["id"])
    return {
        "task_id": task_id,
        "request_id": str(task["request_id"]),
        "correlation_id": str(task["request_id"]),
        "idempotency_key": str(run_id),
        "bot_id": str(task["assignee_bot_id"]),
        "profile_version_id": str(profile_id),
        "scope": {"project_id": task["project_id"]},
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
    }


def digest(content):
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def deliver_output(
    conn, task, run, output, artifact_type, source_ref, source_checksum=None
):
    from . import workspace_artifacts

    artifact = workspace_artifacts.deliver(conn, task, run, output, artifact_type)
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
