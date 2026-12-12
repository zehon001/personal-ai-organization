"""In-memory protocol transcripts. No process, host profile or real RPC is used."""

import hashlib
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from apps.pao import adapters
from apps.pao.adapters import acp, codex, desktop
from apps.pao.adapters.common import Refused


def event(kind, **data):
    return {"event": {"type": kind, "data": data}}


class DesktopBridge:
    def __init__(self, directory):
        self.instance_id = "test"
        self.plugin_version = "test"
        self.profile = "pao"
        self.agent_preset = "pao-chat"
        self.session_prefix = "pao-"
        self.workspace_root = directory / "registry"
        self.workspace_root.mkdir(mode=0o700)
        self.calls = []
        self.records = []
        self.delay = False
        self.lost = False
        self.permission = "read-only"
        self.model = {
            "provider": "provider",
            "model": "example",
            "reasoningEffort": "low",
        }

    def call(self, host, method, **args):
        assert host is self
        self.calls.append((method, args))
        if method == "session/modelCatalog":
            return {
                "groups": [
                    {
                        "id": "provider",
                        "models": [
                            {"id": "example", "reasoning": {"efforts": [{"id": "low"}]}}
                        ],
                    }
                ],
                "routableProviders": ["provider"],
            }
        if method == "permissionPresets/catalog":
            return {"options": [{"value": "read-only"}]}
        if method == "workspace/create":
            self.cwd = args["path"]
            return {"workspace": {"path": self.cwd, "workspaceId": "workspace"}}
        if method == "session/create":
            self.session = args["sessionId"]
            return args
        if method == "session/rename":
            return {}
        if method == "session/selectModel":
            return {"selected": self.model}
        if method == "session/projections":
            assert self.session == args["sessionId"]
            return {
                "kind": "sequenced",
                "values": {
                    "workingDirectory": self.cwd,
                    "agentPreset": self.agent_preset,
                    "permissions": {"currentValue": self.permission},
                    "modelSelection": {"next": self.model},
                },
            }
        if method == "session/attachmentCapabilities":
            return {
                "version": 1,
                "native_files": True,
                "native_handle_paths": True,
                "scoped_attachment_read": True,
            }
        if method == "session/prepareAttachments":
            for item in args["files"]:
                path = Path(self.cwd) / item["path"]
                assert path.stat().st_mode & 0o777 == 0o400
                assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
            return {
                "version": 1,
                "files": [item | {"receiptId": "private"} for item in args["files"]],
            }
        if method == "session/releaseAttachments":
            return {"released": True}
        if method == "session/prompt":
            turn = len(self.records) + 1
            self.records.extend(
                [
                    event("turn/start", turn=turn),
                    event("user/message", source={"rpcId": args["requestId"]}),
                    event("user/message", source={"kind": "runtime-context"}),
                    event(
                        "tool/call",
                        name="read_message_attachment",
                        callId="T",
                        turn=turn,
                        arguments="private",
                    ),
                    event(
                        "assistant/message",
                        turn=turn,
                        message={
                            "content": [
                                {"type": "thinking", "text": "private"},
                                {"type": "text", "text": "answer " + args["requestId"]},
                            ]
                        },
                    ),
                ]
            )
            if not self.delay:
                self.records.append(
                    event("turn/end", turn=turn, reason={"kind": "completed"})
                )
            if self.lost:
                raise TimeoutError("private")
            return {"accepted": True}
        if method == "session/events":
            return {"records": self.records}
        if method == "session/cancel":
            self.records.append(event("turn/end", turn=1, reason={"kind": "aborted"}))
            return {}
        if method == "session/archive":
            assert (
                args["workspacePath"] == self.cwd and args["sessionId"] == self.session
            )
            return {"archived": True}
        pytest.fail(method)


@pytest.fixture
def desktop_pair(monkeypatch, tmp_path):
    base = tmp_path.resolve()
    root = base / "workspaces"
    root.mkdir(mode=0o700)
    workspace = root / "bot"
    workspace.mkdir(mode=0o700)
    host = DesktopBridge(base)
    monkeypatch.delenv("PAO_DSH_PROFILE", raising=False)
    monkeypatch.setattr(
        desktop.bridge, "discover", lambda: SimpleNamespace(bridges=[host])
    )
    monkeypatch.setattr(desktop, "_rpc", host.call)
    monkeypatch.setattr(
        desktop,
        "inventory",
        lambda identity, paths: [{"id": "workspace", "sessions": [host.session]}],
    )
    monkeypatch.setattr(desktop.time, "sleep", lambda _: None)
    connection = desktop.discover()
    assert [method for method, _ in host.calls] == [
        "session/modelCatalog",
        "permissionPresets/catalog",
    ]
    return host, {
        "agent": "desktop",
        "identity": connection["identity"],
        "native": "",
        "files": [],
        "key": "first",
        "model": "provider/example",
        "effort": "low",
        "permission": "read",
        "workspace": str(workspace),
        "root": str(root),
        "prompt": "  signal\n",
    }


