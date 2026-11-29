"""Fault-injected regressions for the stability review at 12b7cd2."""

from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from apps.api import agent_sessions, db, dsh_agent
from apps.api.agent_adapter import desktop
from apps.extensions import sandbox, text_runtime
from scripts.model_service import collect_finished, dispatch, recover_failed
from tests.test_bot_profiles import command
from tests.test_bwc7_files import ready
from tests.test_bwc8_recovery import conversation, post


@pytest.mark.parametrize("result_available", [True, False])
def test_failed_future_recovers_only_original_attempt_despite_database_outage(
    client, desktop_dsh, monkeypatch, result_available
):
    chat_a, path_a = conversation(client)
    _, path_b = conversation(client)
    first = post(client, path_a + "/messages", {"text": "A1"})
    post(client, path_a + "/messages", {"text": "A2"})
    post(client, path_b + "/messages", {"text": "B1"})
    original_checkpoint = text_runtime.checkpoint
    invoked, reads = [], []

    def invoke(config, request_id, _prompt, active):
        assert active()
        config["observe"]("dispatching")
        invoked.append(request_id)
        return (
            "A saved late"
            if request_id.startswith(first["invocation_ids"][0])
            else "B done"
        ), 2

    def checkpoint(message_id, state, text, *args, **kwargs):
        if text == "A saved late":
            raise RuntimeError("injected result persistence failure")
        return original_checkpoint(message_id, state, text, *args, **kwargs)

    monkeypatch.setattr(desktop, "invoke", invoke)
    monkeypatch.setattr(text_runtime, "checkpoint", checkpoint)
    pending, recovering = {}, []
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert dispatch(pool, False, pending)[0]
        assert dispatch(pool, False, pending)[0]
        done, unfinished = wait(pending, timeout=10)
        assert len(done) == 2 and not unfinished
        collect_finished(pending, recovering)
    assert not pending and len(recovering) == 1
    identity = recovering[0].copy()
    assert str(identity["message_id"]) == first["assistant_message_ids"][0]
    assert identity["attempt"] == 1

    def result(_config, request_id):
        reads.append(request_id)
        assert request_id == first["invocation_ids"][0] + ":1"
        return ("A recovered", 2) if result_available else None

    monkeypatch.setattr(desktop, "result", result)
    original_recover = text_runtime.recover_execution
    monkeypatch.setattr(
        text_runtime,
        "recover_execution",
        lambda _: (_ for _ in ()).throw(psycopg.OperationalError("injected outage")),
    )
    recover_failed(recovering)
    assert recovering == [identity]
    monkeypatch.setattr(text_runtime, "recover_execution", original_recover)
    recover_failed(recovering)
    with db.transaction() as conn:
        job = conn.execute(
            text_runtime.JOB_SELECT + " WHERE j.message_id=%s",
            (identity["message_id"],),
        ).fetchone()
        item = agent_sessions.invocation(conn, identity["agent_invocation_id"])
        session = agent_sessions.current(conn, chat_a["id"], chat_a["bot_id"])
        assert job["status"] in ("completed", "failed")
        assert not session["lease_id"]
        assert item["status"] == (
            "completed" if result_available else "unknown_outcome"
        )
        other = conn.execute(
            "SELECT status FROM text_jobs WHERE message_id<>%s AND status<>'queued'",
            (identity["message_id"],),
        ).fetchone()
        assert other["status"] == "completed"
    if not result_available:
        assert recovering == [identity]
        assert text_runtime.recover_native_jobs() == [identity]
        result_available = True
        recover_failed(recovering)
    assert not recovering
    assert invoked == list(dict.fromkeys(invoked)) and len(invoked) == 2
    assert all(key == first["invocation_ids"][0] + ":1" for key in reads)
    next_job = text_runtime.claim(compatible=True)
    assert next_job and "A2" in str(next_job[1])
    assert original_checkpoint(next_job[0], "completed", "A2", 1)
    # The stale recovery identity cannot act on a later execution in this Session.
    assert original_recover(identity)


def test_future_failure_before_dispatch_is_confirmed_failed(
    client, desktop_dsh, monkeypatch
):
    _, path = conversation(client)
    post(client, path + "/messages", {"text": "not dispatched"})
    monkeypatch.setattr(
        desktop,
        "invoke",
        lambda *_: (_ for _ in ()).throw(RuntimeError("before dispatch")),
    )
    monkeypatch.setattr(
        desktop,
        "result",
        lambda *_: pytest.fail("undispatched request must not be queried"),
    )
    pending, recovering = {}, []
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert dispatch(pool, False, pending)[0]
        wait(pending, timeout=10)
        collect_finished(pending, recovering)
    recover_failed(recovering)
    assert not recovering
    with db.transaction() as conn:
        assert (
            conn.execute("SELECT status FROM agent_invocations").fetchone()["status"]
            == "failed"
        )
        assert not conn.execute(
            "SELECT 1 FROM agent_sessions WHERE lease_id IS NOT NULL"
        ).fetchone()


