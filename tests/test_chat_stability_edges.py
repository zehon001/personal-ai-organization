"""Fault-injected regressions for the stability review at 12b7cd2."""

from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from apps.api import chat_worker, db, dsh_agent
from apps.api import execution_ledger as ledger
from apps.api.agent_adapter import desktop
from apps.extensions import sandbox
from scripts.model_service import collect_finished, dispatch, recover_failed
from tests.test_a2_agent_execution import expire_claim, invocation_row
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
    original_finish = ledger.finish
    invoked, reads = [], []
    expected = first["invocation_ids"][0] + ":1"

    def invoke(config, request_id, _prompt, active):
        assert active()
        config["observe"]("dispatching")
        config["observe"]("accepted")
        invoked.append(request_id)
        return ("A saved late" if request_id == expected else "B done"), 2

    def finish(conn, item, row, status, **kwargs):
        result = kwargs.get("result")
        if result and result.text == "A saved late":
            raise psycopg.OperationalError("injected result persistence failure")
        return original_finish(conn, item, row, status, **kwargs)

    monkeypatch.setattr(desktop, "invoke", invoke)
    monkeypatch.setattr(ledger, "finish", finish)
    pending, recovering = {}, []
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert dispatch(pool, False, pending)[0]
        assert dispatch(pool, False, pending)[0]
        done, unfinished = wait(pending, timeout=10)
        assert len(done) == 2 and not unfinished
        collect_finished(pending, recovering)
    assert not pending and len(recovering) == 1
    identity = recovering[0].copy()
    invocation_id = identity["agent_invocation_id"]
    assert str(identity["message_id"]) == first["assistant_message_ids"][0]
    assert identity["attempt"] == 1
    item = invocation_row(invocation_id)
    assert item["status"] == "running" and item["dispatched_at"]
    expire_claim(item["agent_session_id"])

    def result(_config, request_id):
        reads.append(request_id)
        assert request_id == expected
        return ("A recovered", 2) if result_available else None

    monkeypatch.setattr(desktop, "result", result)
    original_recover = chat_worker.recover_execution
    with monkeypatch.context() as patch:

        def database_unavailable(_identity):
            raise psycopg.OperationalError("injected recovery outage")

        patch.setattr(chat_worker, "recover_execution", database_unavailable)
        recover_failed(recovering)
        assert recovering == [identity]
    recover_failed(recovering)
    assert not recovering
    with db.transaction() as conn:
        job = chat_worker.job_for_invocation(conn, invocation_id)
        item, session = ledger.load(conn, invocation_id)
        assert job["status"] == ("completed" if result_available else "failed")
        assert str(session["conversation_id"]) == chat_a["id"]
        assert session["lease_id"] is None
        assert item["status"] == (
            "completed" if result_available else "unknown_outcome"
        )
        other = conn.execute(
            "SELECT status FROM chat_deliveries WHERE message_id<>%s AND status<>'queued'",
            (identity["message_id"],),
        ).fetchone()
        assert other["status"] == "completed"
    if not result_available:
        assert chat_worker.claim() is None
        result_available = True
        reconciled = post(client, f"agent-invocations/{invocation_id}/reconcile")
        assert reconciled["status"] == "completed"
    assert reads and set(reads) == {expected}
    assert invoked.count(expected) == 1 and len(invoked) == len(set(invoked)) == 2

    next_job = chat_worker.claim()
    assert next_job is not None
    assert original_recover(identity)
    current = invocation_row(next_job[1].invocation_id)
    assert current["status"] == "running" and current["dispatched_at"] is None
    chat_worker.generate(next_job)
    saved = invocation_row(current["id"])
    assert saved["status"] == "completed" and "A2" in saved["runtime_input"]["text"]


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
    claimed = chat_worker.claim(identity=identity)
    assert claimed
    expire_claim(invocation_row(claimed[1].invocation_id)["agent_session_id"])
    assert chat_worker.recover_execution(identity)
    post(client, path + f"/invocations/{sent['invocation_ids'][0]}/retry")
    current_identity = {}
    current = chat_worker.claim(identity=current_identity)
    assert current and current_identity["attempt"] == identity["attempt"] + 1
    with monkeypatch.context() as patch:
        patch.setattr(
            desktop,
            "invoke",
            lambda *_: pytest.fail("stale Future must not dispatch a new attempt"),
        )
        patch.setattr(
            desktop,
            "result",
            lambda *_: pytest.fail("stale recovery must not query a new request"),
        )
        chat_worker.generate(claimed)
        assert chat_worker.recover_execution(identity)
    with db.transaction() as conn:
        job = chat_worker.job_for_invocation(conn, current[1].invocation_id)
        assert (
            job["status"] == "generating"
            and job["attempt"] == current_identity["attempt"]
        )

    def invoke(config, key, _prompt, active):
        assert active() and key == sent["invocation_ids"][0] + ":2"
        config["observe"]("dispatching")
        return "current attempt", 1

    monkeypatch.setattr(desktop, "invoke", invoke)
    chat_worker.generate(current)
    state = invocation_row(current[1].invocation_id)
    assert (
        state["status"] == "completed" and state["result"]["text"] == "current attempt"
    )


