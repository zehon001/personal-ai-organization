"""Verify pinned archive cases against the audited Dolphin analyzer without exporting raw data."""

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

MANDATORY = ("period", "platform", "overview", "breakdown")
ANALYZER_REV = "99b0dd6e7e2b1f532c87dceae1784035b3389a6a"
SCRIPT = "skills/analysis/dolphin-error-analysis/scripts/dolphin_analyzer.py"
GOLDEN = Path(__file__).resolve().parents[1] / "tests/fixtures/dolphin-golden.json"


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("skill_repo", type=Path)
    args = p.parse_args()
    cases = json.loads(GOLDEN.read_text())
    checked = set()
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / "analyzer.py"
        with script.open("wb") as out:
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(args.skill_repo),
                    "show",
                    ANALYZER_REV + ":" + SCRIPT,
                ],
                stdout=out,
                check=True,
            )
        spec = importlib.util.spec_from_file_location("audited_analyzer", script)
        analyzer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(analyzer)
        for path in args.archive.expanduser().rglob("counts.result.json"):
            raw = json.loads(path.read_text())
            counts = json.loads(path.with_name("counts.json").read_text())
            key = digest(counts)
            if key not in cases:
                continue
            fresh = analyzer.analyze(counts)
            for row in (raw, fresh):
                if (
                    digest([row[k] for k in MANDATORY]) != cases[key]
                    or row["validation"]["all_pass"] is not True
                ):
                    sys.exit("Golden 对照失败 " + key[:12])
            checked.add(key)
    if len(checked) != len(cases):
        sys.exit(f"缺少 {len(cases) - len(checked)} 个已登记的本地案例")
    print(f"Golden 回放通过，{len(cases)} 组独立计数输入")


if __name__ == "__main__":
    main()
