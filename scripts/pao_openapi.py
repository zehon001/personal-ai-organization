"""Refresh the contract from the running application's route definitions."""

from pathlib import Path

import yaml

from apps.pao.main import app

if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "docs" / "pao-2.0" / "openapi.yaml"
    target.write_text(
        yaml.safe_dump(app.openapi(), allow_unicode=True, sort_keys=False, width=110)
    )
