"""Start the project-local text adapter. Inference never opens a TCP listener."""

import hashlib
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import psycopg

from apps.api import db
from apps.api.main import initialize
from apps.extensions.text_runtime import MODEL, MODEL_HASH, claim, generate

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = ROOT / ".local/models/qwen2.5-0.5b-instruct-q4_k_m.gguf"


def main():
    binary = shutil.which("llama-server")
    if not binary or not WEIGHTS.exists():
        sys.exit("请安装 llama.cpp 并准备已固定版本的 GGUF，详见 README.md")
    with WEIGHTS.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MODEL_HASH:
            sys.exit("本机模型文件校验失败")
    initialize()
    with (
        psycopg.connect(db.dsn(), autocommit=True) as lock,
        TemporaryDirectory(prefix="pao-lm-") as tmp,
    ):
        if not lock.execute("SELECT pg_try_advisory_lock(71312)").fetchone()[0]:
            sys.exit("已有本机模型 Worker")
        sock = str(Path(tmp) / "infer.sock")
        child = subprocess.Popen(
            [
                binary,
                "-m",
                str(WEIGHTS),
                "--host",
                sock,
                "--alias",
                MODEL,
                "-c",
                "8192",
                "-np",
                "1",
                "--no-webui",
                "--no-warmup",
                "--threads",
                "4",
            ],
            cwd=tmp,
            env={"PATH": os.defpath, "LANG": "en_US.UTF-8"},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        try:
            with httpx.Client(
                transport=httpx.HTTPTransport(uds=sock),
                base_url="http://localhost",
                trust_env=False,
            ) as client:
                for _ in range(100):
                    if child.poll() is not None:
                        sys.exit("llama-server 未启动")
                    try:
                        if client.get("/health", timeout=1).is_success:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.2)
                else:
                    sys.exit("模型加载超时")
                lock.execute(
                    "UPDATE text_jobs SET status='queued' WHERE status='generating'"
                )
                print("本机无工具模型已就绪", flush=True)
                while child.poll() is None:
                    lock.execute(
                        """INSERT INTO text_runtime_health(model,last_seen) VALUES(%s,now())
                        ON CONFLICT(model) DO UPDATE SET last_seen=excluded.last_seen""",
                        (MODEL,),
                    )
                    job = claim()
                    if job:
                        generate(client, job)
                    else:
                        time.sleep(1)
        finally:
            lock.execute("DELETE FROM text_runtime_health WHERE model=%s", (MODEL,))
            child.terminate()
            try:
                child.wait(timeout=6)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()
