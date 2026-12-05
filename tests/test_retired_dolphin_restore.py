"""Round-trip synthetic 111 backups through the real offline CLIs."""

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from apps.api import db, main
from apps.api.tests.test_transport import process
from scripts.import_history import sha256
from scripts.retired_dolphin import TABLES
from tests.test_a3_configuration import call
from tests.test_a5_portable_restore import databases, shell

LEGACY = "8272c3d5aa0b7b1794d76f37a21ead202d65da1a"


@pytest.fixture
def pao111():
    checkout = os.environ.get("PAO_TEST_111_CHECKOUT")
    if not checkout:
        pytest.skip("通过 PAO_TEST_111_CHECKOUT 指定独立的 111 checkout")
    assert (
        subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=checkout, text=True
        ).strip()
        == LEGACY
    )
    return checkout


def snapshot(table, ident):
    query = sql.SQL("SELECT to_jsonb(t) AS row FROM {} t WHERE id=%s").format(
        sql.Identifier(table)
    )
    with db.transaction() as conn:
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        return conn.execute(query, (ident,)).fetchone()["row"]


def task_evidence(task_id):
    with db.transaction() as conn:
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        return conn.execute(
            "SELECT to_jsonb(e) AS row FROM run_evidence e WHERE task_id=%s ORDER BY id",
            (task_id,),
        ).fetchall()


@contextmanager
def historical_backup(pao111, tmp_path, monkeypatch, scenario, missing=()):
    monkeypatch.delenv("PGOPTIONS", raising=False)
    tmp_path = tmp_path.resolve()
    source_root, restored = (tmp_path / part for part in ("original", "restored"))
    fixture = Path(__file__).with_name("fixtures") / "recovery_111.py"
    with databases() as ((_, source), (target_name, target)):
        monkeypatch.setenv("PAO_DATABASE_URL", source)
        monkeypatch.setenv("PAO_WORKSPACE_ROOT", str(source_root))
        monkeypatch.setenv("PAO_AVATAR_ROOT", str(source_root))
        seeded = subprocess.run(
            [sys.executable, "-", scenario, str(tmp_path / "synthetic-report.json")],
            cwd=pao111,
            input=fixture.read_text(),
            text=True,
            capture_output=True,
            check=False,
        )
        assert seeded.returncode == 0, seeded.stderr
        data = json.loads(seeded.stdout)
        if missing:
            with db.command() as conn:
                conn.execute(
                    sql.SQL("DROP TABLE {} CASCADE").format(
                        sql.SQL(", ").join(map(sql.Identifier, missing))
                    )
                )
        if scenario == "scheduled":
            data["original"] = {
                "capability_bindings": snapshot(
                    "capability_bindings", data["binding"]["id"]
                ),
                "capability_tool_grants": snapshot(
                    "capability_tool_grants", data["tool"]["id"]
                ),
                "automations": snapshot("automations", data["rules"][0]),
            }
            data["run"] = snapshot(
                "automation_runs", data["history"][data["rules"][0]]["id"]
            )
            data["run_evidence"] = task_evidence(data["run"]["task_id"])
            assert data["run_evidence"]
            with db.transaction() as conn:
                rows = conn.execute(
                    "SELECT DISTINCT event_id FROM event_outbox WHERE event_type LIKE 'automation.run.%%' "
                    "AND aggregate_id=(SELECT id FROM automation_runs WHERE automation_id=%s)",
                    (data["rules"][0],),
                )
                data["events"] = {r["event_id"] for r in rows}
                assert data["events"]
        archive, bundle = tmp_path / "organization.dump", tmp_path / "workspace.tar.gz"
        shell(
            "scripts.backup",
            "--output",
            archive,
            "--workspace-output",
            bundle,
            cwd=pao111,
        )
        sidecar = bundle.with_suffix(bundle.suffix + ".manifest.json")
        monkeypatch.setenv("PAO_DATABASE_URL", target)
        monkeypatch.setenv("PAO_WORKSPACE_ROOT", str(restored))
        monkeypatch.setenv("PAO_AVATAR_ROOT", str(restored))
        args = [
            "--backup",
            archive,
            "--backup-sha256",
            sha256(archive),
            "--workspace-archive",
            bundle,
            "--workspace-archive-sha256",
            sha256(bundle),
            "--workspace-manifest",
            sidecar,
            "--manifest-sha256",
            sha256(sidecar),
            "--target-database",
            target_name,
            "--workspace-root",
            restored,
        ]
        yield data, args


