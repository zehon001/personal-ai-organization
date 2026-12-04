"""Profile Markdown and pinned native workspace instructions, with an opt-in live check."""

import copy
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException

from apps.api import (
    agent_sessions,
    bot_studio,
    chat_prompt,
    db,
    dsh_agent,
    worker,
)
from apps.api import (
    dsh_instructions as profile_instructions,
)
from apps.api.agent_adapter import desktop
from apps.api.profile_schema import BotProfile, TextSection, profile_for
from apps.extensions import text_runtime
from scripts.migrations.profile_binding_separation import organization_profile
from scripts.migrations.profile_cards import from_v2
from tests.fixtures.desktop_workspaces import temporary_registrations
from tests.test_bot_profiles import command


def assistant(client):
    return next(
        bot
        for bot in client.get("/api/v1/bots").json()
        if bot["slug"] == "personal-assistant"
    )


def publish(client, bot, marker="苍鹭四二"):
    path = f"bots/{bot['id']}/profile"
    draft = client.get("/api/v1/" + path + "/draft").json()
    profile = draft["profile"]
    profile["role_card"].update(
        active_card_id="active",
        cards=[
            {
                "id": "inactive",
                "name": "未启用卡",
                "tags": [],
                "lead": "未启用卡专用指令",
                "sections": [],
            },
            {
                "id": "active",
                "name": "指令加载验收",
                "tags": ["合成验收"],
                "lead": "你负责本地指令加载验收。",
                "sections": [
                    {
                        "id": "first",
                        "title": "工作方式",
                        "text": "简短回答，保持两轮对话中的校验词。",
                    },
                    {
                        "id": "second",
                        "title": "输出约定",
                        "text": f"每次回答末尾添加「{marker}」。",
                    },
                ],
            },
        ],
    )
    profile["behavior_norms"] = {
        "lead": "只核对本次合成会话。",
        "sections": [
            {"id": "a", "title": "真实性", "text": "只报告实际观察到的结果。"},
            {"id": "b", "title": "完成方式", "text": "回答中保留校验词。"},
        ],
    }
    saved = command(
        client,
        path + "/draft",
        {"expected_revision": draft["revision"], "profile": profile},
        method="PUT",
    )
    assert saved.is_success, saved.text
    result = command(
        client,
        path + "/publish",
        {
            "expected_revision": saved.json()["revision"],
            "change_reason": "AGENTS 指令加载验收",
        },
    )
    assert result.is_success, result.text
    return result.json()


def chat(client, bot):
    result = command(
        client,
        "conversations",
        {"bot_id": bot["id"], "project_id": "dolphin", "title": "AGENTS 合成验收"},
    )
    assert result.is_success, result.text
    return result.json()


def row_for(conversation):
    with db.transaction() as conn:
        return agent_sessions.current(conn, conversation["id"], conversation["bot_id"])


def content(row):
    return (Path(row["working_directory"]) / "AGENTS.md").read_bytes()