def test_old_future_cannot_generate_or_recover_a_new_attempt(
    client, desktop_dsh, monkeypatch
):
    _, path = conversation(client)
    sent = post(client, path + "/messages", {"text": "original attempt"})
    identity = {}
    claimed = text_runtime.claim(compatible=True, identity=identity)
    assert text_runtime.recover_execution(identity)
    post(client, path + f"/invocations/{sent['invocation_ids'][0]}/retry")
    current_identity = {}
    current = text_runtime.claim(compatible=True, identity=current_identity)
    assert current_identity["attempt"] == identity["attempt"] + 1
    monkeypatch.setattr(
        desktop,
        "invoke",
        lambda *_: pytest.fail("stale Future must not dispatch a new attempt"),
    )
    monkeypatch.setattr(
        desktop,
        "result",
        lambda *_: pytest.fail("stale recovery must not query a new request"),
    )
    text_runtime.generate(None, claimed, identity=identity)
    assert text_runtime.recover_execution(identity)
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT status FROM text_jobs WHERE message_id=%s", (current[0],)
            ).fetchone()["status"]
            == "generating"
        )
    assert text_runtime.checkpoint(
        current[0],
        "completed",
        "current attempt",
        1,
        attempt=current_identity["attempt"],
    )


@pytest.mark.parametrize("native_timeout", [False, True])
def test_abandoned_sandbox_releases_quota_but_retains_original_request(
    client, desktop_dsh, monkeypatch, native_timeout
):
    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )
    draft = client.get(f"/api/v1/bots/{bot['id']}/profile/draft").json()
    trial = post(
        client,
        f"bots/{bot['id']}/profile/test",
        {"expected_revision": draft["revision"], "text": "sandbox recovery"},
    )

    def crash(config, _request_id, _messages, active):
        assert active()
        config["observe"]("dispatching")
        if native_timeout:
            raise dsh_agent.DSHErr("injected timeout", code="timeout")
        raise RuntimeError("injected sandbox save failure")

    monkeypatch.setattr(dsh_agent, "native_turn", crash)
    reads = []
    final = None

    def result(config, request_id):
        reads.append((config["session_id"], request_id))
        return final

    monkeypatch.setattr(desktop, "result", result)
    pending, recovering = {}, []
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert dispatch(pool, True, pending)[0]
        wait(pending, timeout=10)
        collect_finished(pending, recovering)
    recover_failed(recovering)
    assert len(recovering) == 1
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM profile_sandbox_tests WHERE id=%s", (trial["id"],)
        ).fetchone()
        assert (
            row["status"] == "failed" and row["runtime_snapshot"]["outcome_uncertain"]
        )
        assert not conn.execute(
            "SELECT 1 FROM profile_sandbox_tests WHERE status='running'"
        ).fetchone()
    assert sandbox.recover_native_jobs() == recovering
    final = ("sandbox recovered", 1)
    recover_failed(recovering)
    assert not recovering
    assert set(reads) == {
        (f"session-pao-preview-{trial['id']}", f"preview-{trial['id']}")
    }
    with db.transaction() as conn:
        assert conn.execute(
            "SELECT status,result FROM profile_sandbox_tests WHERE id=%s",
            (trial["id"],),
        ).fetchone() == {"status": "completed", "result": "sandbox recovered"}


def test_original_file_receipt_is_readable_after_migration_without_replay(
    client, tmp_path
):
    base, scope, _ = ready(client)
    key = uuid4().hex
    stage = command(
        client,
        base + "/files",
        {**scope, "path": "shared/inbox/old.txt", "text": "old generation"},
        key,
    ).json()
    committed = command(
        client, base + "/files/" + stage["id"] + "/commit", scope
    ).json()
    target = tmp_path / "next-root"
    target.mkdir(mode=0o700)
    plan = command(client, base + "/migrations/plan", {"directory": str(target)}).json()
    assert command(client, base + "/migrations/" + plan["id"] + "/apply", {}).is_success
    lookup = "/api/v1/" + base + "/file-operations/" + key
    for _ in range(2):
        result = client.get(lookup, params=scope)
        assert result.is_success, result.text
        assert (
            result.json()["id"] == stage["id"]
            and result.json()["version"] == committed["version"] == 1
        )
        assert result.json()["state"] == "committed"
    assert (
        client.get(
            lookup, params={**scope, "generation": scope["generation"] + 1}
        ).status_code
        == 403
    )
    assert (
        client.get(lookup, params={**scope, "project_id": "sdk-sandbox"}).status_code
        == 403
    )
    assert (
        client.get(lookup, params={**scope, "project_id": "unassigned"}).status_code
        == 403
    )
    assert client.get(
        lookup, params={**scope, "session_id": str(uuid4())}
    ).status_code in (403, 404)
    assert (
        client.get(
            "/api/v1/" + base + "/file-operations/" + uuid4().hex, params=scope
        ).json()
        is None
    )
    binding = client.get("/api/v1/" + base).json()["binding"]
    new_scope = {**scope, "generation": binding["generation"]}
    new_stage = command(
        client,
        base + "/files",
        {**new_scope, "path": "shared/inbox/next.txt", "text": "new generation"},
    ).json()
    assert command(
        client, base + "/files/" + new_stage["id"] + "/commit", new_scope
    ).is_success
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT count(*) n FROM workspace_file_stages WHERE id=%s AND state='committed'",
                (stage["id"],),
            ).fetchone()["n"]
            == 1
        )
        assert (
            conn.execute(
                "SELECT count(*) n FROM workspace_file_operations WHERE id=%s",
                (committed["receipt_id"],),
            ).fetchone()["n"]
            == 1
        )


