import json
import unittest
from pathlib import Path
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker

SCHEMAS = Path(__file__).resolve().parents[2] / "docs/implementation/schemas"
# Stable synthetic IDs shared by the examples. No reference to real Dolphin data.
IDS = [str(UUID(int=i)) for i in range(1, 18)]


def validator(name):
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def envelope():
    return {
        "task_id": IDS[0],
        "request_id": IDS[1],
        "correlation_id": IDS[2],
        "bot_id": IDS[3],
        "profile_version_id": IDS[4],
        "workspace_id": IDS[5],
        "context_snapshot_id": IDS[6],
        "idempotency_key": "sample:dispatch:1",
        "objective": "汇总获准读取的示例记录",
        "scope": {"project_id": "demo", "domain_ids": []},
        "acceptance_criteria": ["交付含过滤条件的摘要"],
        "input_artifacts": [],
        "allowed_tools": [],
        "denied_actions": ["write"],
        "risk_level": "R0",
        "deadline": "2026-11-28T18:00:00+08:00",
        "budget": {
            "max_tokens": 2000,
            "max_tool_calls": 0,
            "max_runtime_seconds": 30,
            "max_cost": 0,
        },
        "memory_refs": [],
        "knowledge_refs": [],
        "skill_version_ids": [],
        "output_contract": {"type": "object", "required": ["summary"]},
    }


def card():
    return {
        "id": IDS[0],
        "version_id": IDS[1],
        "version": "1.0",
        "title": "样例表格汇总前先核对时间窗口",
        "summary": "相同时间窗口的汇总值才可以直接比较。",
        "problem_context": "两张示例报表使用不同时间范围。",
        "observations": ["更正窗口后结果一致。"],
        "evidence_refs": [IDS[2]],
        "root_cause": {
            "statement": "示例表格记录了不同的查询区间。",
            "certainty": "confirmed",
        },
        "recommended_steps": ["核对原始记录的起止时刻。"],
        "applicability": ["相同数据源、同一时区。"],
        "limitations": ["记录缺失时需补数据。"],
        "risks": [],
        "validation_records": [],
        "source_refs": ["fixture:report-comparison"],
        "contributor_ids": [IDS[3]],
        "maintainer_id": IDS[3],
        "related_skill_version_ids": [],
        "scope": "project",
        "scope_id": "demo",
        "status": "candidate",
    }


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.envelopes = validator("task-envelope")
        cls.cards = validator("experience-card")

    def test_minimal_dispatch_fixes_context_and_limits(self):
        self.envelopes.validate(envelope())
        for field in (
            "profile_version_id",
            "workspace_id",
            "context_snapshot_id",
            "scope",
            "acceptance_criteria",
            "budget",
            "deadline",
            "skill_version_ids",
        ):
            with self.subTest(field=field):
                payload = envelope()
                del payload[field]
                self.assertFalse(self.envelopes.is_valid(payload))

    def test_invalid_budget_identity_or_empty_project(self):
        for field, value in (
            ("budget", dict(envelope()["budget"], max_tool_calls=-1)),
            ("budget", {}),
            ("profile_version_id", "latest"),
            ("deadline", "yesterday"),
            ("acceptance_criteria", ["   "]),
            ("scope", {}),
            ("scope", {"project_id": "", "domain_ids": []}),
            ("risk_level", "R4"),
            ("output_contract", {}),
            ("secret_token", "fixture"),
        ):
            with self.subTest(field=field, value=value):
                self.assertFalse(
                    self.envelopes.is_valid(dict(envelope(), **{field: value}))
                )

    def test_complete_candidate_and_checked_publication(self):
        payload = card()
        self.cards.validate(payload)
        payload.update(
            status="published",
            validation_records=[
                {
                    "kind": "case",
                    "project_id": "demo",
                    "result": "success",
                    "evidence_refs": [IDS[2]],
                    "validated_at": "2026-11-27T14:00:00+08:00",
                }
            ],
        )
        self.cards.validate(payload)
        for field, value in (
            ("evidence_refs", []),
            ("validation_records", []),
            (
                "validation_records",
                [dict(payload["validation_records"][0], result="failed")],
            ),
        ):
            with self.subTest(field=field):
                self.assertFalse(self.cards.is_valid(dict(payload, **{field: value})))

    def test_card_scope_and_evidence_have_owners(self):
        for field, value in (
            ("scope_id", ""),
            ("scope", "private"),
            ("status", "adopted"),
            ("source_refs", []),
            ("root_cause", {}),
            ("contributor_ids", []),
            ("related_skill_version_ids", ["newest"]),
        ):
            with self.subTest(field=field):
                self.assertFalse(self.cards.is_valid(dict(card(), **{field: value})))
        for field in (
            "summary",
            "recommended_steps",
            "observations",
            "applicability",
            "risks",
            "maintainer_id",
        ):
            with self.subTest(missing=field):
                payload = card()
                del payload[field]
                self.assertFalse(self.cards.is_valid(payload))


if __name__ == "__main__":
    unittest.main()