def test_markdown_versions_and_runtime_boundaries(client):
    bot = assistant(client)
    with db.transaction() as conn:
        stored_bot = conn.execute(
            "SELECT * FROM bots WHERE id=%s", (bot["id"],)
        ).fetchone()
        raw = conn.execute(
            "SELECT * FROM bot_profile_versions WHERE bot_id=%s ORDER BY version_number LIMIT 1",
            (bot["id"],),
        ).fetchone()
        original = copy.deepcopy(raw["profile"])
        profile = profile_for(bot_studio.lookup_version(conn, stored_bot, raw["id"]))
        legacy_v1 = chat_prompt.agents_markdown(profile)
        assert raw["profile"] == original
    assert "## 角色卡" in legacy_v1 and "## 行为规范" in legacy_v1
    assert profile.role_card.active_card.lead in legacy_v1
    split = from_v2(
        {
            "identity": {"display_name": "旧版验收", "slug": "legacy-fixture"},
            "role": {
                "mission": "旧使命",
                "responsibilities": ["旧职责"],
                "non_responsibilities": ["旧边界"],
                "quality_standards": ["旧质量"],
                "escalation_rules": ["旧升级"],
            },
            "persona": {
                "tone": "旧语气",
                "summary": "旧人设",
                "communication_rules": ["旧沟通"],
            },
        }
    )
    split = BotProfile.model_validate(organization_profile(split))
    markdown = chat_prompt.agents_markdown(split)
    for phrase in (
        "旧使命",
        "旧职责",
        "旧边界",
        "旧质量",
        "旧升级",
        "旧语气",
        "旧人设",
        "旧沟通",
    ):
        assert phrase in markdown
    assert '"responsibilities"' not in markdown and '"tone"' not in markdown
    assert "不能调用工具" not in markdown
    assert "运行实例提供的工具" in markdown
    assert "DSH" not in markdown
    assert "不能调用工具" in chat_prompt.prompt(split, "本机消息")[0]["content"]
    current = chat_prompt.native_session_prompt(split, "本轮消息")
    assert current == [{"role": "user", "content": "本轮消息"}]
    split.organization_context.context_sections.append("knowledge")
    dynamic = chat_prompt.native_session_prompt(
        split,
        "本轮消息",
        project="dolphin",
        include_project=True,
        authorized_refs={"knowledge_refs": ["authorized-version"]},
        quoted=[{"role": "user", "content": "显式引用：证据"}],
    )
    assert "dolphin" in dynamic[0]["content"] and "显式引用：证据" in str(dynamic)
    assert "旧职责" not in str(dynamic)
    assert "authorized-version" in str(dynamic)