@pytest.mark.parametrize("tamper", ["descendant", "ancestor_copy"])
def test_rollback_verifies_versions_in_original_and_copied_roots(
    client, tmp_path, tamper
):
    base, scope, root_a = ready(client)
    ancestor = command(
        client, base + "/files", {**scope, "path": "shared/inbox/a.txt", "text": "A"}
    ).json()
    assert command(
        client, base + "/files/" + ancestor["id"] + "/commit", scope
    ).is_success
    target = tmp_path / "B"
    target.mkdir(mode=0o700)
    plan = command(client, base + "/migrations/plan", {"directory": str(target)}).json()
    ref = base + "/migrations/" + plan["id"]
    assert command(client, ref + "/apply", {}).is_success
    binding = client.get("/api/v1/" + base).json()["binding"]
    root_b = Path(binding["absolute_path"])
    stage = command(
        client,
        base + "/files",
        {
            **scope,
            "generation": binding["generation"],
            "path": "shared/inbox/b.txt",
            "text": "B",
        },
    ).json()
    assert command(
        client,
        base + "/files/" + stage["id"] + "/commit",
        {**scope, "generation": binding["generation"]},
    ).is_success
    assert command(client, ref + "/rollback", {}).is_success
    assert not (root_a / ".pao/versions" / stage["id"]).exists()
    verified = command(client, base + "/verify", {})
    assert verified.is_success, verified.text
    ident = stage["id"] if tamper == "descendant" else ancestor["id"]
    history = root_b / ".pao/versions" / ident / "intent"
    history.chmod(0o600)
    history.write_text("tampered")
    assert command(client, base + "/verify", {}).status_code == 409


def test_permission_wait_skips_session_and_sync_prioritizes_queued_work(
    client, desktop_dsh, monkeypatch
):
    idle, _ = conversation(client)
    chat_a, path_a = conversation(client)
    _, path_b = conversation(client)
    first = post(client, path_a + "/messages", {"text": "A1 permission wait"})
    post(client, path_a + "/messages", {"text": "A2 same Session"})
    post(client, path_b + "/messages", {"text": "B ready"})
    with db.command() as conn:
        session_a = agent_sessions.current(conn, chat_a["id"], chat_a["bot_id"])
        session_idle = agent_sessions.current(conn, idle["id"], idle["bot_id"])
        for session in (session_a, session_idle):
            conn.execute(
                "UPDATE agent_sessions SET runtime_config=runtime_config || %s WHERE id=%s",
                (
                    Jsonb(
                        {
                            "permission_target": "read-only",
                            "permission_sync_error": "transient sync failure",
                        }
                    ),
                    session["id"],
                ),
            )
    selected = text_runtime.claim(compatible=True)
    assert selected and "B ready" in str(selected[1])
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT status FROM text_jobs WHERE message_id=%s",
                (first["assistant_message_ids"][0],),
            ).fetchone()["status"]
            == "queued"
        )
    assert text_runtime.checkpoint(selected[0], "completed", "B completed first", 1)
    assert text_runtime.claim(compatible=True) is None
    synchronized = []
    monkeypatch.setattr(
        desktop,
        "set_permission",
        lambda config, permission: (
            synchronized.append(config["session_id"]) or permission
        ),
    )
    with db.command() as conn:
        assert agent_sessions.sync_chat_permission(conn)
    assert synchronized == [session_a["runtime_session_ref"]]
    first_a = text_runtime.claim(compatible=True)
    assert first_a and "A1 permission wait" in str(first_a[1])
    assert text_runtime.claim(compatible=True) is None
    assert text_runtime.checkpoint(first_a[0], "completed", "A1", 1)
    second_a = text_runtime.claim(compatible=True)
    assert second_a and "A2 same Session" in str(second_a[1])
    assert text_runtime.checkpoint(second_a[0], "completed", "A2", 1)
