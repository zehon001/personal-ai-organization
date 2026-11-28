"""Import checked aggregates from trusted local archives, without copying raw rows."""

import argparse
from collections import Counter
from pathlib import Path

from apps.api.db import transaction
from apps.extensions.pilot import import_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    root = args.archive.expanduser().resolve(strict=True)
    counts = Counter()
    for p in sorted(root.rglob("counts.result.json")):
        if not p.resolve().is_relative_to(root) or p.stat().st_size > 16_000_000:
            counts["outside_scope_or_oversized"] += 1
            continue
        try:
            with transaction() as conn:
                counts[
                    "inserted" if import_report(conn, p, "archive") else "duplicate"
                ] += 1
        except (ValueError, KeyError, TypeError) as exc:
            counts[
                "skipped_" + (str(exc) if str(exc) == "missing_appname" else "invalid")
            ] += 1
    print(dict(counts))


if __name__ == "__main__":
    main()