def test_published_file_and_session_snapshots(client, desktop_dsh, monkeypatch):
    bot = assistant(client)
    prompts = []

    def invoke(config, key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        prompts.append(prompt)
        return "记录固定指令", 2

    monkeypatch.setattr(desktop, "invoke", invoke)

    def turn(conversation, text):
        path = f"conversations/{conversation['id']}/messages"
        sent = command(client, path, {"text": text})
        assert sent.is_success, sent.text
        claimed = text_runtime.claim(compatible=True)
        assert claimed
        text_runtime.generate(None, claimed)
        return client.get("/api/v1/" + path).json()[-1]

    first = publish(client, bot)
    with db.transaction() as conn:
        archived = (
            conn.execute(
                "SELECT instruction_markdown FROM bot_profile_versions WHERE id=%s",
                (first["id"],),
            )
            .fetchone()["instruction_markdown"]
            .encode()
        )
    old = chat(client, bot)
    assert turn(old, "记录当前指令")["delivery_status"] == "completed"
    old_row = row_for(old)
    old_bytes = content(old_row)
    assert old_bytes == archived
    assert "未启用卡专用指令" not in old_bytes.decode()
    assert old_bytes.decode().index("#### 工作方式") < old_bytes.decode().index(
        "#### 输出约定"
    )
    assert old_bytes.decode().index("### 真实性") < old_bytes.decode().index(
        "### 完成方式"
    )
    assert old_row["instructions_sha256"] == hashlib.sha256(old_bytes).hexdigest()
    request = command(
        client,
        "requests",
        {
            "project_id": "dolphin",
            "title": "指令隔离验收",
            "objective": "核对独立目录",
        },
    )
    assert request.is_success, request.text
    task = command(
        client,
        "tasks",
        {
            "request_id": request.json()["id"],
            "title": "指令隔离验收",
            "objective": "只核对本任务的合成说明",
            "assignee_bot_id": bot["id"],
            "execution_mode": "agent_runtime",
        },
    )
    assert task.is_success, task.text
    assert worker.claim_one() and worker.finish_one() and worker.finish_one()
    with db.transaction() as conn:
        task_row = conn.execute(
            """SELECT s.* FROM agent_sessions s JOIN task_runs r ON r.id=s.task_run_id
               WHERE r.task_id=%s""",
            (task.json()["id"],),
        ).fetchone()
    assert task_row["working_directory"] != old_row["working_directory"]
    assert content(task_row) == old_bytes
    assert "苍鹭四二" not in str(prompts[-1]) and "不能调用工具" not in str(prompts[-1])
    second = publish(client, bot, "银杏六八")
    new = chat(client, bot)
    assert turn(new, "记录新发布指令")["delivery_status"] == "completed"
    new_row = row_for(new)
    assert new_row["profile_version_id"] != old_row["profile_version_id"]
    assert "银杏六八" in content(new_row).decode()
    assert content(old_row) == old_bytes
    assert content(task_row) == old_bytes
    assert old_row["working_directory"] != new_row["working_directory"]
    path = Path(old_row["working_directory"]) / "AGENTS.md"
    path.unlink()
    before = len(prompts)
    assert turn(old, "旧会话缺少指令时不得派发")["delivery_status"] == "failed"
    assert len(prompts) == before and not path.exists()
    path.write_bytes(old_bytes)
    path.chmod(0o600)
    path.write_text("被修改的指令")
    with pytest.raises(HTTPException, match="AGENTS.md"):
        profile_instructions.verify_file(path.parent, old_row["instructions_sha256"])
    assert (
        client.get(f"/api/v1/bots/{bot['id']}/profile?version_id={first['id']}").json()[
            "profile"
        ]
        == first["profile"]
    )
    assert second["id"] != first["id"]


def test_native_thread_only_seeds_root_once(client, desktop_dsh, monkeypatch):
    bot = assistant(client)
    publish(client, bot)
    conversation = chat(client, bot)
    path = f"conversations/{conversation['id']}/messages"

    def send(text, **scope):
        result = command(
            client, path, {"text": text, "client_message_id": str(uuid4()), **scope}
        )
        assert result.is_success, result.text
        return result.json()

    prompts = []

    def invoke(config, key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        prompts.append(prompt)
        return "原生历史中的回复", 1

    monkeypatch.setattr(desktop, "invoke", invoke)

    def complete():
        job = text_runtime.claim(compatible=True)
        assert job
        text_runtime.generate(None, job)
        return str(prompts[-1])

    root = send("线程的根消息")
    complete()
    topic = command(client, f"messages/{root['id']}/threads", {}).json()
    send("第一轮分支问题", thread_id=topic["id"])
    first = complete()
    assert "显式引用：线程的根消息" in first
    send("第二轮分支问题", thread_id=topic["id"])
    second = complete()
    assert "第二轮分支问题" in second
    assert all(
        previous not in second
        for previous in (
            "线程的根消息",
            "第一轮分支问题",
            "原生历史中的回复",
            "苍鹭四二",
        )
    )
    send("明确再引用", thread_id=topic["id"], reply_to_message_id=root["id"])
    assert "显式引用：线程的根消息" in complete()


@pytest.mark.skipif(
    os.environ.get("PAO_AGENTS_LIVE") != "1", reason="requires real desktop DSH"
)
def test_live_agents_two_turns_and_native_baseline(client, monkeypatch, tmp_path):
    assert desktop.health_check().connected
    calls = []
    original = dsh_agent.call

    def record(method, request):
        result = original(method, request)
        if method in ("workspace/create", "session/create", "session/prompt"):
            calls.append({"method": method, "request": copy.deepcopy(request)})
        return result

    monkeypatch.setattr(dsh_agent, "call", record)
    with temporary_registrations(tmp_path):
        bot = assistant(client)
        first = publish(client, bot)
        conversation = chat(client, bot)
        assert row_for(conversation) is None
        outputs = []
        for text in (
            "记住本轮校验词「海棠七三」。请简短确认。",
            "刚才的校验词是什么？",
        ):
            sent = command(
                client,
                f"conversations/{conversation['id']}/messages",
                {"text": text, "client_message_id": str(uuid4())},
            )
            assert sent.is_success, sent.text
            claimed = text_runtime.claim(compatible=True)
            assert claimed is not None
            text_runtime.generate(None, claimed)
            replies = client.get(
                f"/api/v1/conversations/{conversation['id']}/messages"
            ).json()
            reply = replies[-1]
            assert reply["delivery_status"] == "completed", reply
            answer = reply["content"]["text"]
            outputs.append(answer)
            assert "苍鹭四二" in answer
        assert "海棠七三" in outputs[1]
        row = row_for(conversation)
        assert row["native_workspace_id"] and row["status"] == "ready"
        actual = content(row).decode()
        assert "苍鹭四二" in actual
        prompts = [item for item in calls if item["method"] == "session/prompt"]
        assert len(prompts) == 2
        assert "海棠七三" not in prompts[1]["request"]["content"][0]["text"]
        for request in prompts:
            text = request["request"]["content"][0]["text"]
            assert (
                "苍鹭四二" not in text
                and "Bot 配置" not in text
                and "## 角色卡" not in text
            )
        events = original(
            "session/events",
            {
                "address": {"kind": "session", "sessionId": row["native_session_id"]},
                "maxMessages": 64,
            },
        )
        baseline = []

        def collect(value):
            if isinstance(value, dict):
                if (
                    value.get("type") == "user/message"
                    and value.get("data", {}).get("source", {}).get("kind")
                    == "agent-instructions"
                ):
                    baseline.append(value)
                for item in value.values():
                    collect(item)
            elif isinstance(value, list):
                for item in value:
                    collect(item)

        collect(events)
        assert len(baseline) == 1, len(baseline)
        loaded = json.dumps(baseline, ensure_ascii=False)
        assert "苍鹭四二" in loaded
        assert "未启用卡专用指令" not in loaded and "从根目录工作" not in loaded
        second = publish(client, bot, "银杏六八")
        fresh = chat(client, bot)
        sent = command(
            client,
            f"conversations/{fresh['id']}/messages",
            {"text": "核对新发布的固定指令"},
        )
        assert sent.is_success, sent.text
        claimed = text_runtime.claim(compatible=True)
        assert claimed
        text_runtime.generate(None, claimed)
        fresh_row = row_for(fresh)
        assert fresh_row["profile_version_id"] != row["profile_version_id"]
        assert "银杏六八" in content(fresh_row).decode()
        assert content(row).decode() == actual
        if dest := os.environ.get("PAO_AGENTS_EVIDENCE"):
            target = Path(dest)
            target.mkdir(parents=True, exist_ok=True)
            (target / "AGENTS.example.md").write_text(actual)
            evidence = {
                "runtime": desktop.health_check().effective_selection.model_dump(),
                "profile_versions": [first["id"], second["id"]],
                "session_id": row["native_session_id"],
                "cwd_has_agents_md": True,
                "agents_md_sha256": row["instructions_sha256"],
                "native_instruction_baselines": len(baseline),
                "native_instruction_source": baseline[0]["data"]["source"],
                "session_snapshots": [
                    {
                        "profile_version_id": str(snapshot["profile_version_id"]),
                        "cwd": snapshot["working_directory"],
                        "agents_md_sha256": snapshot["instructions_sha256"],
                    }
                    for snapshot in (row, fresh_row)
                ],
                "requests": calls,
                "responses": outputs,
            }
            serialized = json.dumps(evidence, ensure_ascii=False, indent=2).replace(
                str(tmp_path), "[临时测试根]"
            )
            (target / "native-requests.json").write_text(serialized + "\n")
        for snapshot in (row, fresh_row):
            assert command(
                client, f"agent-sessions/{snapshot['id']}/close", {}
            ).is_success


def test_migration_preserves_published_instruction_bytes_and_receipt(
    revision_99_database,
):
    from psycopg.types.json import Jsonb

    from scripts.migrations import profile_cards
    from scripts.migrations import profile_instructions as instruction_migration

    with db.transaction() as conn:
        bot = conn.execute(
            "SELECT * FROM bots WHERE slug='personal-assistant'"
        ).fetchone()
        seed = conn.execute(
            "SELECT profile FROM bot_profile_versions WHERE id=%s",
            (bot["current_profile_version_id"],),
        ).fetchone()
        profile = profile_cards.from_v1(bot, seed["profile"])
        marker = "去重验收专用正文"
        shared = "同时写进角色卡和规范小节的正文"
        profile.role_card.active_card.sections.append(
            TextSection(id="card-overlap", title="工作约定", text=shared)
        )
        profile.behavior_norms.sections.append(
            TextSection(id="norm-overlap", title="共同要求", text=shared)
        )
        profile.behavior_norms.lead = marker
        profile.context.system_instruction = marker
        profile.advanced.custom_prompt_appendix = marker
        historical = profile.model_dump(mode="json")
        historical["context"]["context_sections"] = [
            "role",
            "persona",
            "current_user_message",
        ]
        version = conn.execute(
            """INSERT INTO bot_profile_versions
            (bot_id,version_number,profile_schema_version,profile,change_reason,created_by)
            VALUES (%s,2,2,%s,'重复指令历史',%s) RETURNING id""",
            (bot["id"], Jsonb(historical), db.OWNER),
        ).fetchone()
        key = "historical-profile-receipt"
        route = f"profile_publish/{bot['id']}"
        body = {"expected_revision": 4, "change_reason": "重复指令历史"}
        signature = hashlib.sha256(
            json.dumps([route, body], ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
        response = {"id": str(version["id"]), "profile": historical}
        conn.execute(
            "INSERT INTO command_receipts(key,signature,response) VALUES (%s,%s,%s)",
            (key, signature, Jsonb(response)),
        )
        profile_cards.migrate(conn)
        instruction_migration.migrate(conn)
        pinned = conn.execute(
            "SELECT archived_instructions FROM effective_profile_versions WHERE id=%s",
            (version["id"],),
        ).fetchone()
        assert pinned["archived_instructions"].count(marker) == 3

    from apps.api.main import initialize

    initialize()
    with db.transaction() as conn:

        def unexpected_dispatch():
            pytest.fail("不能重放已提交命令")

        replay = db.once(conn, key, route, body, unexpected_dispatch)
        assert replay["id"] == response["id"]
        assert replay["profile"]["organization_context"]["context_sections"] == []
        assert (
            conn.execute(
                "SELECT original FROM configuration_migration_archive WHERE record_type='command_receipts' AND source_key=%s",
                (key,),
            ).fetchone()["original"]["response"]
            == response
        )
        retained = conn.execute(
            """SELECT original FROM configuration_migration_archive
               WHERE record_type='published_instruction_bytes' AND source_key=%s""",
            (str(version["id"]),),
        ).fetchone()["original"]
        assert retained["markdown"] == pinned["archived_instructions"]
        assert (
            retained["sha256"]
            == hashlib.sha256(retained["markdown"].encode()).hexdigest()
        )
        profile = BotProfile.model_validate(replay["profile"])
        assert chat_prompt.agents_markdown(profile).count(marker) == 1
        assert chat_prompt.system_message(profile)["content"].count(marker) == 1
        for rendered in (
            chat_prompt.agents_markdown(profile),
            chat_prompt.system_message(profile)["content"],
        ):
            assert rendered.count(shared) == 1
            assert "#### 工作约定" in rendered
            assert rendered.index("## 行为规范") < rendered.index(
                "### 共同要求\n" + shared
            )
        assert marker not in str(chat_prompt.native_session_prompt(profile, "消息"))
