"""Bounded R0 automation. Templates only read project-scoped records in this database."""

import re
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Header, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from apps.api import core, db
from apps.api import models as m
from apps.api.runtime import digest

router = APIRouter(tags=["自动化"])
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=160)]
Target = Literal["document_excerpt", "report_snapshot"]
Trigger = Literal["manual", "schedule", "event"]
EventType = Literal["document.saved", "dolphin.report.imported"]


def migrate(conn):
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=7").fetchone():
        conn.execute(Path(__file__).with_name("automation.sql").read_text())
        conn.execute("INSERT INTO pao_migrations(version) VALUES(7)")
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=71").fetchone():
        conn.execute(Path(__file__).with_name("automation_limits.sql").read_text())
        conn.execute("INSERT INTO pao_migrations(version) VALUES(71)")


class Document(m.Input):
    title: m.Short
    body: m.Text


class DocumentView(BaseModel):
    id: UUID
    title: str
    checksum: str
    created_at: datetime


class Config(m.Input):
    title: m.Short
    target: Target
    trigger_type: Trigger
    document_id: UUID | None = None
    interval_minutes: int | None = Field(default=None, ge=1, le=43200)
    first_run_at: AwareDatetime | None = None
    event_type: EventType | None = None
    max_runs: int = Field(default=5, ge=1, le=100)
    max_concurrency: int = Field(default=1, ge=1, le=4)
    runtime_seconds: int = Field(default=15, ge=1, le=60)

    @model_validator(mode="after")
    def consistent(self):
        if (self.target == "document_excerpt" and self.trigger_type != "event") != (
            self.document_id is not None
        ):
            raise ValueError("手动或定时摘录需固定文档，事件摘录使用触发事件的文档")
        if (self.trigger_type == "schedule") != (self.interval_minutes is not None) or (
            self.trigger_type == "schedule"
        ) != (self.first_run_at is not None):
            raise ValueError("定时规则需要首个时间窗口和分钟间隔")
        if (self.trigger_type == "event") != (self.event_type is not None):
            raise ValueError("事件规则必须选择来源事件")
        if self.event_type and self.event_type != (
            "document.saved"
            if self.target == "document_excerpt"
            else "dolphin.report.imported"
        ):
            raise ValueError("事件与目标项目不匹配")
        return self


class AutomationView(BaseModel):
    id: UUID
    title: str
    trigger_type: Trigger
    target: Target
    enabled: bool
    project_id: str
    bot_id: UUID
    document_id: UUID | None
    event_type: str | None
    next_run_at: datetime | None
    interval_minutes: int | None
    max_runs: int
    max_concurrency: int
    runtime_seconds: int


class RunView(BaseModel):
    id: UUID
    automation_id: UUID
    trigger_key: str
    source_event_id: UUID | None
    task_id: UUID | None
    decision: Literal["dispatched", "skipped"]
    reason: str
    created_at: datetime


class Switch(m.Input):
    enabled: bool


class Stop(m.Input):
    stopped: bool | None = None
    max_runs_per_day: int | None = Field(default=None, ge=1, le=1000)

    @model_validator(mode="after")
    def changed_fields(self):
        if self.stopped is None and self.max_runs_per_day is None:
            raise ValueError("请选择调度开关或每日预算")
        return self


class Switches(BaseModel):
    stopped: bool
    max_runs_per_day: int
    owner_id: UUID


def scope(target):
    return (
        ("documents", uuid5(db.OWNER, "personal-assistant"))
        if target == "document_excerpt"
        else ("dolphin", uuid5(db.OWNER, "dolphin-reporter"))
    )


@router.get("/automation/documents", response_model=list[DocumentView])
def documents():
    with db.transaction() as c:
        db.authorize_project(c, "documents")
        return c.execute(
            "SELECT * FROM reading_documents WHERE owner_id=%s ORDER BY created_at DESC",
            (db.OWNER,),
        ).fetchall()


@router.post("/automation/documents", status_code=201, response_model=DocumentView)
def save_document(body: Document, key: Key):
    with db.transaction() as c:
        db.authorize_project(c, "documents")

        def save():
            doc = c.execute(
                """INSERT INTO reading_documents(project_id,owner_id,title,body,checksum)
                             VALUES('documents',%s,%s,%s,%s) RETURNING *""",
                (db.OWNER, body.title, body.body, digest(body.body)),
            ).fetchone()
            db.emit(
                c,
                "document.saved",
                "document",
                doc["id"],
                project="documents",
                payload={"checksum": doc["checksum"]},
            )
            return DocumentView.model_validate(doc)

        return db.once(c, key, "document.save", body, save)


