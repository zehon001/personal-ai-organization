"""Import checked aggregates from trusted local archives, without copying raw rows."""

import argparse
from collections import Counter
from pathlib import Path

from apps.api.capabilities import require_enabled
from apps.api.db import authorize_project, transaction
from apps.extensions.pilot import EXTENSION, import_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    with transaction() as conn:
        authorize_project(conn, args.project)
        require_enabled(conn, EXTENSION)
    root = args.archive.expanduser().resolve(strict=True)
    counts = Counter()
    for p in sorted(root.rglob("counts.result.json")):
        if not p.resolve().is_relative_to(root) or p.stat().st_size > 16_000_000:
            counts["outside_scope_or_oversized"] += 1
            continue
        try:
            with transaction() as conn:
                counts[
                    "inserted"
                    if import_report(conn, p, "archive", project_id=args.project)
                    else "duplicate"
                ] += 1
        except (ValueError, KeyError, TypeError) as exc:
            counts[
                "skipped_" + (str(exc) if str(exc) == "missing_appname" else "invalid")
            ] += 1
    print(dict(counts))


if __name__ == "__main__":
    main()
