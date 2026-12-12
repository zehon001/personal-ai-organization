"""Current-format SQLite + in-memory adapters. No external accounts or sessions."""

from pathlib import Path

import pytest
from fastapi import HTTPException

from apps.pao import adapters, bots, chat, dispatch, store, worker
from apps.pao.resources import attachments


def selection(agent="desktop", permission="read"):
    return chat.Selection(
        agent=agent,
        identity=f"test-{agent}",
        model="example",
        effort="low",
        permission=permission,
    )


def connections():
    return [
        {
            "id": agent,
            "identity": f"test-{agent}",
            "name": agent,
            "available": True,
            "detail": "controlled",
            "models": [{"id": "example", "efforts": ["low"]}],
            "permissions": ["read", "workspace"],
            "attachments": ["text"],
            "resume": True,
            "stop": True,
        }
        for agent in ("desktop", "codex")
    ]


class Controlled:
    outcome = "done"

    def __init__(self):
        self.sent = []
        self.checked = []

    def run(self, request, emit, stopped):
        assert not stopped()
        self.sent.append(request)
        if self.outcome == "undelivered":
            emit({"kind": "undelivered", "text": "未派发"})
            return
        if not request["native"]:
            emit({"kind": "session", "native": "session-" + request["key"]})
        emit({"kind": "written"})
        if self.outcome == "unknown":
            emit({"kind": "unknown", "text": "回执中断"})
            return
        emit({"kind": "accepted", "turn": "turn-" + request["key"]})
        if self.outcome == "done":
            emit({"kind": "delta", "text": "答"})
            emit({"kind": "usage", "used": 20, "total": 500})
            emit({"kind": "done", "text": "答复 " + request["agent"]})
        else:
            emit({"kind": self.outcome, "text": "处理失败"})

    def verify(self, request, emit):
        self.checked.append(request)
        emit({"kind": "accepted", "turn": "turn-" + request["key"]})
        emit({"kind": "done", "text": "已找回"})

    def execute(self, outcome="done"):
        self.outcome = outcome
        row = worker.claim()
        assert row
        worker.execute(row)
        return chat.detail(row["id"])