@pytest.mark.parametrize("native_timeout", [False, True])
def test_abandoned_sandbox_releases_quota_but_retains_original_request(
    client, desktop_dsh, monkeypatch, native_timeout
):
    from tests.test_a1_runtime_bindings import base, get

    bot = next(b for b in get(client, "bots") if b["slug"] == "personal-assistant")
    directory = get(client, base(bot))
    binding = next(
        row
        for row in directory["bindings"]
        if row["id"] == directory["preferences"]["chat"]["default_binding_id"]
    )
    draft = get(client, f"bots/{bot['id']}/profile/draft")
    trial = post(
        client,
        f"bots/{bot['id']}/profile/test",
        {
            "expected_revision": draft["revision"],
            "text": "sandbox recovery",
            "binding_id": binding["id"],
            "binding_version_id": binding["version"]["id"],
        },
    )
    item = invocation_row(trial["invocation_id"])
    dispatched, reads = [], []
    final = None

    def invoke(config, request_id, _messages, active):
        assert active()
        config["observe"]("dispatching")
        config["observe"]("accepted")
        dispatched.append(request_id)
        if native_timeout:
            raise dsh_agent.DSHErr("injected timeout", code="timeout")
        return "remote sandbox result", 1

    def receipt(config, request_id):
        reads.append((config["session_id"], request_id))
        return final

    monkeypatch.setattr(desktop, "invoke", invoke)
    monkeypatch.setattr(desktop, "result", receipt)
    original_finish = ledger.finish
    pending, recovering = {}, []
    with monkeypatch.context() as patch:
        if not native_timeout:

            def lose_saved_receipt(conn, row, session, status, **kwargs):
                if status == "completed":
                    raise psycopg.OperationalError(
                        "injected sandbox result save failure"
                    )
                return original_finish(conn, row, session, status, **kwargs)

            patch.setattr(ledger, "finish", lose_saved_receipt)
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert dispatch(pool, True, pending)[0]
            done, unfinished = wait(pending, timeout=10)
            assert len(done) == 1 and not unfinished
            collect_finished(pending, recovering)
    if native_timeout:
        assert not recovering
    else:
        assert len(recovering) == 1
        assert str(recovering[0]["agent_invocation_id"]) == trial["invocation_id"]
        expire_claim(item["agent_session_id"])
        recover_failed(recovering)
        assert not recovering
    assert sandbox.recover_jobs() == []
    assert invocation_row(item["id"])["status"] == "unknown_outcome"
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT status FROM profile_sandbox_tests WHERE id=%s", (trial["id"],)
            ).fetchone()["status"]
            == "unknown_outcome"
        )
        assert (
            conn.execute(
                "SELECT lease_id FROM agent_sessions WHERE id=%s",
                (item["agent_session_id"],),
            ).fetchone()["lease_id"]
            is None
        )
    final = ("sandbox recovered", 1)
    reconciled = post(client, f"agent-invocations/{item['id']}/reconcile")
    assert reconciled["status"] == "completed"
    assert dispatched == [item["idempotency_key"]]
    assert set(reads) == {
        (f"session-pao-{item['agent_session_id']}", item["idempotency_key"])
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
        client.get(lookup, params={**scope, "project_id": "field-notes"}).status_code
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


def test_dsh_permission_drift_prevents_dispatch_and_preserves_other_work(
    client, desktop_dsh, monkeypatch
):
    _, idle_path = conversation(client)
    _, path_a = conversation(client)
    _, path_b = conversation(client)
    invoked = []

    def invoke(config, request_id, prompt, active):
        assert active()
        invoked.append((request_id, config["session_id"]))
        config["observe"]("dispatching")
        return prompt[-1]["content"], 1

    monkeypatch.setattr(desktop, "invoke", invoke)
    post(client, path_a + "/messages", {"text": "A seed"})
    chat_worker.generate(chat_worker.claim())
    session = client.get(f"/api/v1/{path_a}/agent-session").json()
    checked = []

    def resume(config):
        checked.append(config["session_id"])
        if config["session_id"] == session["native_session_id"]:
            raise dsh_agent.DSHErr(
                "transient permission drift", code="scope-changed", status=403
            )
        return "ready"

    monkeypatch.setattr(desktop, "resume", resume)
    monkeypatch.setattr(
        desktop,
        "set_permission",
        lambda *_: pytest.fail(
            "A fixed native permission cannot be rewritten automatically"
        ),
    )
    a1 = post(client, path_a + "/messages", {"text": "A1 permission drift"})
    b = post(client, path_b + "/messages", {"text": "B ready"})
    a2 = post(client, path_a + "/messages", {"text": "A2 same Session"})
    chat_worker.generate(chat_worker.claim())
    failed = client.get(
        f"/api/v1/{path_a}/messages/{a1['assistant_message_ids'][0]}"
    ).json()
    assert failed["delivery_status"] == "failed"
    assert checked == [session["native_session_id"]]
    assert all(key != a1["invocation_ids"][0] + ":1" for key, _ in invoked)
    assert len(invoked) == 1

    chat_worker.generate(chat_worker.claim())
    assert invoked[-1][0] == b["invocation_ids"][0] + ":1"
    monkeypatch.setattr(desktop, "resume", lambda _config: "ready")
    chat_worker.generate(chat_worker.claim())
    assert invoked[-1] == (a2["invocation_ids"][0] + ":1", session["native_session_id"])
    assert client.get(f"/api/v1/{idle_path}/agent-session").json() is None
    assert chat_worker.claim() is None
