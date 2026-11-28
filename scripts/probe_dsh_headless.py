"""BWC-0 on macOS. Exercise the installed CLI with synthetic text and private state."""

import argparse
import json
import os
import queue
import secrets
import shutil
import signal
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

# Only these shipped rc.5 rows may mount. The native executor has an empty registry.
ROWS = {
    "timer",
    "llm",
    "deepseek-llm-api-extensions",
    "session",
    "agent",
    "agent-default-model",
    "llm-deepseek",
    "session-persistence-jsonl",
    "session-query-sqlite",
    "session-projection",
    "storage",
    "storage-json",
    "storage-domain",
    "working-directory",
    "fs-sandbox",
    "sandbox-policy",
    "sandbox",
    "subprocess",
    "bash-sandbox",
    "permission",
    "approval",
    "tools",
    "tool-executor-native",
    "system-prompt",
    "agent-loop",
    "headless-startup",
    "headless-runner",
}
POLICY = ["--permission-mode", "read-only", "--approval-policy", "never"]


def check(condition, description):
    if not condition:
        raise RuntimeError(description)


def no_tools_patch(binary, cwd, env, path):
    config = subprocess.check_output(
        [binary, "headless", "--dump-default-config"], cwd=cwd, env=env, timeout=10
    )
    entries = yaml.load(config, Loader=yaml.BaseLoader)  # !!js stays inert
    by_id = {row["id"]: row for row in entries}
    check(ROWS <= by_id.keys() and len(by_id) == len(entries), "unexpected profile")
    rows = [{"id": key, "disabled": True} for key in by_id if key not in ROWS]
    path.write_text(yaml.safe_dump(rows, sort_keys=False))


def start(command, cwd, env, task):
    proc = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        start_new_session=True,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    proc.stdin.write(task)
    proc.stdin.close()
    proc.stdin = None
    return proc