@pytest.fixture
def host(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    monkeypatch.setenv("PAO_LOCATOR", str(base / "configuration" / "locator"))
    monkeypatch.setenv("PAO_DEFAULT_ROOT", str(base / "data"))
    monkeypatch.setenv("PAO_TEST_DATA_ROOT", str(base / "data"))
    monkeypatch.setenv("PAO_TEST_WORKSPACE_ROOT", str(base / "data/workspaces"))
    fake = Controlled()
    monkeypatch.setattr(adapters, "discover", connections)
    monkeypatch.setattr(adapters, "run", fake.run)
    monkeypatch.setattr(adapters, "verify", fake.verify)
    monkeypatch.setattr(adapters, "archive", lambda _: True)
    try:
        assert not store.initialized()
        store.open_existing()
        assert not store.initialized() and not store.default_root().exists()
        store.initialize(str(store.default_root()))
        yield fake
    finally:
        store.close()


def create():
    proposal = bots.Creation(key="create", slug="example", name="审阅")
    item = bots.create(proposal)
    assert bots.create(proposal)["id"] == item["id"]
    assert item["version"] == 0 and not item["published"] and not item["current"]
    return item


def publish(item, intro="角色开场"):
    profile = bots.Profile(**item["draft"])
    profile.cards[0].lead = intro
    profile.cards[0].sections = [bots.Section(id="one", title="边界", text="限定职责")]
    profile.norms.lead = "行为前言"
    profile.norms.sections = [bots.Section(id="two", title="风格", text="简洁")]
    bid = item["id"]
    saved = bots.save(
        bid, bots.Change(section="all", revision=item["revision"], profile=profile)
    )
    rev = bots.Revision(revision=saved["revision"])
    assert bots.validate(bid, rev)["validated"]
    return bots.publish(bid, rev)


def draft(scope):
    with store.db() as conn:
        return chat.draft(conn, scope)


def compose(scope, text, target=None, **kwargs):
    target = target or selection()
    item = chat.write_draft(
        chat.Input(
            **scope.model_dump(),
            revision=draft(scope)["revision"],
            text=text,
            selection=target,
            **kwargs,
        )
    )
    return dispatch.Proposal(
        **scope.model_dump(), revision=item["revision"], selection=target
    )


def proposal(data, authorized=False):
    preview = dispatch.preview(data)
    return dispatch.Submit(
        **data.model_dump(),
        key=store.identifier(),
        digest=preview["digest"],
        expires=preview["expires"],
        authorized=authorized,
    )


def send(scope, text, target=None):
    return dispatch.send(proposal(compose(scope, text, target)))


def mainline():
    item = publish(create())
    return chat.Scope(
        bot_id=item["id"],
        conversation_id=chat.new({"bot_id": item["id"], "key": "new"})["id"],
    )


def timeline(scope):
    return chat.timeline(**scope.model_dump())


def test_blank_first_send_publish_and_reload(host):
    item = create()
    bid = item["id"]
    outside = chat.Scope(bot_id=bid)
    assert timeline(outside)["messages"] == []
    with pytest.raises(HTTPException):
        bots.validate(bid, bots.Revision(revision=item["revision"]))
    with pytest.raises(HTTPException):
        chat.new({"bot_id": bid, "key": "blocked"})
    data = compose(outside, "  请检查\n")
    with pytest.raises(HTTPException):
        dispatch.preview(data)
    published = publish(item)
    assert published["version"] == 1
    submit = proposal(data)
    with store.db() as conn:
        assert chat.conversations(conn) == []
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    request = dispatch.send(submit)
    assert dispatch.send(submit) == request
    with pytest.raises(HTTPException):
        dispatch.send(submit.model_copy(update={"digest": "changed"}))
    conversation = chat.Scope(bot_id=bid, conversation_id=request["conversation_id"])
    assert not draft(outside)["text"] and not draft(conversation)["text"]
    assert timeline(conversation)["active"] is None
    result = host.execute()
    assert result["state"] == "done" and result["accepted"] and result["written"]
    assert result["prompt"] == host.sent[0]["prompt"]
    assert result["prompt"] == "  请检查\n"
    assert result["sources"] == [{"label": "当前问题", "text": "  请检查\n"}]
    role = result["instructions"]
    assert role["channel"] == "AGENTS.md"
    path = Path(host.sent[0]["workspace"]) / "AGENTS.md"
    assert path.read_text() == role["text"]
    assert path.stat().st_mode & 0o777 == 0o400
    assert "【边界】\n限定职责" in role["text"]
    assert "## 风格\n简洁" in role["text"]
    assert "请检查" not in role["text"]
    assert dispatch.send(submit) == request and worker.claim() is None
    store.close()
    store.open_existing()
    assert chat.detail(request["id"]) == result
    saved = timeline(conversation)
    assert saved["usage"] == {"used": 20, "total": 500}
    assert [m["content"] for m in saved["messages"]] == ["  请检查\n", "答复 desktop"]
    assert saved["active"] == selection().model_dump()
    publish(published, "新版开场")
    send(conversation, "下一轮")
    second = host.execute()
    assert second["resume"] and second["native"] == result["native"]
    assert host.sent[-1]["previous_key"] == request["id"]
    assert host.sent[-1]["prompt"] == "下一轮"
    assert second["version"] == 1
    send(outside, "新对话")
    fresh = host.execute()
    assert fresh["version"] == 2 and "新版开场" in fresh["instructions"]["text"]
    assert fresh["prompt"] == "新对话"
    assert path.read_text() == role["text"] == second["instructions"]["text"]
    assert Path(host.sent[-1]["workspace"]) != path.parent
    assert (Path(host.sent[-1]["workspace"]) / "AGENTS.md").read_text() == fresh[
        "instructions"
    ]["text"]
    assert fresh["native"] != result["native"]
    assert Path(fresh["workspace"]).parent == store.root() / "workspaces"


def test_thread_and_switches_are_independent(host):
    main = mainline()
    send(main, "主线问题")
    first = host.execute()
    root, reply = timeline(main)["messages"]
    a = main.model_copy(update={"root_id": root["id"]})
    b = main.model_copy(update={"root_id": reply["id"]})
    compose(b, "B 草稿", selection("codex"))
    send(main, "根消息之后")
    host.execute()
    send(a, "A 的私有信息", selection("codex"))
    thread = host.execute()
    assert "主线问题" in thread["prompt"] and "根消息之后" not in thread["prompt"]
    assert "B 草稿" not in thread["prompt"]
    assert draft(b)["text"] == "B 草稿" and timeline(b)["messages"] == []
    assert timeline(main)["active"]["agent"] == "desktop"
    assert timeline(a)["active"]["agent"] == "codex"
    switched = send(main, "切换", selection("codex"))
    assert chat.detail(switched["id"])["switching"]
    assert timeline(main)["active"]["agent"] == "desktop"
    result = host.execute()
    assert "A 的私有信息" not in result["prompt"]
    assert result["native"] != thread["native"]
    send(main, "回切")
    returned = host.execute()
    assert not returned["resume"] and returned["native"] != first["native"]
    assert "答复 codex" in returned["prompt"]
    assert "A 的私有信息" not in returned["prompt"]
    assert chat.search(main.bot_id, "A 的私有信息")[0]["root_id"] == a.root_id
    with pytest.raises(HTTPException):
        compose(main, "跨范围引用", quote=timeline(a)["messages"][0]["id"])
    assert timeline(a)["active"]["agent"] == "codex"


def test_unknown_freezes_then_recovers_without_a_second_dispatch(host):
    s = mainline()
    send(s, "原问题")
    host.execute()
    second = send(s, "待核验", selection("codex"))
    lost = host.execute("unknown")
    assert lost["written"] and not lost["accepted"] and lost["state"] == "unknown"
    assert timeline(s)["active"]["agent"] == "desktop"
    manual = compose(s, "未发下一轮", selection("codex"))
    with pytest.raises(HTTPException):
        dispatch.preview(manual)
    impact = chat.removal(s.model_dump())
    assert impact["busy"]
    with pytest.raises(HTTPException):
        chat.removal(s.model_dump() | {"confirm": impact["digest"]})
    dispatch.control(second["id"], "verify")
    verified = host.execute()
    assert verified["state"] == "done" and verified["accepted"]
    assert len(host.sent) == 2 and len(host.checked) == 1
    assert (
        host.checked[0]["native"] == lost["native"]
        and host.checked[0]["key"] == second["id"]
    )
    assert timeline(s)["active"]["agent"] == "codex"
    assert timeline(s)["messages"][-1]["content"] == "已找回"
    assert draft(s)["text"] == "未发下一轮"
    assert dispatch.preview(manual)["resume"]


def test_retry_preserves_message_and_prior_attempt(host):
    s = mainline()
    send(s, "已接受")
    host.execute()
    target = selection("codex")
    failed = send(s, "未送达", target)
    result = host.execute("undelivered")
    assert result["state"] == "undelivered" and not result["written"]
    assert timeline(s)["active"]["agent"] == "desktop"
    before = [m["id"] for m in timeline(s)["messages"]]
    retry = dispatch.Proposal(
        **s.model_dump(),
        revision=draft(s)["revision"],
        selection=target,
        retry=failed["id"],
    )
    sent = dispatch.send(proposal(retry))
    attempt = host.execute("failed")
    assert (
        attempt["attempt"] == 2 and attempt["state"] == "failed" and attempt["accepted"]
    )
    assert attempt["attempts"] == [failed["id"], sent["id"]]
    assert result["prompt"] == attempt["prompt"]
    assert chat.detail(failed["id"])["state"] == "undelivered"
    assert [m["id"] for m in timeline(s)["messages"]] == before
    assert timeline(s)["active"]["agent"] == "codex"
    with pytest.raises(HTTPException):
        dispatch.preview(
            retry.model_copy(
                update={"retry": sent["id"], "revision": draft(s)["revision"]}
            )
        )


def test_permissions_preview_and_disconnect_protect_draft(host, monkeypatch):
    s = mainline()
    data = compose(s, "需要授权", selection(permission="workspace"))
    submit = proposal(data)
    with pytest.raises(HTTPException):
        dispatch.send(submit)
    with pytest.raises(HTTPException):
        dispatch.send(submit.model_copy(update={"authorized": True, "digest": "stale"}))
    monkeypatch.setattr(adapters, "discover", list)
    with pytest.raises(HTTPException):
        dispatch.send(submit.model_copy(update={"authorized": True}))
    assert draft(s)["text"] == "需要授权" and not host.sent
    assert timeline(s)["messages"] == []
    monkeypatch.setattr(adapters, "discover", connections)
    assert worker.claim() is None
    dispatch.send(submit.model_copy(update={"authorized": True}))
    assert host.execute()["accepted"]


def test_stop_and_old_worker_are_fenced(host):
    s = mainline()
    first = send(s, "即将取消")
    dispatch.control(first["id"], "stop")
    assert host.execute()["state"] == "stopped" and not host.sent
    request = send(s, "崩溃后核验")
    row = worker.claim()
    assert row["id"] == request["id"]
    worker.record(row["id"], row["epoch"], {"kind": "session", "native": "native"})
    worker.record(row["id"], row["epoch"], {"kind": "written"})
    worker.reclaim()
    assert chat.detail(request["id"])["state"] == "unknown"
    with pytest.raises(HTTPException):
        worker.record(row["id"], row["epoch"], {"kind": "accepted", "turn": "late"})
    assert worker.claim() is None
    dispatch.control(request["id"], "verify")
    assert host.execute()["state"] == "done" and not host.sent


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("note.TXT", b"suffix"),
        ("a" * 117 + ".txt", b"overlong"),
        ("notes.txt", b"invalid\x01control"),
        ("notes.md", b"x" * 65537),
    ],
)
def test_desktop_rejects_invalid_attachment_before_first_send(host, name, data):
    bid = publish(create())["id"]
    scope = chat.Scope(bot_id=bid)
    with store.db(True) as conn:
        item = attachments.upload(conn, bid, "", name, data, "text/plain")
    proposal_data = compose(scope, "保留我的内容", files=[item["id"]])
    with pytest.raises(HTTPException):
        dispatch.preview(proposal_data)
    assert draft(scope)["files"][0]["id"] == item["id"]
    with store.db() as conn:
        assert not chat.conversations(conn)
    assert not host.sent


