import io
import json
import tarfile
from pathlib import Path

import pytest

from apps.api import db
from scripts.workspace_backup import verify_restore, write_archive
from tests.test_bot_profiles import command
from tests.test_bwc7_files import ready


def test_empty_restore_covers_both_roots_and_rejects_drift(client, tmp_path):
    base, _scope, old = ready(client)
    plan = command(client, base + "/migrations/plan", {}).json()
    assert command(client, base + "/migrations/" + plan["id"] + "/apply", {}).is_success
    archive = tmp_path / "backup.tar.gz"
    with db.transaction() as conn:
        manifest = write_archive(conn, archive)
    assert any(k.startswith("retained/") for k in manifest)
    assert verify_restore(
        archive, tmp_path / "restore", json.loads(json.dumps(manifest))
    ) == len(manifest)
    name = next(n for n, v in manifest.items() if v["type"] == "file")
    for case in ("missing", "extra", "tampered", "mode"):
        modified = tmp_path / (case + ".tar")
        with tarfile.open(archive) as src, tarfile.open(modified, "w:gz") as dest:
            for item in src:
                if item.name == name and case == "missing":
                    continue
                data = src.extractfile(item).read() if item.isfile() else None
                if item.name == name and case == "tampered":
                    data = b"Z" * len(data)
                if item.name == name and case == "mode":
                    item.mode = 0o777
                dest.addfile(item, io.BytesIO(data) if data is not None else None)
            if case == "extra":
                dest.addfile(tarfile.TarInfo("extra"))
        with pytest.raises(ValueError):
            verify_restore(modified, tmp_path / ("out-" + case), manifest)
    assert Path(old).is_dir()