@router.get("/automations", response_model=list[AutomationView])
def listing():
    with db.transaction() as c:
        return c.execute(
            """SELECT a.* FROM automations a JOIN current_owner_projects p USING(owner_id,project_id)
                            WHERE a.owner_id=%s ORDER BY created_at DESC""",
            (db.OWNER,),
        ).fetchall()


@router.post("/automations", status_code=201, response_model=AutomationView)
def create(body: Config, key: Key):
    project, bot = scope(body.target)
    with db.transaction() as c:
        db.authorize_project(c, project, bot)
        if body.document_id:
            core.row(c, "reading_documents", body.document_id)

        def save():
            data = c.execute(
                """INSERT INTO automations(owner_id,project_id,bot_id,title,trigger_type,target,document_id,event_type,
                              event_cursor,next_run_at,interval_minutes,max_runs,max_concurrency,runtime_seconds)
                              VALUES(%s,%s,%s,%s,%s,%s,%s,%s,(SELECT COALESCE(max(cursor),0) FROM event_outbox),%s,%s,%s,%s,%s) RETURNING *""",
                (
                    db.OWNER,
                    project,
                    bot,
                    body.title,
                    body.trigger_type,
                    body.target,
                    body.document_id,
                    body.event_type,
                    body.first_run_at,
                    body.interval_minutes,
                    body.max_runs,
                    body.max_concurrency,
                    body.runtime_seconds,
                ),
            ).fetchone()
            db.emit(c, "automation.created", "automation", data["id"], project=project)
            return data

        return db.once(c, key, "automation.create", body, save)


def lock(c):
    c.execute("SELECT pg_advisory_xact_lock(71305)")


@router.post("/automations/{rule_id}/enabled", response_model=AutomationView)
def enable(rule_id: UUID, body: Switch, key: Key):
    with db.transaction() as c:
        lock(c)
        rule = core.row(c, "automations", rule_id, lock=True)
        if body.enabled:
            core.active_bot(c, rule["bot_id"], rule["project_id"])

        def save():
            # Enabling starts a new event subscription at the current cursor; no stale backlog replay.
            cursor = c.execute(
                "SELECT COALESCE(max(cursor),0) AS n FROM event_outbox"
            ).fetchone()["n"]
            changed = c.execute(
                """UPDATE automations SET enabled=%s, updated_at=now(),
                                 event_cursor=CASE WHEN NOT enabled AND %s THEN %s ELSE event_cursor END WHERE id=%s RETURNING *""",
                (body.enabled, body.enabled, cursor, rule_id),
            ).fetchone()
            if not body.enabled:
                cancel_pending(c, rule_id)
            db.emit(
                c,
                "automation.enabled" if body.enabled else "automation.disabled",
                "automation",
                rule_id,
                project=rule["project_id"],
            )
            return changed

        return db.once(c, key, f"automation.enable/{rule_id}", body, save)


@router.get("/automation/control", response_model=Switches)
def settings():
    with db.transaction() as c:
        return c.execute(
            "SELECT * FROM automation_settings WHERE owner_id=%s", (db.OWNER,)
        ).fetchone()


@router.post("/automation/control", response_model=Switches)
def stop(body: Stop, key: Key):
    with db.transaction() as c:
        lock(c)

        def change():
            changed = c.execute(
                "UPDATE automation_settings SET stopped=COALESCE(%s,stopped),max_runs_per_day=COALESCE(%s,max_runs_per_day) WHERE owner_id=%s RETURNING *",
                (body.stopped, body.max_runs_per_day, db.OWNER),
            ).fetchone()
            if body.stopped:
                for rule in c.execute(
                    "SELECT id FROM automations WHERE owner_id=%s", (db.OWNER,)
                ).fetchall():
                    cancel_pending(c, rule["id"])
            db.emit(
                c,
                "automation.stop_switch",
                "owner",
                db.OWNER,
                payload=body.model_dump(),
            )
            return changed

        return db.once(c, key, "automation.control", body, change)


