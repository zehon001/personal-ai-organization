import json
from unittest.mock import Mock, call, create_autospec
from uuid import uuid4

import pytest

from apps.api import chat_worker, dsh_agent, plugins, runtime_registry
from apps.api.agent_adapter import desktop
from apps.extensions import sandbox
from tests.test_a1_runtime_bindings import base, choices, get
from tests.test_a3_configuration import create_binding, draft, publish_profile
from tests.test_bot_profiles import command
from tests.test_phase1_chat import messages, registry, send

MODELS = [
    dsh_agent.ModelOption(
        provider="pao-local", model="local-fixture", label="Local fixture", efforts=[]
    )
]


def test_native_chat_checks_acl_before_allocating_and_replays(
    client, desktop_dsh, monkeypatch
):
    ensure = Mock(side_effect=lambda project, *_, **options: "workspace-" + project)
    monkeypatch.setattr(dsh_agent, "ensure_session", ensure)
    monkeypatch.setattr(
        dsh_agent,
        "status",
        lambda _: dsh_agent.Status(
            enabled=True, connected=True, models=MODELS, effective_selection=MODELS[0]
        ),
    )
    bot = registry(client)["personal-assistant"]
    body = {"bot_id": bot["id"], "title": "DSH 项目会话"}
    assert (
        command(client, "conversations", {**body, "project_id": "foreign"}).status_code
        == 403
    )
    ensure.assert_not_called()
    key = str(uuid4())
    created = command(client, "conversations", {**body, "project_id": "dolphin"}, key)
    assert created.status_code == 201, created.text
    chat = created.json()
    assert (
        command(client, "conversations", {**body, "project_id": "dolphin"}, key).json()
        == chat
    )
    ensure.assert_not_called()

    def native_reply(config, _key, _prompt, active):
        assert active()
        config["observe"]("dispatching")
        return "DSH fixture reply", 4

    native = Mock(side_effect=native_reply)
    monkeypatch.setattr(dsh_agent, "native_turn", native)

    def generated(chat):
        assert send(client, chat, text="请解释彩虹。").status_code == 201
        job = chat_worker.claim()
        assert job is not None
        chat_worker.generate(job)
        return get(client, f"conversations/{chat['id']}/agent-session")

    first = generated(chat)
    native.assert_called_once()
    ensure.assert_called_once()
    assert first["native_workspace_id"] == "workspace-dolphin"
    assert first["model"] == "local-fixture"
    assert ensure.call_args.kwargs["follow_default"] is False
    assert native.call_args.args[0]["session_id"] == first["native_session_id"]
    reply = messages(client, chat)[-1]
    assert reply["content"]["runtime"] == "agent"
    assert reply["content"]["text"] == "DSH fixture reply"
    assert reply["delivery_status"] == "completed"

    other = command(
        client, "conversations", {**body, "project_id": "sdk-sandbox"}
    ).json()
    second = generated(other)
    assert second["native_workspace_id"] != first["native_workspace_id"]
    assert second["native_session_id"] != first["native_session_id"]
    instance = get(client, "agent-runtime/instances/" + first["runtime_instance_id"])
    assert (
        client.put(
            f"/api/v1/agent-runtime/instances/{instance['id']}/enabled",
            json={
                "enabled": False,
                "expected_revision": instance["revision"],
                "reason": "合成核对",
            },
        ).status_code
        == 422
    )
    assert get(client, f"agent-runtime/instances/{instance['id']}")["enabled"]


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
    monkeypatch.setattr(dsh_agent, "ensure_session", ensure)
    monkeypatch.setattr(desktop, "resume", lambda config: "ready")

    def reply(config, _key, _prompt, active):
        assert active()
        config["observe"]("dispatching")
        return "Draft preview", 5

    run_native = Mock(side_effect=reply)
    monkeypatch.setattr(dsh_agent, "native_turn", run_native)
    instance = next(
        item
        for item in get(client, "agent-runtime/instances")
        if item["agent_type_id"] == runtime_registry.DSH_TYPE
    )
    configured = get(client, f"agent-runtime/instances/{instance['id']}/configuration")
    catalog, default = dsh_agent.catalog()
    assert {m.model for m in catalog} == {"local-default", "local-alternative"}
    assert default.model_dump() == {
        "model": "local-default",
        "provider": "fixture-native",
        "reasoning": "high",
    }
    assert {m["value"] for m in configured["choices"]["model"]} == {
        dsh_agent.DEFAULT_MODEL,
        *(model.profile_id for model in catalog),
    }
    assert (
        get(client, f"agent-runtime/instances/{instance['id']}/configuration")
        == configured
    )
    specific = next(m for m in catalog if m.model == "local-alternative")

    member = draft(client, "DSH 模型独立验收")
    path = f"bots/{member['id']}/profile"
    published = publish_profile(
        client, path, "选择绑定外的角色配置", projects=["dolphin"]
    )
    binding = create_binding(
        client,
        member,
        instance,
        projects=["dolphin"],
        permissions={
            "adapter_config_version": 1,
            "provider": specific.provider,
            "model": specific.profile_id,
            "thinking_level": "low",
            "native_permission": "read-only",
        },
    )
    revision = get(client, base(member))["preferences"]["revision"]
    assert choices(client, member, binding["id"], revision=revision).is_success
    profile_draft = get(client, path + "/draft")
    assert (
        "model" not in profile_draft["profile"]
        and "runtime" not in profile_draft["profile"]
    )
    rev = {"expected_revision": profile_draft["revision"]}
    assert command(client, path + "/validate", rev).json()["errors"] == []
    trial = command(
        client,
        path + "/test",
        {
            **rev,
            "text": "请用一句问候。",
            "binding_id": binding["id"],
            "binding_version_id": binding["version"]["id"],
        },
    )
    assert trial.status_code == 202, trial.text
    job = sandbox.claim()
    assert job
    assert sandbox.run(job)
    preview = run_native.call_args.args[0]
    assert preview["selection"]["model"] == "local-alternative"
    assert preview["selection"]["reasoning"] == "low"
    assert preview["permission"] == "read-only" and not preview["follow_default"]
    assert preview["project_id"] is None
    run_native.assert_called_once()
    assert get(client, path + "/tests")[0]["status"] == "completed"

    chat = command(
        client,
        "conversations",
        {"title": "DSH Profile", "bot_id": member["id"], "project_id": "dolphin"},
    )
    assert chat.status_code == 201, chat.text
    assert send(client, chat.json(), text="请写一句问候").status_code == 201
    job = chat_worker.claim()
    assert job is not None
    chat_worker.generate(job)
    fixed = get(client, "conversations/" + chat.json()["id"] + "/agent-session")
    assert fixed["model"] == "local-alternative"
    assert fixed["profile_version_id"] == published["id"]
    assert fixed["runtime_binding_version_id"] == binding["version"]["id"]
    assert ensure.call_args.args[3]["model"] == "local-alternative"
    assert ensure.call_args.args[3]["reasoning"] == "low"
    assert ensure.call_args.kwargs["permission"] == "read-only"
    assert ensure.call_args.kwargs["follow_default"] is False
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
    desktop_root = root / "desktop"
    storages = desktop_root / "storages"
    storages.mkdir(mode=0o700, parents=True)
    registration = storages / "workspace.json"
    monkeypatch.setenv("DSH_HOME", str(desktop_root))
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
            registration.write_text(
                json.dumps(
                    {
                        "unit": {"name": "workspace", "version": 2},
                        "global": {"archivedSessionIds": []},
                        "tables": {"workspaces": {workspace["workspaceId"]: workspace}},
                    }
                )
            )
            registration.chmod(0o600)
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
    assert (
        dsh_agent.native_registration(session_id, config["workspace_id"], path)
        == "registered"
    )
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