def test_never_installed_state_and_old_qa_history_round_trip(
    pao111, tmp_path, monkeypatch
):
    with historical_backup(pao111, tmp_path, monkeypatch, "disabled") as (old, args):
        result = shell("scripts.import_history", *args)
        assert result["source_revision"] == 111 and "retired_export" not in result
        assert result["retired_changes"] == {"domain_extension_states": 1}
        with db.transaction() as conn:
            assert not conn.execute("SELECT 1 FROM domain_extension_states").fetchone()
            original = conn.execute(
                "SELECT original FROM offline_import_facts WHERE import_id=%s AND fact_type='domain_extension_states'",
                (result["import_id"],),
            ).fetchone()["original"]
            assert original == old["state"] and not original["enabled"]
            assert conn.execute(
                "SELECT 1 FROM event_outbox WHERE event_type='extension.updated' AND payload=%s::jsonb",
                (json.dumps({"extension_id": "dolphin-data", "enabled": False}),),
            ).fetchone()
            call_id = old["receipt"]["id"]
            persisted = conn.execute(
                "SELECT input, input_digest FROM capability_invocations WHERE id=%s",
                (call_id,),
            ).fetchone()
            assert persisted == {
                "input": old["input"],
                "input_digest": old["receipt"]["input_digest"],
            }
        with TestClient(
            main.app, base_url="http://localhost", client=("127.0.0.1", 9100)
        ) as api:
            assert (
                call(api, "GET", f"bots/{old['bot']}")["display_name"] == "合成恢复成员"
            )
            assert call(api, "GET", old["messages"]) == old["history"]
            assert (
                call(api, "GET", f"capability-invocations/{call_id}") == old["receipt"]
            )
            approval = old["approval"]
            assert call(api, "GET", f"approvals/{approval['id']}") == approval
            for ability, manifest in old["manifests"].items():
                assert (
                    call(api, "GET", f"capabilities/{ability}/versions/1") == manifest
                )

            ability = "project.qa.lookup"
            values = {**old["input"], "target_version": old["input"]["sdk_version"]}
            del values["sdk_version"]
            invocation = {
                "capability_id": ability,
                "version": 2,
                "project_id": old["project"],
                "input": values,
            }
            binding = old["binding"]
            call(
                api,
                "POST",
                "capability-invocations",
                {**invocation, "binding_id": binding["id"]},
                status=409,
            )
            body = {
                "capability_id": ability,
                "version": 2,
                "project_id": old["project"],
                "actions": ["execute"],
                "reason": "显式授予新版本",
            }
            base = f"bots/{old['bot']}/capability-bindings"
            call(api, "POST", base, body, status=409)
            assert call(api, "GET", base)[0]["version"] == 1
            call(api, "POST", f"{base}/{binding['id']}/revoke", {"reason": "撤销 v1"})
            new = call(api, "POST", base, body, status=201)
            assert new["id"] != binding["id"] and new["version"] == 2
            current = call(
                api,
                "POST",
                "capability-invocations",
                {**invocation, "binding_id": new["id"]},
                status=201,
            )
            assert current["result"]["data"]["answer"] == "已核对旧项目资料"
            assert (
                call(api, "GET", f"capability-invocations/{call_id}") == old["receipt"]
            )


@pytest.mark.parametrize(
    ("missing", "message"),
    [
        (sorted(TABLES), "安装回执存在，但缺少业务表"),
        (["pilot_reports"], "备份结构不完整"),
    ],
    ids=["receipt-without-tables", "partial-tables"],
)
def test_rejects_incomplete_111_installation(
    pao111, tmp_path, monkeypatch, missing, message
):
    with historical_backup(pao111, tmp_path, monkeypatch, "installed", missing) as (
        _,
        args,
    ):
        result = subprocess.run(
            [sys.executable, "-m", "scripts.import_history", *map(str, args)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0 and message in result.stderr, result.stderr
        with db.transaction() as conn:
            assert not conn.execute(
                "SELECT 1 FROM pg_tables WHERE schemaname='public'"
            ).fetchone()
        assert not (tmp_path / "restored").exists()


def test_retired_schedule_stays_quiet_while_normal_rule_runs(
    pao111, tmp_path, monkeypatch
):
    with historical_backup(pao111, tmp_path, monkeypatch, "scheduled") as (old, args):
        output = tmp_path / "retired.json"
        result = shell("scripts.import_history", *args, "--retired-output", output)
        assert result["retired_export"]["tables"]["pilot_reports"] == 1
        assert result["retired_changes"] == {
            "domain_extension_states": 1,
            "capability_bindings": 1,
            "capability_tool_grants": 1,
            "automations": 1,
        }
        retired, normal = old["rules"]
        with db.transaction() as conn:
            facts = conn.execute(
                "SELECT fact_type,source_key,original FROM offline_import_facts WHERE import_id=%s",
                (result["import_id"],),
            ).fetchall()
            for table, original in old["original"].items():
                assert {
                    "fact_type": table,
                    "source_key": original["id"],
                    "original": original,
                } in facts
        assert snapshot("capability_bindings", old["binding"]["id"])["revoked_at"]
        assert snapshot("capability_tool_grants", old["tool"]["id"])["revoked_at"]
        assert not snapshot("automations", retired)["enabled"]
        assert snapshot("automations", normal)["enabled"]

        with TestClient(
            main.app, base_url="http://localhost", client=("127.0.0.1", 9100)
        ) as api:
            with process(["apps.api.worker"]) as active:
                deadline = monotonic() + 12
                while True:
                    assert active.poll() is None
                    records = call(api, "GET", f"automations/{normal}/runs")
                    if (
                        len(records) == 2
                        and call(api, "GET", f"tasks/{records[0]['task_id']}")["status"]
                        == "completed"
                    ):
                        break
                    assert monotonic() < deadline, records
                    sleep(0.1)
            assert call(api, "GET", f"automations/{retired}/runs") == [
                old["history"][retired]
            ]
            assert snapshot("automation_runs", old["run"]["id"]) == old["run"]
            assert task_evidence(old["run"]["task_id"]) == old["run_evidence"]
            receipt, approval = old["receipt"], old["approval"]
            assert (
                call(api, "GET", f"capability-invocations/{receipt['id']}") == receipt
            )
            assert call(api, "GET", f"approvals/{approval['id']}") == approval
        with db.transaction() as conn:
            events = conn.execute(
                """SELECT e.event_id FROM event_outbox e JOIN automation_runs r ON r.id=e.aggregate_id
                   WHERE e.event_type LIKE 'automation.run.%%' AND r.automation_id=%s""",
                (retired,),
            )
            assert {row["event_id"] for row in events} == old["events"]