def test_approved_desktop_markdown_and_unmanaged_directory(host):
    bid = publish(create())["id"]
    scope = chat.Scope(bot_id=bid)
    with store.db(True) as conn:
        item = attachments.upload(
            conn, bid, "", "memo.md", b"markdown", "text/markdown"
        )
        files = attachments.files(conn, bid, [item["id"]])
    with pytest.raises(HTTPException):
        dispatch.check_files(files, connections()[0], managed=False)
    request = dispatch.send(proposal(compose(scope, "", files=[item["id"]])))
    result = host.execute()
    assert (
        result["state"] == "done" and result["files"][0]["sha256"] == files[0]["sha256"]
    )
    assert host.sent[0]["key"] == request["id"] and host.sent[0]["files"] == files


def test_original_request_under_verification_blocks_shared_workspace(host):
    s = mainline()
    request = send(s, "尚在核验的请求")
    host.execute("unknown")
    dispatch.control(request["id"], "verify")
    original = worker.claim()
    assert original["state"] == "verifying"
    root = timeline(s)["messages"][0]
    thread = s.model_copy(update={"root_id": root["id"]})
    pending = compose(thread, "不能抢占工作区")
    with pytest.raises(HTTPException):
        dispatch.preview(pending)
    worker.execute(original)
    assert dispatch.preview(pending)["prompt"].endswith("不能抢占工作区")


