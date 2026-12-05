import socket
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Thread


@contextmanager
def local_site():
    import uvicorn
    from starlette.staticfiles import StaticFiles

    from apps.api.main import app

    static = StaticFiles(
        directory=Path(__file__).resolve().parents[2] / "apps/web/dist", html=True
    )

    async def site(scope, receive, send):
        # The client fixture has already prepared the test schema.
        target = app if scope.get("path", "").startswith("/api/") else static
        await target(scope, receive, send)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(site, log_level="warning", lifespan="off")
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while (
                not server.started and thread.is_alive() and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            assert server.started
            yield "http://127.0.0.1:" + str(sock.getsockname()[1])
        finally:
            server.should_exit = True
            thread.join(timeout=8)
            assert not thread.is_alive()
