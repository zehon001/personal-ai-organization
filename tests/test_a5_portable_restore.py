"""Exercise the offline CLIs and the ordinary API after removing both source roots."""

import hashlib
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from apps.api import chat_worker, db, main
from apps.api.agent_adapter import desktop
from apps.api.bootstrap import BASELINE
from scripts.restore import sha256
from tests.fixtures.organization import seed_organization
from tests.test_a1_runtime_bindings import get, save
from tests.test_bwc7_files import ready
from tests.test_profile_avatars import image_bytes


@contextmanager
def databases():
    params = conninfo_to_dict(db.dsn())
    host = params.get("host", "")
    assert host in ("", "localhost", "127.0.0.1", "::1") or host.startswith("/")
    names = [f"pao_portability_{uuid4().hex}" for _ in range(2)]
    with psycopg.connect(**{**params, "dbname": "postgres"}, autocommit=True) as admin:
        created = []
        try:
            for name in names:
                admin.execute(
                    sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
                )
                created.append(name)
            yield [
                (name, make_conninfo(**{**params, "dbname": name})) for name in names
            ]
        finally:
            for name in created:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def shell(module, *args, cwd=None):
    command = [sys.executable, "-m", module, *map(str, args)]
    result = subprocess.run(
        command,
        cwd=cwd,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_portable_restore_preserves_artifact_generations_and_all_referenced_avatars(
    monkeypatch, tmp_path, desktop_dsh, desktop_connection
):
    def invoke(config, key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        config["observe"]("accepted")
        return "迁移验收产物 " + key, 4

    monkeypatch.setattr(desktop, "invoke", invoke)
    monkeypatch.delenv("PGOPTIONS", raising=False)
    source_workspace = tmp_path / "source-workspaces"
    source_assets = tmp_path / "source-profile-assets"
    restored_workspace = tmp_path / "restored-workspaces"
    with databases() as ((_, source), (target_name, target)):
        monkeypatch.setenv("PAO_DATABASE_URL", source)
        monkeypatch.setenv("PAO_WORKSPACE_ROOT", str(source_workspace))
        monkeypatch.setenv("PAO_AVATAR_ROOT", str(source_assets))
        seed_organization(dsh_profile_id=desktop_connection.instance_id)
        with TestClient(
            main.app, base_url="http://localhost", client=("127.0.0.1", 9100)
        ) as api:
            base, scope, _ = ready(api)
            bot = base.split("/")[1]
            profile = f"bots/{bot}/profile"
            avatar_url = f"/api/v1/{profile}/avatar"

            def upload(color):
                result = api.post(
                    avatar_url,
                    files={"file": ("avatar.png", image_bytes(color), "image/png")},
                )
                assert result.status_code == 201, result.text
                return result.json()["avatar_asset_id"]

            avatars = [upload(color) for color in ("red", "green", "blue")]
            unreferenced = upload("gold")

            def use_avatar(asset):
                draft = get(api, profile + "/draft")
                draft["profile"]["role_card"]["identity"]["avatar_asset_id"] = asset
                return save(
                    api,
                    profile + "/draft",
                    {
                        "profile": draft["profile"],
                        "expected_revision": draft["revision"],
                    },
                    method="PUT",
                )

            versions = [
                save(
                    api,
                    profile + "/publish",
                    {
                        "expected_revision": use_avatar(asset)["revision"],
                        "change_reason": "合成备份头像",
                    },
                )
                for asset in avatars[:2]
            ]
            draft_before = use_avatar(avatars[2])
            current_before = get(api, profile)
            historical_url = profile + f"?version_id={versions[0]['id']}"
            history_before = get(api, historical_url)
            assert history_before["status"] == "superseded"
            avatar_bytes = {
                asset: api.get(f"{avatar_url}/{asset}").content for asset in avatars
            }

            def make_artifact(generation):
                chat = save(
                    api,
                    "conversations",
                    {
                        "bot_id": bot,
                        "project_id": "atlas",
                        "title": "产物恢复验收",
                    },
                )
                save(
                    api,
                    f"conversations/{chat['id']}/messages",
                    {"text": "生成合成回执"},
                )
                job = chat_worker.claim()
                assert job is not None
                chat_worker.generate(job)
                reply = get(api, f"conversations/{chat['id']}/messages")[-1]
                assert reply["delivery_status"] == "completed"
                assert reply["invocation"]["workspace_bound"]
                artifact = save(
                    api,
                    f"{base}/conversations/{chat['id']}/messages/{reply['id']}/artifact",
                    {**scope, "generation": generation},
                )
                return artifact, reply["content"]["text"].encode()

            first = make_artifact(scope["generation"])
            plan = save(api, base + "/migrations/plan", {})
            operation = f"{base}/migrations/{plan['id']}"
            save(api, operation + "/apply", {})
            second = make_artifact(scope["generation"] + 1)
            save(api, operation + "/rollback", {})
            obsolete = save(api, base + "/migrations/plan", {})
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE workspace_migrations SET state='invalidated' WHERE id=%s",
                    (obsolete["id"],),
                )
                original_sources = conn.execute(
                    "SELECT artifact_id, generation, root_snapshot FROM artifact_sources ORDER BY generation"
                ).fetchall()
                assert len(original_sources) == 2
                assert (
                    original_sources[0]["root_snapshot"]
                    != original_sources[1]["root_snapshot"]
                )
            old = get(api, base)["binding"]
            assert old["generation"] == scope["generation"] + 2
            assert old["absolute_path"] == original_sources[0]["root_snapshot"]

        archive, bundle = tmp_path / "organization.dump", tmp_path / "assets.tar.gz"
        backup = shell(
            "scripts.backup", "--output", archive, "--workspace-output", bundle
        )
        sidecar = bundle.with_suffix(bundle.suffix + ".manifest.json")
        manifest = json.loads(sidecar.read_text())
        assert backup["manifest_sha256"] == sha256(sidecar)
        assert {
            entry["sha256"]
            for name, entry in manifest.items()
            if name.startswith("bot-avatars/")
        } == {item.removeprefix("avatar-") for item in avatars}
        monkeypatch.setenv("PAO_DATABASE_URL", target)
        receipt = shell(
            "scripts.restore",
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
            restored_workspace,
        )
        assert receipt["source_revision"] == BASELINE
        assert receipt["workspace_artifacts_verified"] == 2
        assert receipt["profile_avatars_verified"] == 3

        source_workspace.rename(tmp_path / "source-workspaces-offline")
        source_assets.rename(tmp_path / "source-profile-assets-offline")
        assert not source_workspace.exists() and not source_assets.exists()
        monkeypatch.setenv("PAO_WORKSPACE_ROOT", str(restored_workspace))
        monkeypatch.setenv("PAO_AVATAR_ROOT", str(restored_workspace))
        with TestClient(
            main.app, base_url="http://localhost", client=("127.0.0.1", 9100)
        ) as api:
            restored = get(api, base)["binding"]
            assert restored["generation"] == old["generation"]
            assert not (
                Path(restored["absolute_path"]) / "artifacts" / second[0]["id"]
            ).exists()
            for artifact, content in (first, second):
                path = f"/api/v1/{base}/artifacts/{artifact['id']}"
                args = {"project_id": "atlas"}
                preview = api.get(path + "/preview", params=args)
                assert preview.status_code == 200, preview.text
                downloaded = api.get(path + "/download", params=args)
                assert downloaded.status_code == 200, downloaded.text
                digest = hashlib.sha256(content).hexdigest()
                assert preview.json() == {"text": content.decode(), "sha256": digest}
                assert downloaded.content == content and artifact["sha256"] == digest

            assert get(api, profile) == current_before
            assert get(api, historical_url) == history_before
            assert get(api, profile + "/draft") == draft_before
            for asset, data in avatar_bytes.items():
                downloaded = api.get(f"{avatar_url}/{asset}")
                assert downloaded.status_code == 200
                assert downloaded.content == data
                assert asset == "avatar-" + hashlib.sha256(data).hexdigest()
            assert api.get(f"{avatar_url}/{unreferenced}").status_code == 404

            republish = use_avatar(avatars[1])
            result = save(
                api,
                profile + "/publish",
                {
                    "expected_revision": republish["revision"],
                    "change_reason": "恢复后重新发布",
                },
            )
            assert result["version_number"] == versions[1]["version_number"] + 1
            assert get(api, f"bots/{bot}")["avatar_asset_id"] == avatars[1]
        with db.transaction() as conn:
            assert (
                conn.execute(
                    "SELECT artifact_id, generation, root_snapshot FROM artifact_sources ORDER BY generation"
                ).fetchall()
                == original_sources
            )
            assert (
                conn.execute(
                    "SELECT state FROM workspace_migrations WHERE id=%s",
                    (obsolete["id"],),
                ).fetchone()["state"]
                == "invalidated"
            )