def test_admission_lookup_never_sends_or_replays(host):
    s = chat.Scope(bot_id=publish(create())["id"])
    request = proposal(compose(s, "核对本机接单"))
    assert dispatch.submission_status(request) is None
    assert worker.claim() is None
    result = dispatch.send(request)
    assert dispatch.submission_status(request) == result
    with pytest.raises(HTTPException):
        dispatch.submission_status(request.model_copy(update={"revision": 54321}))
    assert host.execute()["state"] == "done"
    assert dispatch.submission_status(request) == result
    assert worker.claim() is None and len(host.sent) == 1


def _bind_example(bid):
    from apps.pao.resources import inventory
    from apps.pao.resources.package import scan

    source = store.root().parent / "sample-review"
    source.mkdir()
    (source / "SKILL.md").write_text(
        "---\nname: sample-review\ndescription: 仅做合成测试\n---\n只检查示例。"
    )
    with store.db(True) as c:
        inventory.install(c, scan(source))
        return inventory.bind(c, bid, ["sample-review"], [])


def test_instructions_native_discovery_cleanup_and_backup(host, monkeypatch):
    from apps.pao.resources import snapshot

    s = mainline()
    info = compose(s, "你是谁？")
    preview = dispatch.preview(info)
    bot = Path(preview["workspace"])
    cwd = Path(preview["instructions"]["cwd"])
    assert not cwd.exists()
    shared = bot / "AGENTS.md"
    shared.write_text("用户自己的工作约定")
    dispatch.send(proposal(info))
    first = host.execute()
    assert first["prompt"] == "你是谁？"
    original = (cwd / "AGENTS.md").read_bytes()
    assert b".agents" not in original
    _bind_example(s.bot_id)
    next_turn = compose(s, "只问问题")
    second = dispatch.preview(next_turn)
    assert second["switching"] and not second["resume"]
    assert second["instructions"] == preview["instructions"]
    assert "sample-review" not in second["prompt"]
    assert ".agents" not in second["prompt"]
    dispatch.send(proposal(next_turn))
    assert host.execute()["state"] == "done"
    assert (cwd / "AGENTS.md").read_bytes() == original
    target = Path(".agents/skills/sample-review/SKILL.md")
    assert (cwd / target).samefile(bot / target)
    restored = store.root().parent / "recovered"
    snapshot.restore(str(snapshot.backup()), str(restored))
    backup = restored / "workspaces" / bot.name
    assert (backup / cwd.name / target).samefile(backup / target)
    assert not (backup / cwd.name / target).samefile(bot / target)
    assert (backup / cwd.name / "AGENTS.md").read_bytes() == original

    # Conversation removal never tears down the shared release or skill registration.
    plan = chat.removal(s.model_dump())
    assert not plan["files"]["instructions"]
    chat.removal(s.model_dump() | {"confirm": plan["digest"]})
    assert (cwd / target).is_file()
    plan = chat.removal({"bot_id": s.bot_id})
    assert plan["files"]["instructions"] == [str(cwd / "AGENTS.md")]
    assert not chat.removal({"bot_id": s.bot_id, "confirm": plan["digest"]})["issues"]
    assert not cwd.exists() and shared.read_text() == "用户自己的工作约定"
    assert (store.root() / "skills/sample-review/SKILL.md").exists()
    store.close()
    monkeypatch.setenv("PAO_RESTORED_ROOT", str(restored))
    store.open_existing()
    send(s, "从备份继续")
    assert host.execute()["state"] == "done"
    assert host.sent[-1]["workspace"] == str(backup / cwd.name)


