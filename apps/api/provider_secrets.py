"""Encrypt DB secrets with a separate, permission-restricted local key."""

import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet

KEY_FILE = Path(__file__).resolve().parents[2] / ".local/provider-secrets/master.key"


def cipher(*, create=False):
    path = Path(os.environ.get("PAO_PROVIDER_KEY_FILE", KEY_FILE))
    if create:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.parent.stat(follow_symlinks=False)
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise PermissionError("invalid secret directory permissions")
    if create and not path.exists():
        with NamedTemporaryFile(dir=path.parent) as temporary:
            temporary.write(Fernet.generate_key())
            temporary.flush()
            os.fsync(temporary.fileno())
            try:
                os.link(temporary.name, path)
            except FileExistsError:
                pass
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as key:
        info = os.fstat(key.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            raise PermissionError("invalid secret key permissions")
        return Fernet(key.read(128))


def save(conn, secret):
    encrypted = cipher(create=True).encrypt(secret.encode())
    return conn.execute(
        "INSERT INTO provider_secrets(encrypted_value) VALUES(%s) RETURNING id",
        (encrypted,),
    ).fetchone()["id"]


def read(conn, secret_ref):
    if not secret_ref:
        return None
    encrypted = conn.execute(
        "SELECT encrypted_value FROM provider_secrets WHERE id=%s", (secret_ref,)
    ).fetchone()["encrypted_value"]
    return cipher().decrypt(bytes(encrypted)).decode()
