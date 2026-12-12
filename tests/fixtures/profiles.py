"""Bot drafts, publication, runtime bindings and avatar inputs."""

import io
from uuid import uuid4

from PIL import Image, PngImagePlugin

from tests.fixtures.http import call, command


def make_bot(client, slug="acceptance-bot"):
    return command(
        client,
        "bots",
        {
            "slug": slug,
            "change_reason": "创建验收成员",
            "profile": {
                "role_card": {
                    "identity": {"display_name": "验收成员"},
                    "active_card_id": "default",
                    "cards": [
                        {"id": "default", "name": "验收角色卡", "lead": "验证草稿"}
                    ],
                },
            },
        },
    )


def draft(client, name="A3 合成成员"):
    return call(
        client,
        "POST",
        "bots",
        {
            "slug": "a3-" + uuid4().hex,
            "change_reason": "版本验收",
            "profile": {"role_card": {"identity": {"display_name": name}}},
        },
        status=201,
    )


def create_binding(client, bot, instance, *, permissions=None, projects=()):
    return call(
        client,
        "POST",
        f"bots/{bot['id']}/agent-runtime-bindings",
        {
            "display_name": "预览运行器",
            "runtime_instance_id": instance["id"],
            "purposes": ["chat"],
            "allow_organization": True,
            "project_ids": list(projects),
            "change_reason": "版本验收",
            "native_configuration": permissions or {"adapter_config_version": 1},
        },
        status=201,
    )


def publish_profile(client, path, notes, *, projects=None, response_mode=None):
    initial = call(client, "GET", path + "/draft")
    initial["profile"]["behavior_norms"]["lead"] = notes
    if response_mode is not None:
        initial["profile"]["organization_context"]["response_mode"] = response_mode
    if projects is not None:
        initial["profile"]["organization_permissions"]["project_allowlist"] = projects
        bot_id = path.split("/")[1]
        for project in projects:
            memberships = call(client, "GET", f"projects/{project}/members")
            current = next(
                (row for row in memberships if row["bot_id"] == bot_id), None
            )
            if not current or not current["enabled"]:
                call(
                    client,
                    "PUT",
                    f"projects/{project}/members/{bot_id}",
                    {
                        "enabled": True,
                        "expected_revision": current["revision"] if current else 0,
                        "reason": "隔离验收授权",
                    },
                )
    saved = call(
        client,
        "PUT",
        path + "/draft",
        {
            "expected_revision": initial["revision"],
            "profile": initial["profile"],
        },
    )
    return call(
        client,
        "POST",
        path + "/publish",
        {
            "expected_revision": saved["revision"],
            "change_reason": "合成验收",
        },
    )


def image_bytes(color):
    output = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "metadata is discarded")
    Image.new("RGB", (1024, 512), color).save(output, format="PNG", pnginfo=info)
    return output.getvalue()
