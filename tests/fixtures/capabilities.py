"""Synthetic Skill inputs and project capability grants."""

from apps.api import capabilities
from tests.fixtures.http import call


def post(client, path, body, *, status=201, key=None):
    return call(client, "POST", path, body, status=status, key=key)


def current_version(capability_id):
    return max(
        version for ident, version in capabilities.CATALOG if ident == capability_id
    )


def grant(client, bot_id, project, capability_id):
    return post(
        client,
        f"bots/{bot_id}/capability-bindings",
        {
            "project_id": project,
            "capability_id": capability_id,
            "version": current_version(capability_id),
            "actions": ["execute"],
            "reason": "合成项目授权",
        },
    )


def skill_body():
    def shape(name):
        return {
            "type": "object",
            "properties": {name: {"type": "integer"}},
            "required": [name],
            "additionalProperties": False,
        }

    return {
        "kind": "skill",
        "applicability": ["含数字字段的记录"],
        "limitations": ["本地"],
        "preconditions": [],
        "steps": ["选取数值"],
        "stop_conditions": ["不匹配则结束"],
        "error_handling": "返回结构错误",
        "risk": "R0",
        "tools": ["builtin.select_fields"],
        "dependencies": "builtin.select_fields@1",
        "projection": {"value": "n"},
        "input_schema": shape("n"),
        "output_schema": shape("value"),
        "tests": [
            {"name": "成功", "input": {"n": 2}, "expected": {"value": 2}},
            {"name": "非法字段", "input": {"n": "x"}, "expected": None},
        ],
    }