def execute(req, stopped=lambda: False):
    log = []
    adapters.run(req, log.append, stopped)
    return log


def test_desktop_tied_to_exact_scope(desktop_pair):
    host, req = desktop_pair
    first = execute(req)
    assert [row["kind"] for row in first] == [
        "session",
        "written",
        "accepted",
        "tool",
        "done",
    ]
    assert [a["path"] for name, a in host.calls if name == "workspace/create"] == [
        req["root"],
        req["workspace"],
    ]
    title = next(args["title"] for name, args in host.calls if name == "session/rename")
    assert title == "bot · " + host.session[-6:] and host.session.startswith(
        host.session_prefix
    )
    second = req | {
        "previous_key": "first",
        "key": "second",
        "native": first[0]["native"],
        "prompt": "next",
    }
    result = execute(second)
    assert result[-1] == {"kind": "done", "text": "answer second"}
    assert [
        args["content"] for name, args in host.calls if name == "session/prompt"
    ] == [[{"type": "text", "text": req["prompt"]}], [{"type": "text", "text": "next"}]]
    assert "private" not in str(result)
    assert execute(second)[-1]["kind"] == "undelivered"
    assert (
        execute(second | {"key": "third", "previous_key": "different"})[-1]["kind"]
        == "undelivered"
    )
    assert [name for name, _ in host.calls].count("session/prompt") == 2
    assert [name for name, _ in host.calls].count("session/create") == 1
    assert adapters.archive(second)


@pytest.mark.parametrize(
    "mutation",
    [
        {"permission": "full"},
        {"effort": "high"},
        {"identity": "different"},
        {"root": "/"},
    ],
)
def test_block_unavailable_before_workspace(desktop_pair, mutation):
    host, req = desktop_pair
    assert execute(req | mutation)[-1]["kind"] == "undelivered"
    assert not any(name == "workspace/create" for name, _ in host.calls)


def test_desktop_ambiguous_receipt_only_queries_original(desktop_pair):
    host, req = desktop_pair
    host.lost = True
    result = execute(req)
    assert result[-1]["kind"] == "unknown" and "private" not in str(result)
    request = req | {"native": result[0]["native"]}
    verified = []
    adapters.verify(request, verified.append)
    assert verified[-1] == {"kind": "done", "text": "answer first"}
    adapters.verify(request | {"key": "absent"}, verified.append)
    assert verified[-1]["kind"] == "unknown"
    assert [name for name, _ in host.calls].count("session/prompt") == 1


def test_desktop_cancel_only_when_exact_turn_is_active(desktop_pair):
    host, req = desktop_pair
    host.delay = True
    result = execute(req, lambda: bool(host.records))
    assert result[-1]["kind"] == "stopped"
    assert [name for name, _ in host.calls].count("session/cancel") == 1
    assert sum(row["kind"] == "tool" for row in result) == 1


def test_desktop_never_submits_on_permission_drift_or_callback_failure(desktop_pair):
    host, req = desktop_pair
    host.permission = "workspace-write"
    assert execute(req)[-1]["kind"] == "undelivered"
    host.permission = "read-only"

    def reject(event):
        if event["kind"] == "written":
            raise RuntimeError("lost lease")

    with pytest.raises(RuntimeError, match="lost lease"):
        adapters.run(req, reject, lambda: False)
    assert not any(name == "session/prompt" for name, _ in host.calls)


def test_desktop_scoped_file_receipt_and_cleanup(desktop_pair, tmp_path):
    host, req = desktop_pair
    source = tmp_path.resolve() / "notes.md"
    source.write_bytes(b"private attachment")
    source.chmod(0o400)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    file = {
        "path": str(source),
        "name": source.name,
        "mime": "text/markdown",
        "sha256": digest,
    }
    result = execute(req | {"files": [file]})
    kinds = [row["kind"] for row in result]
    assert kinds == [
        "session",
        "attachment",
        "attachment",
        "written",
        "accepted",
        "tool",
        "attachment",
        "done",
    ]
    assert "private" not in str(result)
    submitted = next(
        args["content"] for name, args in host.calls if name == "session/prompt"
    )
    assert submitted[-1] == {"type": "file", "receiptId": "private"}
    assert source.read_bytes() == b"private attachment"
    assert not (Path(req["workspace"]) / "input").exists()
    malformed = file | {"sha256": "0" * 64}
    assert execute(req | {"files": [malformed]})[-1]["kind"] == "undelivered"
    assert [name for name, _ in host.calls].count("session/prepareAttachments") == 1


