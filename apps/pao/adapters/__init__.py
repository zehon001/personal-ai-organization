"""Synchronous worker port. Only the selected host ever receives a dispatch."""

from apps.api import codex_protocol, dsh_bridge
from apps.api.runtime_contract import AdapterError

from . import acp, codex, desktop
from .common import Refused

_ERRORS = (
    Refused,
    dsh_bridge.DSHErr,
    AdapterError,
    AttributeError,
    StopIteration,
    IndexError,
    *codex_protocol.TRANSPORT_ERRORS,
)
_HOSTS = {"desktop": desktop, "codex": codex, "acp": acp}


def discover() -> list[dict]:
    """No user history, workspaces or native sessions are opened by discovery."""
    result = []
    for key, host in _HOSTS.items():
        try:
            result.append(host.discover())
        except _ERRORS as error:
            result.append(
                {
                    "id": key,
                    "name": host.NAME,
                    "available": False,
                    "identity": "",
                    "models": [],
                    "attachments": [],
                    "permissions": [],
                    "resume": False,
                    "stop": False,
                    "detail": str(error)
                    if isinstance(error, Refused)
                    else host.UNAVAILABLE,
                }
            )
    return result


def _execute(request, emit, stopped=None):
    verifying = stopped is None
    uncertain = verifying
    callback_error = False

    def record(event):
        nonlocal uncertain, callback_error
        if event["kind"] in {"attachment", "written", "accepted"}:
            uncertain = True
        try:
            emit(event)
        except Exception:
            callback_error = True
            raise

    try:
        host = _HOSTS[request["agent"]]
        if verifying:
            host.verify(request, record)
        elif stopped():
            emit({"kind": "undelivered", "text": "已在提交前停止"})
        else:
            host.run(request, record, stopped)
    except Exception as error:
        # A failed durable callback must abort transport without another callback.
        if callback_error:
            raise
        reason = (
            str(error)
            if isinstance(error, Refused)
            else "尚未核实原请求结果"
            if uncertain
            else "未提交。请核对连接、工作区和原生会话状态"
        )
        emit({"kind": "unknown" if uncertain else "undelivered", "text": reason})


def run(request: dict, emit, stopped) -> None:
    _execute(request, emit, stopped)


def verify(request: dict, emit) -> None:
    _execute(request, emit)


def archive(request: dict) -> bool:
    """True confirms host archival only. Native log deletion is never implied."""
    try:
        return bool(_HOSTS[request["agent"]].archive(request))
    except _ERRORS:
        return False
