"""Attach data-minimized evidence to an investigation using the pinned local parser."""

import json
import os
import subprocess
import sys
from datetime import datetime
from functools import cache
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from apps.api import capabilities, db
from apps.api.db import command, emit, transaction

from .pilot import EXTENSION, Body, Platform

router = APIRouter(tags=["调查日志证据"])
PIN = "62a4fe97090d18d39ae32983d7248648075a1f9e"
CHECKSUM = "ac5f41673fc044097eb9d755c9cf1bf9b47ef49d3ef299882e514c3dedc4545c"
# Exact templates audited in the semantic map at PIN, sections 5.6 and 6.
SEMANTICS = {
    "play original preview started": "播放原唱试听",
    "ready sing countdown started": "演唱准备倒计时开始",
    "ready sing countdown finished": "演唱准备倒计时结束",
    "start singing playback": "播放伴奏，开始正式演唱",
    "handle vocal play start": "音频开始播放回调",
    "handle vocal play end": "音频播放结束",
    "report sing start": "上报演唱开始",
    "report sing end": "上报演唱结束",
    "stop vocal playback": "停止音频播放",
    "handle vocal play fail": "播放失败",
    "play failed": "播放失败",
    "mic muted while singing": "演唱中被闭麦",
    "handle rtc device kicked": "音频被抢占（RTC 被挤下线）",
}


@cache
def parser_source():
    repo = Path(
        os.environ.get(
            "PAO_DOLPHIN_BEHAVIOR_REPO",
            Path(__file__).resolve().parents[3] / "dolphin-behavior-analysis",
        )
    )
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "show", PIN + ":scripts/parse_dolphin_log.py"],
            check=True,
            capture_output=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "本机未接入已审计版本的 Dolphin 日志解析器") from exc
    if sha256(result.stdout).hexdigest() != CHECKSUM:
        raise HTTPException(503, "本机解析器版本校验失败")
    return result.stdout


class LogInput(Body):
    project_id: str
    appname: str = Field(min_length=1, max_length=100)
    platform: Platform
    excerpt: str = Field(min_length=1, max_length=64000)


class Node(BaseModel):
    time: str
    line: int
    observation: str


class LogEvidence(BaseModel):
    id: UUID
    finding_id: UUID
    skill_version: str
    input_digest: str
    timeline: list[Node]
    ignored_lines: int
    created_at: datetime


def scoped_finding(conn, fid, project):
    db.authorize_project(conn, project)
    capabilities.require_schema(conn, EXTENSION)
    row = conn.execute(
        """SELECT r.* FROM pilot_findings f JOIN pilot_reports r ON r.id=f.report_id AND r.project_id=f.project_id
      WHERE f.id=%s AND f.project_id=%s""",
        (fid, project),
    ).fetchone()
    if not row:
        raise HTTPException(404, "当前项目无此调查")
    return row


@router.get(
    "/extensions/dolphin-data/investigations/{finding_id}/log-evidence",
    response_model=list[LogEvidence],
)
def list_evidence(finding_id: UUID, project_id: str):
    with transaction() as c:
        scoped_finding(c, finding_id, project_id)
        return c.execute(
            "SELECT * FROM investigation_log_evidence WHERE finding_id=%s ORDER BY created_at",
            (finding_id,),
        ).fetchall()


@router.post(
    "/extensions/dolphin-data/investigations/{finding_id}/log-evidence",
    response_model=LogEvidence,
)
def log_evidence(finding_id: UUID, body: LogInput):
    with command() as c:
        capabilities.require_enabled(c, EXTENSION)
        scope = scoped_finding(c, finding_id, body.project_id)
        if (body.appname, body.platform) != (scope["appname"], scope["platform"]):
            raise HTTPException(422, "声明的应用或平台与调查不符")
        digest = sha256(body.excerpt.encode()).hexdigest()
        c.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,39))",
            (str(finding_id) + digest,),
        )
        prior = c.execute(
            "SELECT * FROM investigation_log_evidence WHERE finding_id=%s AND input_digest=%s",
            (finding_id, digest),
        ).fetchone()
        if prior:
            return prior
        with TemporaryDirectory() as tmp:
            script = Path(tmp) / "parser.py"
            script.write_bytes(parser_source())
            proc = subprocess.run(
                [sys.executable, "-I", str(script), "-"],
                check=False,
                input=body.excerpt,
                text=True,
                capture_output=True,
                timeout=6,
                cwd=tmp,
                env={"LANG": "en_US.UTF-8"},
            )
        if proc.returncode:
            raise HTTPException(422, "解析器无法读取输入节选")
        timeline = []
        for line in proc.stdout.splitlines():
            item = json.loads(line)
            meaning = SEMANTICS.get(item["message"])
            if meaning:
                try:
                    observed = datetime.strptime(
                        item["ts"], "%Y-%m-%d %H:%M:%S.%f"
                    ).replace(microsecond=0)
                except ValueError:
                    continue
                if scope["begin_time"] <= observed <= scope["end_time"]:
                    timeline.append(
                        {
                            "time": item["ts"],
                            "line": item["line"],
                            "observation": meaning,
                        }
                    )
        if not timeline:
            raise HTTPException(422, "该时间窗内没有匹配已审计模板的 Dolphin 事件")
        timeline.sort(key=lambda item: (item["time"], item["line"]))
        row = c.execute(
            """INSERT INTO investigation_log_evidence(finding_id,input_digest,skill_version,timeline,ignored_lines)
          VALUES(%s,%s,%s,%s,%s) RETURNING *""",
            (
                finding_id,
                digest,
                PIN,
                Jsonb(timeline),
                len(body.excerpt.splitlines()) - len(timeline),
            ),
        ).fetchone()
        emit(
            c,
            "investigation.evidence.attached",
            "finding",
            finding_id,
            project=body.project_id,
            payload={"evidence_id": row["id"], "skill_version": PIN},
        )
        return row