def test_only_explicit_non_discovering_reader_gets_a_guide(host, monkeypatch):
    s = mainline()
    _bind_example(s.bot_id)
    catalog = connections()
    catalog.append(
        catalog[0] | {"id": "acp", "identity": "test-acp", "skill_discovery": "guide"}
    )
    monkeypatch.setattr(adapters, "discover", lambda: catalog)
    data = compose(s, "哪个目录？", selection("acp"))
    result = dispatch.preview(data)
    assert ".agents/skills/sample-review/SKILL.md" in result["instructions"]["text"]
    assert result["prompt"] == "哪个目录？"
    catalog[-1]["skill_discovery"] = "native"
    native = dispatch.preview(data)
    assert "sample-review" not in native["instructions"]["text"]
    assert "sample-review" not in native["prompt"]
    assert native["instructions"]["cwd"] != result["instructions"]["cwd"]
    assert not host.sent


def test_changed_instructions_do_not_dispatch_or_get_overwritten(host):
    scope = mainline()
    pending = compose(scope, "待提交")
    approved = proposal(pending)
    cwd = Path(dispatch.preview(pending)["instructions"]["cwd"])
    cwd.mkdir()
    with pytest.raises(HTTPException, match="占用"):
        dispatch.send(approved)
    assert not list(cwd.iterdir()) and draft(scope)["text"] == "待提交"
    cwd.rmdir()
    dispatch.send(approved)
    file = cwd / "AGENTS.md"
    file.chmod(0o600)
    file.write_text("用户调整过的文件")
    result = host.execute()
    assert result["state"] == "undelivered" and not host.sent
    with pytest.raises(HTTPException):
        dispatch.preview(compose(scope, "再问"))
    plan = chat.removal({"bot_id": scope.bot_id})
    assert plan["files"]["retained"]
    chat.removal({"bot_id": scope.bot_id, "confirm": plan["digest"]})
    assert file.read_text() == "用户调整过的文件"


