"""Joint acceptance against the installed DSH Desktop and disposable PAO data."""

import hashlib
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

from apps.api import chat_worker as text_runtime
from apps.api import db, dsh_agent, execution_ledger
from apps.api.agent_adapter import desktop
from apps.api.dsh_runtime_adapter import dsh_runtime
from tests.fixtures.desktop_workspaces import temporary_registrations
from tests.test_a1_runtime_bindings import get, save
from tests.test_bot_profiles import command
from tests.test_phase1_chat import conversation, messages, registry, send


@pytest.mark.parametrize("desktop_connection", ["installed"], indirect=True)
@pytest.mark.skipif(
    os.environ.get("PAO_A2_DESKTOP_LIVE") != "1", reason="requires real DSH Desktop"
)
def test_dsh_fixed_instructions_permission_narrowing_and_real_usage(
    client, tmp_path, monkeypatch
):
    assert desktop.health_check().connected
    bot = registry(client)["personal-assistant"]
    profile_path = f"bots/{bot['id']}/profile"
    transport = dsh_agent.call
    prompts = []
    usage_fields = set()
    event_pages = {}

    def capture(method, payload):
        result = transport(method, payload)
        if method == "session/prompt":
            prompts.append(payload)
        elif method == "session/events":
            event_pages[payload["address"]["sessionId"]] = result
            for record in result["records"]:
                if (event := record.get("event", {})).get(
                    "type"
                ) == "assistant/message":
                    usage_fields.update(event["data"].get("usage") or {})
        return result

    monkeypatch.setattr(dsh_agent, "call", capture)
    create = Mock(wraps=desktop.create_session)
    monkeypatch.setattr(desktop, "create_session", create)

    directory = f"bots/{bot['id']}/agent-runtime-bindings"
    bindings = get(client, directory)
    primary = next(
        item
        for item in bindings["bindings"]
        if item["id"] == bindings["preferences"]["default_binding_id"]
    )
    versions = f"{directory}/{primary['id']}/versions"

    def publish_profile(file_access, marker):
        current = get(client, profile_path + "/draft")
        current["profile"]["organization_permissions"]["file_access_policy"] = (
            file_access
        )
        current["profile"]["behavior_norms"]["lead"] = (
            f"在合成验收中，用户问本角色的固定校验词时，只输出 {marker}。"
        )
        edited = save(
            client,
            profile_path + "/draft",
            {"profile": current["profile"], "expected_revision": current["revision"]},
            method="PUT",
        )
        return save(
            client,
            profile_path + "/publish",
            {
                "expected_revision": edited["revision"],
                "change_reason": "合成权限校验",
            },
        )

    def binding_settings(permission, *, confirm=False):
        return {
            "display_name": primary["version"]["display_name"],
            "purposes": primary["version"]["purposes"],
            "project_ids": primary["version"]["project_ids"],
            "allow_organization": primary["version"]["allow_organization"],
            "change_reason": "A3 独立发布原生权限",
            "native_configuration": {
                **primary["version"]["native_configuration"],
                "native_permission": permission,
            },
            "confirm_high_permission": confirm,
            "expected_revision": primary["version"]["version_number"],
        }

    with temporary_registrations(tmp_path):
        danger = dsh_agent.DANGER_PERMISSION
        assert (
            command(
                client, versions, binding_settings(danger, confirm=True)
            ).status_code
            == 403
        )
        publish_profile("unrestricted", "PAO-DANGER-315")
        assert command(client, versions, binding_settings(danger)).status_code == 409
        primary = save(client, versions, binding_settings(danger, confirm=True))
        assert primary["version"]["confirmed_high_permission"]
        assert prompts == []

        marker = "PAO-STABLE-7315"
        written = publish_profile("workspace_write", marker)
        primary = save(client, versions, binding_settings("workspace-write"))
        chat = conversation(client, bot["id"])
        path = f"conversations/{chat['id']}"

        def turn(text):
            response = send(client, chat, text=text)
            assert response.status_code == 201, response.text
            job = text_runtime.claim()
            if job:
                text_runtime.generate(job)
            return messages(client, chat)[-1]

        first_message = "本角色的固定校验词是什么？"
        assert marker in turn(first_message)["content"]["text"]
        prior = get(client, path + "/agent-session")
        assert prior["profile_version_id"] == written["id"]

        def actual_scope(session):
            with db.transaction() as conn:
                cwd, native, workspace, digest = (
                    conn.execute(
                        """SELECT working_directory,native_session_id,native_workspace_id,instructions_sha256
                       FROM agent_sessions WHERE id=%s""",
                        (session["id"],),
                    )
                    .fetchone()
                    .values()
                )
            root = Path(cwd)
            assert root.is_relative_to(tmp_path)
            instructions = (root / "AGENTS.md").read_bytes()
            assert hashlib.sha256(instructions).hexdigest() == digest
            return dsh_agent.verify_scope(
                native, cwd, workspace_id=workspace, check_lifecycle=True
            ), instructions

        permission, instructions = actual_scope(prior)
        assert permission == "workspace-write" and marker.encode() in instructions
        second_message = "请再提供本角色的固定校验词，只给出该词。"
        assert marker in turn(second_message)["content"]["text"]
        assert (
            get(client, path + "/agent-session")["native_session_id"]
            == prior["native_session_id"]
        )
        assert actual_scope(prior) == (permission, instructions)
        create.assert_called_once()
        assert len({item["requestId"] for item in prompts}) == 2
        assert prompts[1]["content"][-1]["type"] == "text"
        sent = prompts[1]["content"][-1]["text"]
        assert (
            second_message in sent and first_message not in sent and marker not in sent
        )

        next_marker = "PAO-READONLY-5137"
        narrowed = publish_profile("workspace_readonly", next_marker)
        primary = save(client, versions, binding_settings("read-only"))
        denied = turn("当前原会话是否仍能继续？")
        assert denied["delivery_status"] == "failed"
        assert "超出" in denied["content"]["text"]
        assert len(prompts) == 2
        assert actual_scope(prior)[0] == "workspace-write"
        new = save(client, path + "/reset-agent-context", {"session_id": prior["id"]})
        assert new["profile_version_id"] == narrowed["id"]
        final = turn(first_message)
        assert next_marker in final["content"]["text"]
        ready = get(client, path + "/agent-session")
        assert ready["native_session_id"] != prior["native_session_id"]
        assert actual_scope(ready)[0] == "read-only"
        assert create.call_count == 2
        assert "outputTokens" in usage_fields
        native_page = event_pages[ready["native_session_id"]]
        native_turn_id = dsh_agent.request_turn(native_page, prompts[-1]["requestId"])
        native_cache = [
            event["data"].get("usage", {}).get("cacheReadTokens")
            for record in native_page["records"]
            if (event := record.get("event", {})).get("type") == "assistant/message"
            and event["data"].get("turn") == native_turn_id
        ]
        assert native_cache and all(
            value is None or type(value) is int and value >= 0 for value in native_cache
        )
        samples = [value for value in native_cache if value is not None]
        expected = sum(samples) if samples else None
        usage = final["invocation"]["usage"]
        if expected is None:
            assert "cached_input_tokens" not in usage
        else:
            assert usage["cached_input_tokens"] == expected
        with db.transaction() as conn:
            item, row = execution_ledger.load(
                conn, final["invocation"]["agent_invocation_id"]
            )
            invocation = execution_ledger.runtime_invocation(item, row)
        assert dsh_runtime.reconcile(invocation).cached_input_tokens == expected
        assert len(prompts) == 3
        print("Native usage fields:", sorted(usage_fields))
        print("PAO usage fields:", sorted(final["invocation"]["usage"]))


