"""Local read-only intent routing. Explicit project selection precedes every retrieval."""

import re
from uuid import UUID

from apps.api.db import authorize_project

from .pilot import Investigation, Question, check, finding_from_report, lookup

REPORT_ID = re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b")


def investigation_reply(conn, project, text):
    check(conn, project, "dolphin-investigator")
    match = REPORT_ID.search(text)
    if not match:
        return {
            "source": "system",
            "text": "请提供报表编号和待查现象。可以先向 Dolphin 错误报表 Bot 发送“最近报表”。",
        }
    issue = (text[: match.start()] + " " + text[match.end() :]).strip(" ：:，,。\n")
    if len(issue) < 2 or len(issue) > 600:
        return {"source": "system", "text": "请用 2 至 600 字描述该报表关联的现象。"}
    result = finding_from_report(
        conn,
        Investigation(project_id=project, report_id=UUID(match.group()), issue=issue),
    )
    return {
        "source": "pilot_investigation",
        "text": result["symptoms"]
        + " 根因未知。"
        + result["recommendation"]
        + "。调查编号 "
        + str(result["id"])
        + "。",
        "finding_id": str(result["id"]),
        "evidence_refs": result["evidence_refs"],
    }


def assistant_reply(conn, project, text, *, deterministic_only=False):
    authorize_project(conn, project)
    if (
        any(x in text for x in ("排查", "调查"))
        and REPORT_ID.search(text)
        and project == "dolphin"
    ):
        return investigation_reply(conn, project, text)
    if text.startswith(("客服 ", "QA ", "客服：", "QA：")):
        question = text[3:].strip()
        if not question or len(question) > 600:
            return {"source": "system", "text": "请提供一个不超过 600 字的 SDK 问题。"}
        result = lookup(conn, Question(project_id=project, question=question))
        evidence = result.get("source_ref") or result.get("gap_id")
        return {
            "source": "sdk-qa",
            "text": result["answer"] + (f" 参考 {evidence}" if evidence else ""),
        }
    if any(x in text for x in ("报表", "错误率")) and project == "dolphin":
        check(conn, project, "dolphin-reporter")
        rows = conn.execute(
            """SELECT id,appname,platform,begin_time,end_time,event_total,error_total FROM pilot_reports
            WHERE project_id=%s ORDER BY end_time DESC,imported_at DESC LIMIT 3""",
            (project,),
        ).fetchall()
        if not rows:
            return {"source": "system", "text": "Dolphin 项目还没有可读取的报表。"}
        lines = [
            f"{r['appname']} · {r['platform']} · {r['begin_time']} 至 {r['end_time']} · {r['error_total']} 次错误 / {r['event_total']} 次事件。报表编号 {r['id']}"
            for r in rows
        ]
        return {
            "source": "dolphin-reporter",
            "text": "Dolphin 最近的报表记录如下。\n\n"
            + "\n\n".join(lines)
            + "\n\n如需定位具体问题，请发送“调查 报表编号 待查现象”。",
        }
    if any(x in text for x in ("任务", "进度", "阻塞", "交付", "待办")):
        rows = conn.execute(
            """SELECT title,status FROM tasks WHERE project_id=%s ORDER BY updated_at DESC LIMIT 8""",
            (project,),
        ).fetchall()
        names = {
            "queued": "排队",
            "assigned": "已分派",
            "running": "执行中",
            "waiting_for_input": "待补充",
            "waiting_approval": "待批准",
            "completed": "已交付",
            "failed": "失败",
            "cancelled": "已取消",
            "blocked": "阻塞",
            "retrying": "重试中",
            "unknown_outcome": "结果待核验",
        }
        return {
            "source": "organization",
            "text": (
                "本项目最近的任务\n"
                + "\n".join(
                    f"• {r['title']} · {names.get(r['status'], r['status'])}"
                    for r in rows
                )
            )
            if rows
            else "当前项目暂无任务。可引用一条消息创建请求或任务。",
        }
    if deterministic_only:
        return None
    from .text_runtime import pending

    if response := pending(conn, text):
        return response
    return assistant_help(project)


def assistant_help(project):
    return {
        "source": "organization",
        "text": f"当前项目是 {project}。我可以查看任务进度，用“客服：问题”查询该项目已确认的 SDK 记录；在 Dolphin 项目也可以查看最近报表或按编号发起调查。",
    }