def cancel_pending(c, rule_id):
    rows = c.execute(
        """SELECT t.* FROM automation_runs r JOIN tasks t ON t.id=r.task_id
                      WHERE automation_id=%s AND t.status IN ('queued','assigned','retrying','running','blocked')
                      ORDER BY t.created_at FOR UPDATE OF t""",
        (rule_id,),
    ).fetchall()
    for task in rows:
        if task["status"] == "running":
            c.execute(
                "UPDATE task_runs SET status='cancelled',updated_at=now() WHERE task_id=%s AND attempt=%s",
                (task["id"], task["attempt"]),
            )
        core.change_status(
            c, task, "cancelled", "automation", reason="自动化停止开关已触发"
        )
        core.sync_request(c, task["request_id"])


@router.get("/automations/{rule_id}/runs", response_model=list[RunView])
def runs(rule_id: UUID):
    with db.transaction() as c:
        core.row(c, "automations", rule_id)
        return c.execute(
            "SELECT * FROM automation_runs WHERE automation_id=%s ORDER BY created_at DESC LIMIT 200",
            (rule_id,),
        ).fetchall()


def dispatch(c, rule, trigger_key, source=None):
    prior = c.execute(
        "SELECT * FROM automation_runs WHERE automation_id=%s AND trigger_key=%s",
        (rule["id"], trigger_key),
    ).fetchone()
    if prior:
        return prior
    control = c.execute(
        "SELECT * FROM automation_settings WHERE owner_id=%s FOR UPDATE",
        (rule["owner_id"],),
    ).fetchone()
    count = c.execute(
        """SELECT count(*) AS total,count(*) FILTER(WHERE t.status IN ('queued','assigned','running','retrying','waiting_approval')) AS busy
                       FROM automation_runs r JOIN tasks t ON t.id=r.task_id WHERE r.automation_id=%s""",
        (rule["id"],),
    ).fetchone()
    today = c.execute(
        """SELECT count(*) AS n FROM automation_runs r JOIN automations a ON a.id=r.automation_id WHERE a.owner_id=%s
                       AND decision='dispatched' AND r.created_at>=date_trunc('day',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'""",
        (rule["owner_id"],),
    ).fetchone()["n"]
    scoped = c.execute(
        """SELECT pl.max_runs_per_day AS project_max,bl.max_runs_per_day AS bot_max,
                         (SELECT count(*) FROM automation_runs r JOIN automations a ON a.id=r.automation_id
                          WHERE a.project_id=%s AND r.decision='dispatched' AND r.created_at>=date_trunc('day',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC') AS project_n,
                         (SELECT count(*) FROM automation_runs r JOIN automations a ON a.id=r.automation_id
                          WHERE a.bot_id=%s AND r.decision='dispatched' AND r.created_at>=date_trunc('day',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC') AS bot_n
                         FROM (SELECT 1) s LEFT JOIN automation_project_limits pl ON pl.project_id=%s
                         LEFT JOIN automation_bot_limits bl ON bl.bot_id=%s""",
        (rule["project_id"], rule["bot_id"], rule["project_id"], rule["bot_id"]),
    ).fetchone()
    reason = None
    if control["stopped"] or not rule["enabled"]:
        reason = "自动化已停止"
    elif count["total"] >= rule["max_runs"] or today >= control["max_runs_per_day"]:
        reason = "运行预算已用尽"
    elif scoped["project_max"] and scoped["project_n"] >= scoped["project_max"]:
        reason = "项目当天的运行预算已用尽"
    elif scoped["bot_max"] and scoped["bot_n"] >= scoped["bot_max"]:
        reason = "成员当天的运行预算已用尽"
    elif count["busy"] >= rule["max_concurrency"]:
        reason = "已达到并发上限"
    try:
        core.active_bot(c, rule["bot_id"], rule["project_id"])
    except HTTPException:
        reason = "成员或项目授权不可用"
    task_id = None
    if reason is None:
        req = core.new_request(
            c,
            m.RequestCreate(
                project_id=rule["project_id"],
                title=rule["title"],
                objective=rule["title"],
            ),
        )
        task = core.new_task(
            c,
            m.TaskCreate(
                request_id=req["id"],
                assignee_bot_id=rule["bot_id"],
                title=rule["title"],
                objective=rule["title"],
                acceptance_criteria=["固定来源和校验和，生成可追溯的只读摘录"],
            ),
            f"automation/{rule['id']}/{trigger_key}",
        )
        task_id = task["id"]
        c.execute(
            "UPDATE tasks SET execution_mode='local_readonly' WHERE id=%s", (task_id,)
        )
    run = c.execute(
        """INSERT INTO automation_runs(automation_id,trigger_key,source_event_id,task_id,decision,reason)
                     VALUES(%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            rule["id"],
            trigger_key,
            source,
            task_id,
            "skipped" if reason else "dispatched",
            reason or "R0 项目授权及预算已校验",
        ),
    ).fetchone()
    db.emit(
        c,
        "automation.run." + run["decision"],
        "automation_run",
        run["id"],
        project=rule["project_id"],
        correlation=req["id"] if task_id else rule["id"],
        payload={"task_id": task_id, "reason": run["reason"]},
    )
    return run


@router.post("/automations/{rule_id}/run", status_code=201, response_model=RunView)
def run(rule_id: UUID, key: Key):
    with db.transaction() as c:
        lock(c)
        rule = core.row(c, "automations", rule_id, lock=True)
        if rule["trigger_type"] != "manual":
            raise HTTPException(409, "请选择手动触发规则")
        return db.once(
            c,
            key,
            f"automation.run/{rule_id}",
            {},
            lambda: dispatch(c, rule, "manual:" + key),
        )


def tick(c):
    """Coalesce overdue schedule slots. Consume each subscribed event once per rule."""
    lock(c)
    if c.execute(
        "SELECT stopped FROM automation_settings WHERE owner_id=%s", (db.OWNER,)
    ).fetchone()["stopped"]:
        return False
    work = False
    for rule in c.execute("""SELECT * FROM automations WHERE enabled AND
                           ((trigger_type='schedule' AND next_run_at<=now()) OR trigger_type='event') ORDER BY created_at FOR UPDATE""").fetchall():
        if rule["trigger_type"] == "schedule":
            dispatch(c, rule, "schedule:" + rule["next_run_at"].isoformat())
            c.execute(
                "UPDATE automations SET next_run_at=now()+make_interval(mins=>interval_minutes) WHERE id=%s",
                (rule["id"],),
            )
            work = True
        else:
            events = c.execute(
                """SELECT cursor,event_id,aggregate_id FROM event_outbox WHERE project_id=%s AND event_type=%s AND cursor>%s
                                ORDER BY cursor LIMIT 20""",
                (rule["project_id"], rule["event_type"], rule["event_cursor"]),
            ).fetchall()
            for event in events:
                dispatch(c, rule, "event:" + str(event["event_id"]), event["event_id"])
                c.execute(
                    "UPDATE automations SET event_cursor=%s WHERE id=%s",
                    (event["cursor"], rule["id"]),
                )
                work = True
    return work


def excerpt(text):
    sentences = [
        s.strip()
        for s in re.findall(
            r"[^。！？.!?\n]+(?:[。！？.!?]+|$)", text.strip(), re.MULTILINE
        )
        if s.strip()
    ]
    return "\n".join(sentences[:2])[:1200] or text.strip()[:1200]


class LocalOutput(BaseModel):
    name: Literal["source-excerpt.md"]
    mime_type: Literal["text/markdown"]
    content: str = Field(min_length=1, max_length=16000)
    source: Literal["local_record"]
    source_id: UUID
    source_digest: str = Field(pattern="^[a-f0-9]{64}$")


def bind_snapshot(c, task, envelope):
    rule = c.execute(
        """SELECT a.*,r.source_event_id FROM automations a JOIN automation_runs r ON a.id=r.automation_id WHERE r.task_id=%s""",
        (task["id"],),
    ).fetchone()
    if not rule:
        return None
    gate(c, rule)
    if rule["target"] == "document_excerpt":
        document_id = rule["document_id"]
        if rule["trigger_type"] == "event":
            document_id = c.execute(
                "SELECT aggregate_id FROM event_outbox WHERE event_id=%s AND project_id=%s AND event_type='document.saved'",
                (rule["source_event_id"], task["project_id"]),
            ).fetchone()["aggregate_id"]
        doc = core.row(c, "reading_documents", document_id)
        source_id, checksum = doc["id"], doc["checksum"]
    else:
        event = rule["source_event_id"]
        report = c.execute(
            """SELECT id,source_digest FROM pilot_reports WHERE project_id=%s AND
                            (%s::uuid IS NULL OR id=(SELECT aggregate_id FROM event_outbox WHERE event_id=%s))
                            ORDER BY end_time DESC,imported_at DESC LIMIT 1""",
            (task["project_id"], event, event),
        ).fetchone()
        if not report:
            raise HTTPException(409, "该项目暂无已导入报表")
        source_id, checksum = report["id"], report["source_digest"]
    envelope["input_artifacts"] = [str(source_id)]
    envelope["scope"]["domain_ids"] = [
        "documents" if rule["target"] == "document_excerpt" else "engineering"
    ]
    envelope["budget"]["max_runtime_seconds"] = rule["runtime_seconds"]
    envelope["output_contract"] = LocalOutput.model_json_schema()
    # Snapshot pin references only: the source text stays in its scoped table.
    return "builtin." + rule["target"], f"{rule['target']}:{source_id}:{checksum}"


def gate(c, rule):
    control = c.execute(
        "SELECT stopped FROM automation_settings WHERE owner_id=%s", (db.OWNER,)
    ).fetchone()
    if control["stopped"] or not rule["enabled"]:
        raise HTTPException(409, "自动化已停止")
    core.active_bot(c, rule["bot_id"], rule["project_id"])


def execute(c, task, run):
    rule = c.execute(
        """SELECT a.* FROM automation_runs r JOIN automations a ON a.id=r.automation_id WHERE r.task_id=%s""",
        (task["id"],),
    ).fetchone()
    if not rule:
        raise ValueError("缺少自动化来源")
    gate(c, rule)
    target, source_id, checksum = run["runtime_session_ref"].split(":")
    if "builtin." + target != run["runtime_adapter"] or run["input_snapshot"][
        "input_artifacts"
    ] != [source_id]:
        raise ValueError("来源固定版本不符")
    if target == "document_excerpt":
        doc = core.row(c, "reading_documents", UUID(source_id))
        if doc["project_id"] != task["project_id"] or digest(doc["body"]) != checksum:
            raise ValueError("摘录来源校验失败")
        body = f"# {doc['title']}\n\n{excerpt(doc['body'])}"
    else:
        report = core.row(c, "pilot_reports", UUID(source_id))
        if (
            report["project_id"] != task["project_id"]
            or report["source_digest"] != checksum
        ):
            raise ValueError("报表来源校验失败")
        body = f"# {report['appname']} / {report['platform']}\n\n窗口 {report['begin_time']} 至 {report['end_time']}。事件 {report['event_total']} 次，错误 {report['error_total']} 次。根因未知。"
    return LocalOutput(
        name="source-excerpt.md",
        mime_type="text/markdown",
        content=body + "\n\n来源：" + source_id,
        source="local_record",
        source_id=source_id,
        source_digest=checksum,
    )


class Budget(m.Input):
    project_id: m.Project
    bot_id: UUID | None = None
    max_runs_per_day: int = Field(ge=1, le=1000)


@router.get("/automation/budgets", response_model=list[Budget])
def budgets(project_id: m.Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            """SELECT project_id,NULL::uuid AS bot_id,max_runs_per_day FROM automation_project_limits WHERE project_id=%s
                  UNION ALL SELECT m.project_id,l.bot_id,l.max_runs_per_day FROM automation_bot_limits l JOIN current_bot_memberships m USING(bot_id)
                  WHERE m.project_id=%s""",
            (project_id, project_id),
        ).fetchall()


@router.post("/automation/budgets", response_model=Budget)
def budget(body: Budget, key: Key):
    with db.transaction() as c:
        lock(c)
        db.authorize_project(c, body.project_id, body.bot_id)

        def save():
            if body.bot_id:
                c.execute(
                    """INSERT INTO automation_bot_limits VALUES(%s,%s) ON CONFLICT(bot_id)
                             DO UPDATE SET max_runs_per_day=EXCLUDED.max_runs_per_day""",
                    (body.bot_id, body.max_runs_per_day),
                )
            else:
                c.execute(
                    """INSERT INTO automation_project_limits VALUES(%s,%s) ON CONFLICT(project_id)
                             DO UPDATE SET max_runs_per_day=EXCLUDED.max_runs_per_day""",
                    (body.project_id, body.max_runs_per_day),
                )
            db.emit(
                c,
                "automation.budget.updated",
                "owner",
                db.OWNER,
                project=body.project_id,
                payload=body.model_dump(),
            )
            return body

        return db.once(c, key, "automation.budget", body, save)
