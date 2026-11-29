"""Native file receipts are validated and are never replaced by inline file text."""

from uuid import uuid4

import pytest

from apps.api import dsh_agent


def fixture(monkeypatch, mismatch=False):
    files = [
        {
            "attachmentId": str(uuid4()),
            "name": "input.txt",
            "mimeType": "text/plain",
            "bytes": 24,
            "sha256": str(index) * 64,
            "path": "input/controlled.txt",
        }
        for index in (1, 2)
    ]
    calls = []

    def call(method, body):
        calls.append((method, body))
        if method == "session/attachmentCapabilities":
            return {
                "version": 1,
                "native_files": True,
                "scoped_attachment_read": True,
                "native_handle_paths": True,
            }
        if method == "session/prepareAttachments":
            return {
                "version": 1,
                "files": [
                    {
                        **item,
                        "receiptId": "receipt-" + item["attachmentId"],
                        "sha256": "0" * 64 if mismatch else item["sha256"],
                    }
                    for item in reversed(files)
                ],
            }
        if method == "session/prompt":
            return {"accepted": True}
        assert method == "session/events"
        return {"records": []}

    monkeypatch.setattr(dsh_agent, "call", call)
    monkeypatch.setattr(dsh_agent, "verify_scope", lambda *_, **__: "read-only")
    monkeypatch.setattr(dsh_agent, "turn_result", lambda *args: ("已读取", 3))
    config = {
        "managed": True,
        "session_id": "session-pao-test",
        "workspace_id": "workspace-test",
        "workspace_path": "/private/session-test",
        "message_id": str(uuid4()),
        "selection": {"provider": "fixture", "model": "fixture"},
        "permission": "read-only",
    }
    return (
        config,
        [{"role": "user", "content": "按需读取本轮文件。", "attachment_files": files}],
        calls,
    )


def test_native_receipts_match_by_attachment_id_instead_of_response_order(monkeypatch):
    config, prompt, calls = fixture(monkeypatch)
    assert dsh_agent.native_turn(config, "request-1", prompt, lambda: True) == (
        "已读取",
        3,
    )
    payload = next(body for method, body in calls if method == "session/prompt")
    assert payload["content"][0] == {"type": "text", "text": "按需读取本轮文件。"}
    assert payload["content"][1:] == [
        {"type": "file", "receiptId": "receipt-" + item["attachmentId"]}
        for item in prompt[0]["attachment_files"]
    ]


def test_mismatched_native_receipt_never_dispatches_or_inlines_file(monkeypatch):
    config, prompt, calls = fixture(monkeypatch, mismatch=True)
    with pytest.raises(dsh_agent.DSHErr) as error:
        dsh_agent.native_turn(config, "request-1", prompt, lambda: True)
    assert error.value.code == "attachment-mismatch"
    assert all(method != "session/prompt" for method, _ in calls)