def test_native_session_can_be_archived_after_reply_with_selected_permission(
    monkeypatch,
):
    ensure = Mock(return_value="workspace-id")
    monkeypatch.setattr(dsh_agent, "ensure_session", ensure)
    events = {"records": []}
    mock_call = Mock(side_effect=[{"accepted": True}, events, {"archived": True}])
    monkeypatch.setattr(dsh_agent, "call", mock_call)
    turn_result = create_autospec(dsh_agent.turn_result, return_value=("回复", 3))
    monkeypatch.setattr(dsh_agent, "turn_result", turn_result)
    config = {
        "session_id": "session-pao-fixture",
        "workspace_id": None,
        "workspace_path": "/private/scratch",
        "title": "验收",
        "project_id": "dolphin",
        "selection": {"model": "model", "provider": "provider", "reasoning": "high"},
        "follow_default_reasoning": False,
        "permission": "read-only",
        "reported_usage": {},
    }
    prompt = [{"content": "测试配置"}, {"content": "测试消息"}]
    assert dsh_agent.native_turn(config, "request", prompt, lambda: True) == ("回复", 3)
    turn_result.assert_called_once_with(
        events, "request", None, config["reported_usage"]
    )
    assert ensure.call_args.kwargs["permission"] == "read-only"
    assert ensure.call_args.kwargs["directory"] == "/private/scratch"
    desktop.close_session(config)
    assert [call.args[0] for call in mock_call.call_args_list] == [
        "session/prompt",
        "session/events",
        "session/archive",
    ]
    assert mock_call.call_args_list[-1].args[1] == {
        "sessionId": config["session_id"],
        "workspacePath": config["workspace_path"],
    }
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
    route = "agent-runtime/adapters/dsh-desktop/plugins"
    downloader = Mock(return_value={"sha": "a" * 40})
    monkeypatch.setattr(plugins, "download", downloader)
    response = command(
        client,
        route + "/sources",
        {"url": "https://github.com@other.test/owner/bundle"},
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
    response = command(
        client, route + "/sources", {"url": "https://github.com/pao/fixture"}
    )
    assert response.status_code == 201, response.text
    source = response.json()
    assert [(item["name"], item["version"]) for item in source["entries"]] == [
        ("@pao/fixture", "1.2.3")
    ]
    assert downloader.call_args.args[0].endswith("/" + "a" * 40 + "/plugin-index.json")
    native = Mock(return_value={"application": "applied"})
    monkeypatch.setattr(dsh_agent, "rpc", native)
    body = {"source_id": source["id"], "name": "@pao/fixture", "version": "1.2.3"}
    assert command(client, route + "/bundles/install", body).status_code == 200
    path, args = native.call_args.args
    assert path == "pluginManager/installBundle"
    assert args["spec"].endswith("#" + "b" * 40)
    assert args["options"]["enabled"] is False
    assert (
        command(
            client,
            route + "/bundles/manage",
            {"name": "@pao/fixture", "action": "enable"},
        ).status_code
        == 422
    )
    assert native.call_count == 1
    assert (
        command(
            client,
            route + "/bundles/manage",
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
            route + "/bundles/manage",
            {"name": "@pao/fixture", "action": "remove", "confirm": True},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/" + route + "/bundles").json() == []