def test_desktop_refuses_modified_grant(desktop_pair):
    host, req = desktop_pair
    path = Path(req["workspace"])
    desktop._grant(host, path)
    grant = next((host.workspace_root / ".targets").iterdir())
    grant.unlink()
    grant.symlink_to(path.parent)
    with pytest.raises(Refused):
        desktop._grant(host, path, remove=True)
    assert grant.readlink() == path.parent


class CodexClient:
    def __init__(self, path):
        self.path = path
        self.events = iter(
            [
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": "other", "turnId": "T", "delta": "private"},
                },
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": "N", "turnId": "T", "delta": "answer"},
                },
                {
                    "method": "turn/completed",
                    "params": {
                        "threadId": "N",
                        "turn": {
                            "id": "T",
                            "status": "completed",
                            "itemsView": "full",
                            "items": [
                                {
                                    "type": "agentMessage",
                                    "text": "answer",
                                    "phase": "final_answer",
                                }
                            ],
                        },
                    },
                },
            ]
        )

    def call(self, method, params, **_kw):
        if method == "model/list":
            return {
                "data": [
                    {
                        "hidden": False,
                        "model": "test",
                        "supportedReasoningEfforts": [{"reasoningEffort": "low"}],
                    }
                ]
            }
        if method == "thread/start":
            return params | {
                "thread": {"id": "N", "cwd": self.path},
                "activePermissionProfile": {"id": params["permissions"]},
                "sandbox": {"type": "readOnly", "networkAccess": False},
            }
        if method == "turn/start":
            return {"turn": {"id": "T"}}
        pytest.fail(method)

    def event(self, _timeout):
        return next(self.events)


def test_codex_stream_bound_to_turn(monkeypatch, tmp_path):
    path = str(tmp_path.resolve())

    @contextmanager
    def connect(_request):
        yield CodexClient(path), "account"

    monkeypatch.setattr(codex, "_connect", connect)
    request = {
        "agent": "codex",
        "identity": "account",
        "model": "test",
        "effort": "low",
        "permission": "read",
        "key": "K",
        "workspace": path,
        "prompt": "request",
    }
    events = execute(request)
    assert [e["kind"] for e in events] == [
        "session",
        "written",
        "accepted",
        "delta",
        "done",
    ]
    assert "private" not in str(events)


def test_acp_ignore_private_reasoning_and_dont_admit_errors():
    class ACP:
        sequence = 4

        def call(self, method, params, *, update, stopped):
            update(
                {
                    "sessionUpdate": "agent_thought_chunk",
                    "content": {"type": "text", "text": "private"},
                }
            )
            update(
                {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "public"},
                }
            )
            return {"stopReason": params["sessionId"]}

    events = []
    with pytest.raises(Refused):
        acp._prompt(ACP(), "cancelled", [], events.append, lambda: False)
    assert events == [{"kind": "written"}]
    assert acp._prompt(ACP(), "end_turn", [], events.append, lambda: False) == {
        "kind": "done",
        "text": "public",
    }
    assert events[-1]["kind"] == "accepted"
    assert "private" not in str(events)


def test_archive_cannot_cancel_running_session(desktop_pair):
    host, req = desktop_pair
    events = execute(req)
    session = events[0]["native"]
    host.records.pop()
    assert not adapters.archive(req | {"native": session})
    assert not any(method == "session/archive" for method, _ in host.calls)


def test_inventory_separates_archive_from_workspace_removal(tmp_path, monkeypatch):
    import json

    host = SimpleNamespace(profile_directory=tmp_path.resolve(), session_prefix="pao-")
    monkeypatch.setattr(desktop, "_host", lambda _: host)
    storage = host.profile_directory / "storages"
    storage.mkdir(mode=0o700)
    path = storage / "workspace.json"
    data = {
        "unit": {"name": "workspace", "version": 2},
        "global": {"workspaceIds": ["a", "b"], "archivedSessionIds": ["pao-1"]},
        "tables": {
            "workspaces": {
                "a": {"path": "/test", "sessionIds": ["pao-1", "pao-2"]},
                "b": {"path": "/other", "sessionIds": ["other"]},
            }
        },
    }
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    assert desktop.inventory("profile", ["/test"]) == [
        {"id": "a", "path": "/test", "sessions": ["pao-2"]}
    ]
    data["global"].update(
        {
            "archivedSessionIds": ["pao-1", "pao-2"],
            "workspaceIds": ["b"],
            "pendingMutation": {"operation": "delete", "workspaceId": "a"},
        }
    )
    path.write_text(json.dumps(data))
    with pytest.raises(Refused):
        desktop.inventory("profile", ["/test"])
    del data["global"]["pendingMutation"]
    del data["tables"]["workspaces"]["a"]
    path.write_text(json.dumps(data))
    assert desktop.inventory("profile", ["/test"]) == []
    assert desktop.archived("profile", ["pao-1", "pao-2"]) == {
        "pao-1": True,
        "pao-2": True,
    }


