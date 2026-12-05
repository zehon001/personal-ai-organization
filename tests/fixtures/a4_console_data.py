"""Only used in the isolated browser test database."""

import json
import sys
from pathlib import Path

from apps.api.db import command
from apps.extensions.pilot import import_report
from tests.test_pilot_changes import example

if __name__ == "__main__":
    fixture = Path(sys.argv[1]) / "counts.result.json"
    fixture.write_text(json.dumps(example()))
    with command() as conn:
        assert import_report(conn, fixture, "archive", project_id="dolphin")