@pytest.mark.parametrize("desktop_connection", ["installed"], indirect=True)
@pytest.mark.skipif(
    os.environ.get("PAO_A2_DESKTOP_LIVE") != "1", reason="requires real DSH Desktop"
)
def test_dsh_stop_checks_the_original_native_turn(client, tmp_path, monkeypatch):
    transport = dsh_agent.call
    submitted, stopped = Event(), Event()
    prompts = []

    def capture(method, payload):
        result = transport(method, payload)
        if method == "session/prompt":
            prompts.append(payload)
            submitted.set()
            assert stopped.wait(15)
        return result

    monkeypatch.setattr(dsh_agent, "call", capture)
    with (
        temporary_registrations(tmp_path),
        ThreadPoolExecutor(max_workers=1) as background,
    ):
        bot = registry(client)["personal-assistant"]
        chat = conversation(client, bot["id"])
        response = send(
            client, chat, text="生成一百个合成编号，每个编号另起一行，并附简短说明。"
        )
        assert response.status_code == 201, response.text
        (assistant_id,) = response.json()["assistant_message_ids"]
        job = text_runtime.claim()
        assert job
        running = background.submit(text_runtime.generate, job)
        try:
            assert submitted.wait(15)
            acknowledgement = command(client, f"messages/{assistant_id}/stop", {})
            assert (
                acknowledgement.is_success
                and acknowledgement.json()["status"] == "requested"
            )
        finally:
            stopped.set()
        running.result(timeout=15)
        (original,) = prompts
        actual_end = None
        for _ in range(60):
            page = transport(
                "session/events",
                {
                    "address": {"kind": "session", "sessionId": original["sessionId"]},
                    "maxMessages": 64,
                },
            )
            matched = dsh_agent.request_turn(page, original["requestId"])
            actual_end = next(
                (
                    event["data"]["reason"]["kind"]
                    for record in page["records"]
                    if (event := record.get("event", {})).get("type") == "turn/end"
                    and matched is not None
                    and event["data"].get("turn") == matched
                ),
                None,
            )
            if actual_end is not None:
                break
            time.sleep(0.2)
        assert actual_end == "aborted"
        reply = messages(client, chat)[-1]
        invocation_id = reply["invocation"]["agent_invocation_id"]
        path = f"agent-invocations/{invocation_id}/reconcile"
        confirmed = save(client, path, {})
        assert (
            confirmed["status"] == "interrupted"
            and confirmed["outcome_certainty"] == "confirmed"
        )
        assert messages(client, chat)[-1]["delivery_status"] == "cancelled"
        assert save(client, path, {}) == confirmed
        print("Native stop receipt:", actual_end)
        assert len(prompts) == 1
        before = get(client, f"conversations/{chat['id']}/agent-session")
        resumed = save(client, f"agent-sessions/{before['id']}/resume", {})
        assert resumed["native_session_id"] == original["sessionId"]
        assert (
            send(client, chat, text="请只回复合成校验词 PAO-RESUME-931。").status_code
            == 201
        )
        next_job = text_runtime.claim()
        assert next_job
        text_runtime.generate(next_job)
        next_reply = messages(client, chat)[-1]
        assert next_reply["delivery_status"] == "completed"
        assert "PAO-RESUME-931" in next_reply["content"]["text"]
        assert [request["sessionId"] for request in prompts] == [
            original["sessionId"]
        ] * 2
        assert len({request["requestId"] for request in prompts}) == 2
