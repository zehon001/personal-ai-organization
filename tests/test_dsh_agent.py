from unittest.mock import Mock, call
from uuid import uuid4

import pytest

from apps.api import dsh_agent, plugins
from apps.api.agent_adapter import desktop
from apps.extensions import sandbox, text_runtime
from tests.test_bot_profiles import command, make_bot
from tests.test_phase1_chat import messages, registry, send

MODELS = [
    dsh_agent.ModelOption(
        provider="pao-local", model="local-fixture", label="Local fixture", efforts=[]
    )
]


def test_native_chat_checks_acl_before_allocating_and_replays(client, monkeypatch):
    ensure = Mock(side_effect=lambda project, *_, **options: "workspace-" + project)
    monkeypatch.setattr(dsh_agent, "ensure_session", ensure)
    monkeypatch.setattr(
        dsh_agent, "verify_scope", lambda *_, **__: dsh_agent.PERMISSION
    )
    monkeypatch.setattr(dsh_agent, "catalog", lambda: (MODELS, MODELS[0]))
    monkeypatch.setattr(
        dsh_agent,
        "rpc",
        lambda _: {
            "defaultPreset": "read-only",
            "options": [{"value": "read-only"}],
        },
    )
    bot = registry(client)["personal-assistant"]
    body = {"bot_id": bot["id"], "title": "DSH 项目会话", "runtime": "dsh"}
    assert (
        command(client, "conversations", {**body, "project_id": "foreign"}).status_code
        == 403
    )
    ensure.assert_not_called()
    key = str(uuid4())
    created = command(client, "conversations", {**body, "project_id": "dolphin"}, key)
    assert created.status_code == 201, created.text
    chat = created.json()
    assert chat["dsh_workspace_id"] == "workspace-dolphin"
    assert chat["dsh_model_id"] == "local-fixture"
    assert ensure.call_args.kwargs["follow_default"] is False
    assert "dsh_selection" not in chat
    assert (
        command(client, "conversations", {**body, "project_id": "dolphin"}, key).json()
        == chat
    )
    assert ensure.call_count == 1

    other = command(
        client, "conversations", {**body, "project_id": "sdk-sandbox"}
    ).json()
    assert other["dsh_workspace_id"] != chat["dsh_workspace_id"]
    assert other["dsh_session_id"] != chat["dsh_session_id"]
    assert send(client, chat, text="请解释彩虹。").status_code == 201
    native = Mock(return_value=("DSH fixture reply", 4))
    monkeypatch.setattr(dsh_agent, "native_turn", native)
    job = text_runtime.claim(compatible=True)
    assert job is not None
    text_runtime.generate(None, job)
    native.assert_called_once()
    assert native.call_args.args[0]["session_id"] == chat["dsh_session_id"]
    assert messages(client, chat)[-1]["content"]["runtime"] == "dsh"
    assert messages(client, chat)[-1]["delivery_status"] == "completed"

    assert (
        client.put("/api/v1/plugins/dsh-agent", json={"enabled": False}).status_code
        == 422
    )
    assert client.get("/api/v1/plugins/dsh-agent").json()["enabled"] is True


