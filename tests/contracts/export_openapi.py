"""Run from the project root with the project virtual environment."""

import sys
from pathlib import Path

import yaml
from openapi_spec_validator import validate

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    from apps.api.main import app

    contract = app.openapi()
    validate(contract)
    path = ROOT / "docs/implementation/openapi.yaml"
    path.write_text(
        yaml.safe_dump(contract, allow_unicode=True, sort_keys=False, width=110)
    )
    print(f"{len(contract['paths'])} paths written to {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
