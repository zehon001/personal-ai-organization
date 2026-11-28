"""Check the published local API against the actual FastAPI routes without connecting to a database."""

import re
import unittest
from pathlib import Path

import yaml
from openapi_spec_validator import validate

from apps.api.main import app

SNAPSHOT = Path(__file__).resolve().parents[2] / "docs/implementation/openapi.yaml"


class OpenAPIContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = yaml.safe_load(SNAPSHOT.read_text())

    def test_current_api_matches_valid_openapi_snapshot(self):
        validate(self.contract)
        self.assertEqual(
            self.contract,
            app.openapi(),
            "Regenerate the OpenAPI snapshot after a transport change.",
        )

    def test_paths_are_bound_and_success_responses_have_payloads(self):
        for path, entry in self.contract["paths"].items():
            for method, operation in entry.items():
                with self.subTest(path=path, method=method):
                    params = operation.get("parameters", [])
                    bound = {
                        p["name"]
                        for p in params
                        if p["in"] == "path" and p.get("required")
                    }
                    self.assertEqual(set(re.findall(r"\{([^}]+)\}", path)), bound)
                    success = [
                        resp
                        for code, resp in operation["responses"].items()
                        if str(code).startswith("2")
                    ]
                    self.assertTrue(success)
                    for resp in success:
                        media = resp.get("content", {})
                        self.assertTrue(
                            media.get("application/json", {}).get("schema")
                            or "text/event-stream" in media
                            or any(
                                (
                                    kind.startswith("image/")
                                    or kind == "application/octet-stream"
                                )
                                and data.get("schema", {}).get("format") == "binary"
                                for kind, data in media.items()
                            )
                        )
