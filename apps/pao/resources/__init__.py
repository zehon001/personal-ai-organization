from pathlib import Path

from .attachments import files, meta
from .cleanup import cleanup, collect
from .inventory import bindings, prepare, skills
from .repository import fetch
from .routes import router
from .workspace import (
    check_workspace,
    register_artifact,
    session_directory,
    workspace,
    workspace_root,
)

SCHEMA = Path(__file__).with_name("schema.sql").read_text()

__all__ = [
    "SCHEMA",
    "bindings",
    "check_workspace",
    "cleanup",
    "collect",
    "fetch",
    "files",
    "meta",
    "prepare",
    "register_artifact",
    "router",
    "session_directory",
    "skills",
    "workspace",
    "workspace_root",
]