def stop(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass


def collect(proc, timeout=15):
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        stop(proc, signal.SIGKILL)
        proc.communicate()
        raise RuntimeError("DSH exceeded probe deadline") from None
    events = [json.loads(line) for line in stdout.splitlines()]
    return proc.returncode, events, stderr


def first(events, kind):
    return next(event for event in events if event["type"] == kind)


def safe_error(events):
    for event in events:
        reason = event.get("reason") or {}
        if reason.get("kind") == "error":
            code = reason["error"].get("code", "")
            if code in {
                "MISSING_CREDENTIAL",
                "INVALID_CREDENTIAL",
                "MODEL_UNSUPPORTED",
                "CLIENT_UPGRADE_REQUIRED",
            }:
                return code
            return "PROVIDER_ERROR"
    return "NO_CONFIRMED_FINAL"


def fixture(path, events):
    """Write allowlisted protocol fields. Strip stderr, reasoning, IDs and prompt data."""
    if path is None:
        return
    lines = []
    for event in events:
        item = {k: event[k] for k in ("type", "phase", "turn", "step") if k in event}
        for key, alias in [
            ("sessionId", "session-REDACTED"),
            ("cwd", "<session-cwd>"),
            ("text", "<redacted>"),
        ]:
            if key in event:
                item[key] = alias if event[key] else ""
        if event["type"] == "error":
            # These are CLI diagnostics. Retain only a fixed excerpt, never a path or ID.
            excerpts = (
                "is already owned by an active write handle",
                "flush on a closed handle",
                "was recorded in",
                "does not exist; omit --session-id to start a new Session",
                'permission: unknown preset "bwc-invalid"',
                "Allowed choices are ask, never.",
                "unknown option '--resume'",
            )
            item["message"] = next(
                (part for part in excerpts if part in event["message"]), "<diagnostic>"
            )
        if "reason" in event:
            reason = event["reason"]
            item["reason"] = None if reason is None else {"kind": reason["kind"]}
            if reason and "error" in reason:
                item["reason"]["error"] = {
                    "code": safe_error([event]),
                    "message": "<diagnostic>",
                }
        if "usage" in event:
            item["usage"] = {
                k: v for k, v in event["usage"].items() if isinstance(v, int)
            }
        lines.append(json.dumps(item, separators=(",", ":")))
    path.write_text("\n".join(lines) + "\n")


@contextmanager
def stalled_provider(forbidden, history_marker):
    """Inspect the inference request at loopback. Never emit a model response."""
    seen = queue.Queue()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            if length > 128 * 1024:
                self.send_error(413)
                return
            body = self.rfile.read(length)
            request = json.loads(body)
            seen.put(
                (
                    request["model"],
                    len(request.get("tools", [])),
                    any(marker.encode() in body for marker in forbidden),
                    history_marker.encode() in body,
                )
            )
            release.wait(30)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", seen
        finally:
            release.set()
            server.shutdown()
            thread.join()


def run(binary, root, fixtures):
    cwd, other, store = (root / name for name in ("a", "b", "dsh-home"))
    for directory in (cwd, other, store):
        directory.mkdir(mode=0o700)
    env = {
        "PATH": "/usr/bin:/bin",
        "LANG": "en_US.UTF-8",
        "DSH_HOME": str(store),
        "DSH_PERMISSION_MODE": "read-only",
    }
    launcher = [binary, "headless", "--patch", str(root / "policy.yml")]
    check(
        subprocess.check_output(
            [binary, "--version"], env=env, cwd=cwd, text=True, timeout=10
        ).strip()
        == "0.2.2-rc.5",
        "DSH version changed; review the profile before running",
    )
    no_tools_patch(binary, cwd, env, root / "policy.yml")

    def invoke(flags, task="Answer OK.", directory=cwd, environment=env, timeout=15):
        return collect(
            start([*launcher, "--json", *flags, "-"], directory, environment, task),
            timeout,
        )

    def save(name, events):
        fixture(fixtures / (name + ".ndjson") if fixtures else None, events)

    history_marker = "BWC-" + secrets.token_hex(8)
    rc, events, _ = invoke(POLICY, "Remember " + history_marker + " for the next turn.")
    session = first(events, "session")
    sid = session["sessionId"]
    check(
        session["cwd"] == str(cwd)
        and rc == 1
        and safe_error(events) == "MISSING_CREDENTIAL"
        and first(events, "final")["sessionId"] == sid,
        "unexpected keyless contract",
    )
    (log,) = [
        file
        for file in (store / "sessions").rglob("session.v4.jsonl.zstd")
        if file.parent.name == sid
    ]
    check(log.with_name("session.lock").exists(), "missing DSH lock file")
    # Only inspect the private, synthetic, keyless Session created above.
    records = [
        json.loads(line)
        for line in subprocess.check_output(
            ["zstd", "-qdc", str(log)], timeout=10
        ).splitlines()
    ]
    effective = {}
    for record in records:
        if record["type"] == "turn/start":
            break
        if record["type"] in ("permission/preset", "sandbox/mode", "approval/policy"):
            effective.update(record["data"])
    check(
        effective == {"preset": "read-only", "mode": "read-only", "policy": "never"},
        "incorrect effective permissions before the first turn",
    )
    save("missing-credential", events)
    turn = next(e["turn"] for e in events if e.get("phase") == "turn_start")
    adopt = [*POLICY, "--session-id", sid]
    rc, events, _ = invoke(adopt)
    check(
        rc == 1
        and first(events, "session")["sessionId"] == sid
        and next(e["turn"] for e in events if e.get("phase") == "turn_start") > turn,
        "relaunch did not adopt the durable session",
    )
    print("session store verified; same cwd/ID adopted by a new process")

    for label, directory, flags, diagnostic in (
        ("wrong-cwd", other, adopt, "recorded in"),
        (
            "unknown-id",
            cwd,
            [*POLICY, "--session-id", "session-bwc-missing"],
            "does not exist",
        ),
        (
            "invalid-permission",
            cwd,
            ["--permission-mode", "bwc-invalid"],
            "bwc-invalid",
        ),
        ("invalid-approval", cwd, ["--approval-policy", "bwc-invalid"], "bwc-invalid"),
        ("unsupported-resume", cwd, ["--resume", sid], "--resume"),
    ):
        rc, events, stderr = invoke(flags, directory=directory)
        messages = [e.get("message", "") for e in events if e["type"] == "error"]
        check(
            rc != 0
            and diagnostic in "\n".join([stderr, *messages])
            and not any(e["type"] == "session" for e in events),
            "expected startup rejection: " + label,
        )
        if events:
            save(label, events)
        print(f"{label}: exit={rc}, events={[e['type'] for e in events]}")
    # An absent session is rejected after preset resolution, before any model request.
    for mode in ("read-only", "workspace-write", "danger-full-access"):
        for approval in ("ask", "never"):
            rc, _, stderr = invoke(
                [
                    "--permission-mode",
                    mode,
                    "--approval-policy",
                    approval,
                    "--session-id",
                    "session-bwc-missing",
                ]
            )
            check(rc == 1 and "does not exist" in stderr, "unknown preset or approval")

    marker = secrets.token_hex(16)
    (root / "AGENTS.md").write_text(marker)
    (other / "outside.txt").write_text(marker)
    # Only this throwaway value can reach the transport probe. No launch credentials.
    probe_key = "pao-loopback-no-secret"
    forbidden = [
        marker,
        str(other),
        str(store),
        probe_key,
        str(Path.home()),
        str(Path.cwd()),
    ]
    with stalled_provider(forbidden, history_marker) as (url, seen):
        held_env = {**env, "DEEPSEEK_BASE_URL": url, "DEEPSEEK_API_KEY": probe_key}
        override = root / "model.yml"
        override.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "agent-default-model",
                        "config": {
                            "provider": "deepseek-official",
                            "model": "deepseek-v4-pro",
                        },
                    }
                ]
            )
        )
        for label, sig in (
            ("interrupt", signal.SIGINT),
            ("timeout", signal.SIGTERM),
            ("abnormal-exit", signal.SIGKILL),
        ):
            patches = ["--patch", str(override)] if label == "timeout" else []
            expected = "deepseek-v4-pro" if patches else "deepseek-flash"
            proc = start(
                [*launcher, *patches, "--json", *adopt, "-"],
                cwd,
                held_env,
                "Answer OK.",
            )
            try:
                model, tool_count, leaked, has_history = seen.get(timeout=10)
                check(
                    model == expected and tool_count == 0 and not leaked,
                    "unsafe provider request",
                )
                check(has_history, "native history missing from the resumed request")
                if label == "interrupt":
                    rc, locked, _ = invoke(adopt)
                    check(
                        rc == 1
                        and "already owned by an active write handle"
                        in first(locked, "error")["message"],
                        "second writer was not rejected",
                    )
                    save("locked", locked)
                if label == "timeout":
                    try:
                        proc.wait(timeout=0.2)
                    except subprocess.TimeoutExpired:
                        pass
                    else:
                        raise RuntimeError("transport returned before deadline")
                stop(proc, sig)
                rc, events, _ = collect(proc, timeout=5)
            finally:
                if proc.poll() is None:
                    stop(proc, signal.SIGKILL)
                    proc.communicate()
            print(
                f"{label}: exit={rc}, model={model}, tools={tool_count}, "
                f"final={any(e['type'] == 'final' for e in events)}"
            )
            check(
                first(events, "session")["sessionId"] == sid
                and not any(
                    (e.get("reason") or {}).get("kind") == "completed" for e in events
                ),
                "stopped process reported success",
            )
            try:
                os.killpg(proc.pid, 0)
            except ProcessLookupError:
                pass
            else:
                stop(proc, signal.SIGKILL)
                raise RuntimeError("process group survived exit")
            save(label, events)

    rc, reopened, _ = invoke(adopt)
    check(
        rc == 1
        and first(reopened, "session")["sessionId"] == sid
        and safe_error(reopened) == "MISSING_CREDENTIAL",
        "the killed process still owns the session",
    )

    # Use only the first-party public route for the real gate. Never fall back to a test host.
    live_env = dict(env)
    if os.environ.get("DEEPSEEK_API_KEY"):
        live_env["DEEPSEEK_API_KEY"] = os.environ["DEEPSEEK_API_KEY"]
    nonce = "BWC-" + secrets.token_hex(6)
    rc, events, _ = invoke(
        POLICY,
        "Remember the code " + nonce + ". Reply with that code only.",
        environment=live_env,
        timeout=60,
    )
    final = next((e for e in events if e["type"] == "final"), {})
    if rc or (final.get("reason") or {}).get("kind") != "completed":
        save("live-error", events)
        print(f"BLOCKED live model: exit={rc}, code={safe_error(events)}")
        return 2
    live_id = first(events, "session")["sessionId"]
    check(
        final["sessionId"] == live_id
        and nonce in final["text"]
        and not any(e["type"] in {"tool_call", "tool_result"} for e in events),
        "unexpected first live answer",
    )
    save("live-first", events)
    rc, events, _ = invoke(
        [*POLICY, "--session-id", live_id],
        "What was my code? Reply only with it.",
        environment=live_env,
        timeout=60,
    )
    final = first(events, "final")
    check(
        rc == 0
        and final["reason"]["kind"] == "completed"
        and final["sessionId"] == live_id
        and first(events, "session")["sessionId"] == live_id
        and not any(e["type"] in {"tool_call", "tool_result"} for e in events)
        and nonce in final["text"],
        "live context recall failed",
    )
    save("live-resume", events)
    print(
        "PASS live model: two confirmed answers, native context recalled after process exit"
    )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixtures", type=Path, help="write sanitized NDJSON to this directory"
    )
    args = parser.parse_args()
    if args.fixtures:
        args.fixtures.mkdir(parents=True, exist_ok=True)
    binary = shutil.which("dsh")
    check(binary is not None, "dsh is missing")
    with tempfile.TemporaryDirectory(prefix="pao-bwc0-", dir="/private/tmp") as temp:
        raise SystemExit(run(str(Path(binary).resolve()), Path(temp), args.fixtures))
