"""Collect a scoped, read-only Dolphin report using the audited local Skill revisions."""

import argparse
import os
import signal
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from apps.api.capabilities import require_enabled
from apps.api.db import authorize_project, transaction
from apps.extensions.pilot import EXTENSION, import_report

PINS = {
    "bizarch-dolphin-skills": "99b0dd6e7e2b1f532c87dceae1784035b3389a6a",
    "bizarch-general-skills": "85edb872b5734e74e740a540dff0443af611de3e",
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True)
    p.add_argument("--skill-root", type=Path, required=True)
    p.add_argument("--appname", required=True)
    p.add_argument("--platform", choices=["ios", "android"], required=True)
    p.add_argument("--begin", required=True)
    p.add_argument("--end", required=True)
    args = p.parse_args()
    start, end = [
        datetime.strptime(t, "%Y-%m-%d %H:%M:%S") for t in (args.begin, args.end)
    ]
    if not timedelta(0) <= end - start <= timedelta(days=7):
        p.error("单次采集限 7 天")
    with transaction() as conn:
        authorize_project(conn, args.project)
        require_enabled(conn, EXTENSION)
        scope = conn.execute(
            """SELECT app_label FROM pilot_reports WHERE project_id=%s
            AND appname=%s AND platform=%s ORDER BY end_time DESC LIMIT 1""",
            (args.project, args.appname, args.platform),
        ).fetchone()
        if not scope:
            p.error("该应用和平台尚无已核验的来源映射")
    # Execute objects from audited Git trees only. Working copies can differ from their HEAD.
    from io import BytesIO
    from tarfile import open as open_tar

    with TemporaryDirectory() as tmp:
        temp = Path(tmp)
        for repo, rev in PINS.items():
            archive = subprocess.run(
                ["git", "-C", str(args.skill_root / repo), "archive", rev, "skills"],
                check=True,
                capture_output=True,
            )
            with open_tar(fileobj=BytesIO(archive.stdout)) as tar:
                tar.extractall(temp / repo, filter="data")
        script = (
            temp
            / "bizarch-dolphin-skills/skills/analysis/dolphin-error-analysis/scripts/dolphin_sql_pipeline.py"
        )
        rds = temp / "bizarch-general-skills/skills/retrieval/flash-apm-rds"
        result = temp / "results"
        cmd = [
            sys.executable,
            str(script),
            "--rds-sql-skill",
            str(rds),
            "--appname",
            args.appname,
            "--app-label",
            scope["app_label"],
            "--platform",
            args.platform,
            "--begin-time",
            args.begin,
            "--end-time",
            args.end,
            "--output-dir",
            str(result),
        ]
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            output, _ = proc.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise SystemExit("采集超时，已终止读取；未导入")
        if proc.returncode:
            # Retain only provider error category; output may contain SQL, paths or records.
            codes = [
                "connection refused",
                "timed out",
                "urlopen error",
                "HTTP Error",
                "No module named",
                "network",
                "permission",
            ]
            cause = next(
                (
                    s
                    for s in codes
                    if s.lower() in output.decode(errors="ignore").lower()
                ),
                "上游流水线错误",
            )
            raise SystemExit(f"只读采集退出 {proc.returncode}（{cause}）；未导入")
        with transaction() as conn:
            inserted = import_report(
                conn,
                result / "counts.result.json",
                "live",
                (args.appname, scope["app_label"], args.platform, start, end),
                project_id=args.project,
            )
        print("采集、范围校验和本地入库完成" if inserted else "该结果已入库")


if __name__ == "__main__":
    main()