def test_dsh_catalog_keeps_the_selected_model_through_publication_and_sandbox(
    client, monkeypatch
):
    def rpc(method):
        if method == "permissionPresets/catalog":
            return {
                "defaultPreset": "read-only",
                "options": [{"value": "read-only"}, {"value": "workspace-write"}],
            }
        assert method == "session/modelCatalog"
        return {
            "default": {
                "provider": "fixture-native",
                "model": "local-default",
                "reasoningEffort": "high",
            },
            "routableProviders": ["fixture-native"],
            "groups": [
                {
                    "id": "fixture-native",
                    "name": "Native fixture",
                    "models": [
                        {
                            "id": "local-default",
                            "name": "Default",
                            "reasoning": {"efforts": [{"id": "high"}]},
                        },
                        {
                            "id": "local-alternative",
                            "name": "Alternate",
                            "reasoning": {"efforts": [{"id": "low"}]},
                        },
                    ],
                },
                {
                    "id": "missing-credentials",
                    "name": "Unavailable",
                    "models": [
                        {"id": "unavailable-model", "name": "Unavailable"},
                    ],
                },
            ],
        }

    monkeypatch.setattr(dsh_agent, "rpc", rpc)
    ensure = Mock(return_value="dsh-project")
    run_native = Mock(return_value=("Draft preview", 5))
    monkeypatch.setattr(dsh_agent, "ensure_session", ensure)
    monkeypatch.setattr(dsh_agent, "native_turn", run_native)
    # This catalog fixture allocates synthetic Sessions; scope transport is covered separately.
    monkeypatch.setattr(desktop, "resume", lambda config: "ready")

    provider = next(
        p
        for p in client.get("/api/v1/providers").json()
        if p["id"] == dsh_agent.PROVIDER
    )
    assert (
        provider["available"]
        and provider["base_url"] is None
        and not provider["has_secret"]
    )
    models = [
        item
        for item in client.get("/api/v1/models").json()
        if item["provider_connection_id"] == provider["id"]
    ]
    assert {m["model_id"] for m in models} == {"local-default", "local-alternative"}
    assert (
        next(m for m in models if m["id"] == dsh_agent.DEFAULT_MODEL)["model_id"]
        == "local-default"
    )
    status = client.get("/api/v1/plugins/dsh-agent").json()
    assert status["effective_selection"] == {
        "model": "local-default",
        "provider": "fixture-native",
        "reasoning": "high",
    }
    assert all(m["enabled"] for m in models)
    assert client.get("/api/v1/models").json() == models
    specific = next(m for m in models if m["model_id"] == "local-alternative")

    bot_id = make_bot(client, "dsh-fixture").json()["id"]
    path = f"bots/{bot_id}/profile"
    draft = client.get("/api/v1/" + path + "/draft").json()
    profile = draft["profile"]
    profile["model"].update(
        provider_connection_id=provider["id"],
        model_profile_id=specific["id"],
        reasoning_effort="low",
        dsh_permission="read-only",
    )
    profile["runtime"].update(
        runtime_adapter_id=dsh_agent.ADAPTER, runtime_profile_id=dsh_agent.RUNTIME
    )
    profile["permissions"]["project_allowlist"] = ["dolphin"]
    saved = command(
        client,
        path + "/draft",
        {"profile": profile, "expected_revision": draft["revision"]},
        method="PUT",
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["profile"]["model"]["model_profile_id"] == specific["id"]
    revision = {"expected_revision": saved.json()["revision"]}
    report = command(client, path + "/validate", revision)
    assert report.json()["errors"] == []
    trial = command(client, path + "/test", {**revision, "text": "请用一句问候。"})
    assert trial.status_code == 202, trial.text
    assert sandbox.run_one(None, local=False)
    preview = run_native.call_args.args[0]
    assert preview["selection"]["model"] == "local-alternative"
    assert preview["selection"]["reasoning"] == "low"
    assert preview["permission"] == "read-only"
    assert preview["follow_default"] is False
    assert preview["project_id"] == "_pao-profile-sandbox"
    assert run_native.call_count == 1
    assert client.get("/api/v1/" + path + "/tests").json()[0]["status"] == "completed"

    published = command(
        client,
        path + "/publish",
        {
            **revision,
            "change_reason": "使用 DSH 模型",
            "confirm_project_grants": True,
        },
    )
    assert published.status_code == 200, published.text
    chat = command(
        client,
        "conversations",
        {"title": "DSH Profile", "bot_id": bot_id, "project_id": "dolphin"},
    )
    assert chat.status_code == 201, chat.text
    assert chat.json()["dsh_model_id"] == "local-alternative"
    assert ensure.call_args.args[3]["model"] == "local-alternative"
    assert ensure.call_args.args[3]["reasoning"] == "low"
    assert ensure.call_args.kwargs["permission"] == "read-only"
    assert ensure.call_args.kwargs["follow_default"] is False
    assert send(client, chat.json(), text="请写一句问候").status_code == 201
    job = text_runtime.claim(compatible=True)
    assert job is not None
    text_runtime.generate(None, job)
    assert run_native.call_args.args[0]["selection"]["model"] == "local-alternative"
    assert run_native.call_args.args[0]["follow_default"] is False


def test_native_workspace_and_permission_are_verified(client, monkeypatch, tmp_path):
    directory = tmp_path.resolve() / "project"
    directory.mkdir(mode=0o700)
    other = str(tmp_path.resolve() / "other")
    monkeypatch.setattr(
        dsh_agent,
        "workspace",
        lambda project: {
            "path": str(directory),
            "workspaceId": project,
            "sessionIds": ["session-pao-case"],
        },
    )
    result = {
        "kind": "sequenced",
        "values": {
            "workingDirectory": other,
            "permissions": {"currentValue": "read-only"},
        },
    }
    native = Mock(return_value=result)
    monkeypatch.setattr(dsh_agent, "call", native)
    for path, permission in [
        (other, "read-only"),
        (str(directory), "danger-full-access"),
    ]:
        result["values"] = {
            "agentPreset": "pao-chat",
            "workingDirectory": path,
            "permissions": {"currentValue": permission},
        }
        try:
            dsh_agent.ensure_session(
                "project", "session-pao-case", "Case", None, workspace_id="project"
            )
        except dsh_agent.DSHErr as error:
            assert error.status_code == 403
        else:
            raise AssertionError(
                "DSH accepted a mismatched working directory or permission"
            )
    assert [call.args[0] for call in native.call_args_list] == [
        "session/projections",
        "session/projections",
    ]


@pytest.mark.parametrize("mode", ["read-only", "workspace-write", "danger-full-access"])
def test_native_permission_mode_and_workspace_are_pinned(monkeypatch, tmp_path, mode):
    root = tmp_path.resolve()
    directory = root / "bot" / "sessions" / "chat" / "conversation" / "session"
    directory.mkdir(mode=0o700, parents=True)
    monkeypatch.setattr(dsh_agent, "ROOT", root)
    monkeypatch.setattr(dsh_agent, "turn_result", lambda *_: ("回复", 3))
    path = str(directory)
    session_id = "session-pao-fixture"
    selection = {"provider": "pao-local", "model": "local-fixture", "reasoning": None}
    workspace = {"workspaceId": "fixture", "path": path, "sessionIds": []}
    values = {
        "agentPreset": "pao-chat",
        "workingDirectory": path,
        "permissions": {"currentValue": mode},
    }

    def call(method, request):
        if method == "session/rename":
            return None
        if method == "workspace/create":
            assert request == {"path": path}
            return {"workspace": workspace}
        if method == "session/create":
            assert request == {
                "workspaceId": "fixture",
                "sessionId": session_id,
                "agentPreset": "pao-chat",
                "permission": mode,
            }
            workspace["sessionIds"].append(session_id)
            return {"sessionId": session_id, "agentPreset": "pao-chat"}
        if method == "session/projections":
            assert request == {"sessionId": session_id}
            return {"kind": "sequenced", "values": values}
        if method == "session/selectModel":
            assert request["permission"] == mode
            return {"selected": selection}
        if method == "session/prompt":
            assert request["permission"] == mode
            assert request["workspaceId"] == "fixture"
            return {"accepted": True}
        if method == "session/events":
            return {"records": []}
        raise AssertionError(f"Unexpected RPC {method}")

    native = Mock(side_effect=call)
    monkeypatch.setattr(dsh_agent, "call", native)
    config = {
        "project_id": "fixture",
        "session_id": session_id,
        "title": "测试",
        "selection": selection,
        "permission": mode,
        "workspace_path": path,
        "managed": True,
    }
    config["workspace_id"] = desktop.create_session(config)
    assert config["workspace_id"] == "fixture"
    assert desktop.resume(config) == "ready"
    prompt = [{"content": "测试配置"}, {"content": "测试消息"}]
    assert desktop.invoke(config, "request", prompt, lambda: True) == ("回复", 3)

    values["permissions"]["currentValue"] = (
        "workspace-write" if mode == "read-only" else "read-only"
    )
    native.reset_mock()
    with pytest.raises(dsh_agent.DSHErr, match="权限已变化"):
        desktop.resume(config)
    with pytest.raises(dsh_agent.DSHErr, match="原 Agent 会话不可恢复"):
        desktop.invoke(config, "request", prompt, lambda: True)
    assert [call.args[0] for call in native.call_args_list] == [
        "session/projections"
    ] * 2


def test_permission_catalog_ignores_desktop_default_and_custom_presets(monkeypatch):
    monkeypatch.setattr(
        dsh_agent,
        "rpc",
        lambda _: {
            "defaultPreset": "danger-full-access",
            "options": [
                {"value": mode}
                for mode in (
                    "custom",
                    "danger-full-access",
                    "workspace-write",
                    "read-only",
                )
            ],
        },
    )
    assert dsh_agent.permission_catalog() == (
        ["read-only", "workspace-write", "danger-full-access"],
        "read-only",
    )


@pytest.mark.parametrize(
    ("current", "wrong_path", "readback", "error"),
    [
        ("read-only", False, "workspace-write", None),
        ("workspace-write", False, "workspace-write", None),
        ("read-only", False, "read-only", "未应用所选权限"),
        ("danger-full-access", False, None, "当前权限已变化"),
        ("read-only", True, None, "超出项目工作区"),
    ],
)
def test_update_existing_native_session_requires_scope_and_readback(
    monkeypatch, tmp_path, current, wrong_path, readback, error
):
    directory = tmp_path.resolve() / "session"
    directory.mkdir(mode=0o700)
    config = {
        "session_id": "session-pao-fixture",
        "workspace_id": "fixture",
        "workspace_path": str(directory),
        "permission": "read-only",
    }

    def projection(mode, path):
        return {
            "kind": "sequenced",
            "values": {
                "agentPreset": "pao-chat",
                "workingDirectory": str(path),
                "permissions": {"currentValue": mode},
            },
        }

    native = Mock(
        side_effect=[
            projection(current, directory.parent if wrong_path else directory),
            projection("workspace-write", directory),
            projection(readback, directory),
        ]
    )
    monkeypatch.setattr(dsh_agent, "call", native)
    if error:
        with pytest.raises(dsh_agent.DSHErr, match=error):
            desktop.set_permission(config, "workspace-write")
    else:
        assert desktop.set_permission(config, "workspace-write") == "workspace-write"
    assert config["permission"] == "read-only"
    expected_projection = call(
        "session/projections", {"sessionId": config["session_id"]}
    )
    expected = [expected_projection]
    if readback:
        expected.extend(
            [
                call(
                    "session/permission",
                    {
                        "sessionId": config["session_id"],
                        "workspaceId": config["workspace_id"],
                        "permission": "workspace-write",
                    },
                ),
                expected_projection,
            ]
        )
    assert native.call_args_list == expected


def test_native_turn_archives_after_reply_with_selected_permission(monkeypatch):
    ensure = Mock(return_value="workspace-id")
    monkeypatch.setattr(dsh_agent, "ensure_session", ensure)
    mock_call = Mock(
        side_effect=[{"accepted": True}, {"records": []}, {"archived": True}]
    )
    monkeypatch.setattr(dsh_agent, "call", mock_call)
    monkeypatch.setattr(
        dsh_agent, "turn_result", lambda page, request, turn=None: ("回复", 3)
    )
    config = {
        "session_id": "session-pao-fixture",
        "workspace_id": None,
        "workspace_path": "/private/scratch",
        "title": "验收",
        "project_id": "dolphin",
        "selection": {"model": "model", "provider": "provider", "reasoning": "high"},
        "follow_default_reasoning": False,
        "permission": "read-only",
        "archive_after_run": True,
    }
    prompt = [{"content": "测试配置"}, {"content": "测试消息"}]
    assert dsh_agent.native_turn(config, "request", prompt, lambda: True) == ("回复", 3)
    assert ensure.call_args.kwargs["permission"] == "read-only"
    assert ensure.call_args.kwargs["directory"] == "/private/scratch"
    assert [call.args[0] for call in mock_call.call_args_list] == [
        "session/prompt",
        "session/events",
        "session/archive",
    ]
    sent = mock_call.call_args_list[0].args[1]
    assert sent["selection"]["reasoning"] == "high"
    assert sent["permission"] == "read-only"
    assert sent["followDefaultReasoning"] is False


def test_dsh_event_reader_matches_the_native_request_turn():
    def event(kind, **data):
        return {"type": "event", "event": {"type": kind, "data": data}}

    page = {
        "records": [
            event("turn/start", turn=6),
            event("user/message", source={"rpcId": "old"}),
            event(
                "assistant/message",
                turn=6,
                message={"content": [{"type": "text", "text": "old"}]},
            ),
            event("turn/end", turn=6, reason={"kind": "completed"}),
            event("turn/start", turn=7),
            event("user/message", source={"rpcId": "latest"}),
            event("user/message", source={"kind": "runtime-context"}),
            event(
                "assistant/message",
                turn=7,
                message={"content": [{"type": "text", "text": "current"}]},
                usage={"outputTokens": 3},
            ),
            event("turn/end", turn=7, reason={"kind": "completed"}),
        ],
    }
    assert dsh_agent.turn_result(page, "latest") == ("current", 3)
    assert dsh_agent.turn_result(page, "missing") is None
    observed = {}
    assert dsh_agent.turn_result(page, "latest", reported_usage=observed) == (
        "current",
        3,
    )
    assert observed == {}
    page["records"][-2]["event"]["data"]["usage"]["cacheReadTokens"] = 0
    assert dsh_agent.turn_result(page, "latest", reported_usage=observed) == (
        "current",
        3,
    )
    assert observed == {"cached_input_tokens": 0}
    tokens = dsh_agent.MAX_OUTPUT_TOKENS + 1
    page["records"][-2]["event"]["data"]["usage"]["outputTokens"] = tokens
    with pytest.raises(dsh_agent.DSHErr) as exceeded:
        dsh_agent.turn_result(page, "latest")
    assert (
        exceeded.value.code == "turn-failed" and exceeded.value.output_tokens == tokens
    )


def test_github_discovery_and_management_use_pinned_native_bundles(client, monkeypatch):
    downloader = Mock(return_value={"sha": "a" * 40})
    monkeypatch.setattr(plugins, "download", downloader)
    response = command(
        client, "plugins/sources", {"url": "https://github.com@other.test/owner/bundle"}
    )
    assert response.status_code == 422
    downloader.assert_not_called()
    manifest = {
        "format": 1,
        "plugins": [
            {
                "name": "@pao/fixture",
                "versions": [
                    {
                        "version": "1.2.3",
                        "source": {
                            "type": "git",
                            "url": "https://github.com/pao/fixture",
                            "commit": "b" * 40,
                        },
                    },
                    {
                        "version": "2.0.0",
                        "source": {
                            "type": "git",
                            "url": "https://github.com/pao/fixture",
                            "commit": "HEAD",
                        },
                    },
                ],
            }
        ],
    }
    downloader.side_effect = [{"sha": "a" * 40}, manifest]
    source = command(
        client, "plugins/sources", {"url": "https://github.com/pao/fixture"}
    ).json()
    assert [(item["name"], item["version"]) for item in source["entries"]] == [
        ("@pao/fixture", "1.2.3")
    ]
    assert downloader.call_args.args[0].endswith("/" + "a" * 40 + "/plugin-index.json")
    native = Mock(return_value={"application": "applied"})
    monkeypatch.setattr(dsh_agent, "rpc", native)
    body = {"source_id": source["id"], "name": "@pao/fixture", "version": "1.2.3"}
    assert command(client, "plugins/bundles/install", body).status_code == 200
    path, args = native.call_args.args
    assert path == "pluginManager/installBundle"
    assert args["spec"].endswith("#" + "b" * 40)
    assert args["options"]["enabled"] is False
    assert (
        command(
            client,
            "plugins/bundles/manage",
            {"name": "@pao/fixture", "action": "enable"},
        ).status_code
        == 422
    )
    assert native.call_count == 1
    assert (
        command(
            client,
            "plugins/bundles/manage",
            {"name": "@pao/fixture", "action": "enable", "confirm": True},
        ).status_code
        == 200
    )
    assert native.call_args.args == (
        "pluginManager/setBundleEnabled",
        {"name": "@pao/fixture", "enabled": True},
    )
    assert (
        command(
            client,
            "plugins/bundles/manage",
            {"name": "@pao/fixture", "action": "remove", "confirm": True},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/plugins/bundles").json() == []