def test_acp_denies_permissions_and_filters_out_of_scope_updates(monkeypatch):
    client = acp.Client(None)
    written = []
    observed = []
    frames = iter(
        [
            {
                "id": 2,
                "method": "session/request_permission",
                "params": {"sessionId": "S"},
            },
            {
                "method": "session/update",
                "params": {"sessionId": "other", "update": {"private": True}},
            },
            {
                "method": "session/update",
                "params": {"sessionId": "S", "update": {"data": "public"}},
            },
            {"id": 1, "result": {"stopReason": "end_turn"}},
        ]
    )
    monkeypatch.setattr(client, "_read", lambda: next(frames))
    monkeypatch.setattr(client, "write", written.append)
    assert (
        client.call("session/prompt", {"sessionId": "S"}, update=observed.append)[
            "stopReason"
        ]
        == "end_turn"
    )
    assert observed == [{"data": "public"}]
    assert written[-1]["result"]["outcome"]["outcome"] == "cancelled"


def test_acp_resume_never_mutates_model():
    updates = []

    class Client:
        def call(self, method, params):
            assert method == "session/set_config_option"
            updates.append(params)
            return {"configOptions": [{"id": "model", "currentValue": params["value"]}]}

    options = [{"id": "model", "currentValue": '["provider","old"]'}]
    request = {"model": "provider/new", "native": "S"}
    with pytest.raises(Refused):
        acp._configure(Client(), request, "S", options)
    assert not updates
    acp._configure(Client(), request | {"native": ""}, "new", options)
    assert updates == [
        {"sessionId": "new", "configId": "model", "value": '["provider","new"]'}
    ]


def test_native_injection_is_not_a_user_turn_or_a_prompt(desktop_pair):
    host, req = desktop_pair
    bot = Path(req["workspace"])
    cwd = bot / "dsh-v3"
    cwd.mkdir(mode=0o700)
    instructions = "# 固定身份\n\n## 行为规范\n只回答本题。\n"
    file = cwd / "AGENTS.md"
    file.write_text(instructions)
    file.chmod(0o400)
    req = req | {
        "bot_workspace": str(bot),
        "workspace": str(cwd),
        "instructions": {
            "text": instructions,
            "channel": "AGENTS.md",
            "sha256": hashlib.sha256(instructions.encode()).hexdigest(),
            "cwd": str(cwd),
        },
    }
    original_call = host.call

    def native(host_, method, **args):
        result = original_call(host_, method, **args)
        if method == "session/prompt" and args["requestId"] == "first":
            host.records.insert(
                2,
                event(
                    "user/message",
                    source={"kind": "agent-instructions", "form": "instructions"},
                    content=[
                        {
                            "type": "text",
                            "text": "Instructions from: AGENTS.md\n\n" + instructions,
                        }
                    ],
                ),
            )
        return result

    from unittest.mock import patch

    with patch.object(desktop, "_rpc", native):
        events = execute(req)
        assert [e["kind"] for e in events].count("context") == 1
        assert events[-1]["kind"] == "done"
        session = next(e["native"] for e in events if e["kind"] == "session")
        assert [a["path"] for n, a in host.calls if n == "workspace/create"] == [
            req["root"],
            str(bot),
            str(cwd),
        ]
        assert (
            next(a["title"] for n, a in host.calls if n == "session/rename")
            == "bot · " + session[-6:]
        )
        next_request = req | {
            "key": "second",
            "native": session,
            "previous_key": "first",
            "prompt": "再问",
        }
        continued = execute(next_request)
        assert continued[-1]["kind"] == "done" and not any(
            e["kind"] == "context" for e in continued
        )
        assert [
            args["content"] for name, args in host.calls if name == "session/prompt"
        ] == [
            [{"type": "text", "text": "  signal\n"}],
            [{"type": "text", "text": "再问"}],
        ]
        file.chmod(0o600)
        file.write_text("不同的指令")
        assert execute(req | {"key": "third"})[-1]["kind"] == "undelivered"
        assert sum(n == "session/prompt" for n, _ in host.calls) == 2


def test_codex_instructions_use_session_field(tmp_path):
    path = str(tmp_path.resolve())
    req = {
        "workspace": path,
        "bot_workspace": path,
        "model": "test",
        "agent": "codex",
        "instructions": {
            "cwd": path,
            "text": "role",
            "channel": "developerInstructions",
            "sha256": hashlib.sha256(b"role").hexdigest(),
        },
    }

    class Client(CodexClient):
        def call(self, method, params, **kw):
            assert params["developerInstructions"] == "role"
            return super().call(method, params, **kw)

    events = []
    assert codex._session(Client(path), req, events.append) == "N"
    assert codex._input(req | {"prompt": "only question"}, {}) == [
        {"type": "text", "text": "only question"}
    ]
