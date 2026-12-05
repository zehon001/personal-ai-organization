"""Build ordinary integration fixtures on the current empty baseline."""

from uuid import uuid4, uuid5

from apps.api import agent_runtime_bindings as bindings
from apps.api import bot_studio, capabilities, db, projects, runtime_registry
from apps.api.bootstrap import initialize
from apps.api.profile_schema import BotProfile
from apps.extensions import router as _assembly  # noqa: F401

PROJECTS = (
    ("atlas", "北岸手册"),
    ("field-notes", "现场笔记"),
    ("documents", "独立文档"),
)
MEMBERS = (
    (
        "personal-assistant",
        "Personal Assistant",
        "hybrid",
        ("atlas", "documents", "field-notes"),
    ),
    ("evidence-reviewer", "证据审核 Bot", "model_runtime", ("atlas",)),
    ("document-editor", "文档整理 Bot", "model_runtime", ("atlas",)),
    (
        "knowledge-member",
        "项目问答 Bot",
        "deterministic_service",
        ("atlas", "field-notes"),
    ),
)


def seed_organization(
    *,
    project_specs=PROJECTS,
    member_specs=MEMBERS,
    dsh_profile_id="f" * 32,
    controlled=False,
):
    initialize()
    with db.command() as conn:
        for project, title in project_specs:
            projects.create(conn, title, ident=project)
        instance = runtime_registry.create_instance(
            conn,
            runtime_registry.RegisterInstance(
                agent_type_id=runtime_registry.TURN_TYPE
                if controlled
                else runtime_registry.DSH_TYPE,
                instance_key=runtime_registry.TURN_INSTANCE_KEY
                if controlled
                else "dsh-desktop",
                display_name="受控逐轮验收实例" if controlled else "本机 DSH Desktop",
            ),
            dsh_profile_id=None if controlled else dsh_profile_id,
        )
        for slug, title, mode, scopes in member_specs:
            bot_id = uuid5(db.OWNER, slug)
            bot = conn.execute(
                """INSERT INTO bots(id,slug,display_name,description,lifecycle)
                   VALUES(%s,%s,%s,'','active') RETURNING *""",
                (bot_id, slug, title),
            ).fetchone()
            profile = BotProfile.model_validate(
                {
                    "role_card": {
                        "identity": {"display_name": title},
                        "active_card_id": "default",
                        "cards": [
                            {
                                "id": "default",
                                "name": "默认角色卡",
                                "lead": "整理授权资料并标明来源",
                            }
                        ],
                    },
                    "behavior_norms": {
                        "sections": [
                            {
                                "id": "quality_standards",
                                "title": "工作质量标准",
                                "text": "引用授权证据",
                            }
                        ],
                    },
                    "organization_context": {
                        "response_mode": mode,
                        "context_sections": ["recent_messages"],
                    },
                    "organization_permissions": {"project_allowlist": list(scopes)},
                }
            )
            bot_studio.append_version(conn, bot, profile, "合成验收配置")
            for project in scopes:
                projects.member(
                    project,
                    bot_id,
                    projects.MemberChange(
                        enabled=True, expected_revision=0, reason="合成验收授权"
                    ),
                    conn,
                    uuid4().hex,
                )

            if mode != "deterministic_service":
                body = bindings.CreateBinding(
                    runtime_instance_id=instance.id,
                    display_name="验收运行绑定",
                    purposes=["chat", "task"] if scopes else ["chat"],
                    allow_organization=True,
                    project_ids=list(scopes),
                    change_reason="合成验收配置",
                    native_configuration={"adapter_config_version": 1},
                )
                binding = bindings.create(conn, bot, instance.id, body)
                bindings.set_preferences(
                    bot_id,
                    bindings.SetPreferences(
                        default_binding_id=binding.id,
                        backup_binding_id=None,
                        expected_revision=0,
                    ),
                    conn,
                    uuid4().hex,
                )
            defaults = {
                "personal-assistant": (
                    ("documents", "document.excerpt", 1),
                    ("atlas", "project.progress", 1),
                ),
                "knowledge-member": (("field-notes", "project.qa.lookup", 2),),
                "document-editor": (("atlas", "document.excerpt", 1),),
            }
            for project, ability, version in defaults.get(slug, ()):
                if project in scopes:
                    grant = capabilities.grant_capability(
                        bot_id,
                        capabilities.Grant(
                            capability_id=ability,
                            version=version,
                            project_id=project,
                            actions=["execute"],
                            reason="合成验收授权",
                        ),
                        conn,
                        uuid4().hex,
                    )
                    tool_id = capabilities.CATALOG[ability, version].tool_id
                    capabilities.grant_tool(
                        bot_id,
                        grant["id"],
                        capabilities.ToolGrant(tool_id=tool_id, reason="合成验收授权"),
                        conn,
                        uuid4().hex,
                    )


if __name__ == "__main__":
    import os

    from apps.api import dsh_bridge

    desktop = os.environ.get("PAO_E2E_A2_MODE") == "desktop"
    controlled = os.environ.get("PAO_E2E_LOCAL") == "1" and not desktop
    seed_organization(
        dsh_profile_id=dsh_bridge.require().instance_id if desktop else "f" * 32,
        controlled=controlled,
    )
    if runtime_registry.turn_based_enabled() and not controlled:
        with db.command() as conn:
            runtime_registry.create_instance(
                conn,
                runtime_registry.RegisterInstance(
                    agent_type_id=runtime_registry.TURN_TYPE,
                    instance_key=runtime_registry.TURN_INSTANCE_KEY,
                    display_name="受控逐轮验收实例",
                ),
            )