def test_custom_working_directory_is_never_written(host):
    bot = publish(create())
    external = store.root().parent / "external"
    external.mkdir(mode=0o700)
    profile = bots.Profile(**bot["draft"])
    profile.workspace = str(external)
    saved = bots.save(
        bot["id"], bots.Change(section="all", revision=bot["revision"], profile=profile)
    )
    revision = bots.Revision(revision=saved["revision"])
    bots.validate(bot["id"], revision)
    bots.publish(bot["id"], revision)
    scope = chat.Scope(bot_id=bot["id"])
    info = compose(scope, "保留输入")
    with pytest.raises(HTTPException, match="自定义目录"):
        dispatch.preview(info)
    assert not list(external.iterdir())
    user = external / "AGENTS.md"
    user.write_text("用户的说明")
    with pytest.raises(HTTPException):
        dispatch.preview(info)
    assert user.read_text() == "用户的说明"
    assert draft(scope)["text"] == "保留输入"
    send(scope, "切换", selection("codex"))
    result = host.execute()
    assert result["instructions"]["channel"] == "developerInstructions"
    assert result["prompt"] == "切换"
    assert user.read_text() == "用户的说明"


def test_dsh_preparation_failure_keeps_draft_and_no_partial_directory(
    host, monkeypatch
):
    from apps.pao.resources import instructions

    def fail(*args):
        raise OSError("test failure")

    s = chat.Scope(bot_id=publish(create())["id"])
    body = compose(s, "保留原文")
    approved = proposal(body)
    path = Path(dispatch.preview(body)["instructions"]["cwd"])
    with monkeypatch.context() as patch:
        patch.setattr(instructions, "write_new", fail)
        with pytest.raises(HTTPException):
            dispatch.send(approved)
    assert not path.exists()
    assert not list(path.parent.iterdir())
    assert draft(s)["text"] == "保留原文"
    assert not host.sent
    with store.db() as conn:
        assert chat.conversations(conn) == []
    dispatch.send(approved)
    assert host.execute()["state"] == "done"


def test_dsh_skill_link_substitution_blocks_dispatch_and_cleanup(host):
    scope = mainline()
    _bind_example(scope.bot_id)
    request = send(scope, "看看")
    path = Path(chat.detail(request["id"])["instructions"]["cwd"])
    link = path / ".agents/skills"
    other = store.root().parent / "other"
    other.mkdir()
    note = other / "note"
    note.write_text("保留")
    link.unlink()
    link.symlink_to(other, target_is_directory=True)
    assert host.execute()["state"] == "undelivered"
    assert not host.sent
    plan = chat.removal({"bot_id": scope.bot_id})
    assert plan["files"]["retained"]
    chat.removal({"bot_id": scope.bot_id, "confirm": plan["digest"]})
    assert link.readlink() == other and note.read_text() == "保留"
