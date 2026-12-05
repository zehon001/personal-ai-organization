import pytest

from apps.api import chat_prompt
from apps.api.profile_schema import BotProfile


@pytest.fixture
def profile():
    return BotProfile.model_validate(
        {
            "role_card": {
                "identity": {"display_name": "验收员"},
                "active_card_id": "active",
                "cards": [
                    {"id": "active", "lead": "核对验收记录。"},
                    {"id": "alternate", "lead": "备用角色正文。"},
                ],
            },
            "behavior_norms": {
                "sections": [
                    {
                        "id": "evidence",
                        "title": "核验依据",
                        "text": "用 zh-CN 记录证据。",
                    }
                ],
            },
            "organization_context": {"context_sections": []},
        }
    )


def test_required_profile_matches_local_text_and_dsh_with_no_optional_sections(profile):
    local = chat_prompt.prompt(profile, "本轮问题")
    local_profile = local[0]["content"].split("\n## 本机文本运行限制")[0]
    markdown = chat_prompt.agents_markdown(profile)
    dsh_profile = markdown.split("\n", 1)[1].split("\n## PAO 执行边界")[0]
    assert local_profile == dsh_profile
    assert "## 角色卡\n核对验收记录。" in local_profile
    assert "## 行为规范\n### 核验依据\n用 zh-CN 记录证据。" in local_profile
    assert "备用角色正文" not in local_profile
    assert chat_prompt.native_session_prompt(profile, "本轮问题") == [local[-1]]
    assert local[-1] == {"role": "user", "content": "本轮问题"}


@pytest.mark.parametrize(
    "sections",
    [[], ["project_context", "recent_messages", "knowledge"], ["memory", "skills"]],
)
def test_optional_context_sections_filter_runtime_inputs(profile, sections):
    profile.organization_context.context_sections = sections
    project = "fixture-project"
    history = {"role": "assistant", "content": "建会话后的历史。"}
    project_context = {"id": project, "title": "已授权项目名称"}
    refs = {
        "memory_refs": ["memory-fixture"],
        "knowledge_refs": ["knowledge-fixture"],
        "skill_version_ids": ["skills-fixture"],
    }
    local = chat_prompt.prompt(
        profile,
        "本轮问题",
        project=project,
        project_context=project_context,
        history=[history],
    )
    native = chat_prompt.native_session_prompt(
        profile, "本轮问题", project=project, authorized_refs=refs
    )
    assert (history in local) == ("recent_messages" in sections)
    assert history not in native
    show_project = "project_context" in sections
    assert ("标识：fixture-project" in local[0]["content"]) == show_project
    assert ("已授权项目名称" in local[0]["content"]) == show_project
    native_system = native[0]["content"] if native[0]["role"] == "system" else ""
    assert ("标识：fixture-project" in native_system) == show_project
    for section in ("memory", "knowledge", "skills"):
        assert (f"{section}-fixture" in native_system) == (section in sections)
    assert local[-1] == native[-1] == {"role": "user", "content": "本轮问题"}


def test_required_scope_can_accompany_a_turn_without_optional_project_details(profile):
    local = chat_prompt.system_message(
        profile, "fixture-project", {"title": "已授权项目名称"}, include_project=True
    )["content"]
    native = chat_prompt.native_session_prompt(
        profile, "本轮问题", project="fixture-project", include_project=True
    )[0]["content"]
    assert "标识：fixture-project" in local and "标识：fixture-project" in native
    assert "已授权项目名称" not in local


@pytest.mark.parametrize(
    ("instruction", "appendix", "expects_system", "expects_appendix"),
    [
        (" 核对验收记录。\n", "用 {{language}} 记录证据。", False, False),
        ("用 {{ language }} 记录证据。", "核对验收记录。", False, False),
        ("补充证据编号。", "补充证据编号。", True, False),
        ("补充证据编号。", "说明复核时间。", True, True),
    ],
)
def test_supplements_deduplicate_rendered_profile_bodies(
    profile, instruction, appendix, expects_system, expects_appendix
):
    profile.organization_context.system_instruction = instruction
    profile.organization_context.custom_prompt_appendix = appendix
    for rendered in (
        chat_prompt.system_message(profile)["content"],
        chat_prompt.agents_markdown(profile),
    ):
        assert rendered.count("核对验收记录。") == 1
        assert rendered.count("用 zh-CN 记录证据。") == 1
        assert ("## 系统指令" in rendered) == expects_system
        assert ("## 补充指令" in rendered) == expects_appendix
        if expects_system:
            assert "## 系统指令\n" + instruction in rendered
        if expects_appendix:
            assert "## 补充指令\n" + appendix in rendered
    assert chat_prompt.native_session_prompt(profile, "本轮问题") == [
        {"role": "user", "content": "本轮问题"}
    ]
