"""Sidecar entry point: `python -m app`.

Reads the token from UNFOGME_TOKEN, binds a free loopback port, and prints one JSON
"ready" line on stdout. Logs go to stderr. Exits when stdin closes.
"""

import json
import logging
import os
import socket
import sys
import threading

import uvicorn

from .lifeline import watch_parent
from .main import create_app


class Sidecar(uvicorn.Server):
    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started and sockets:
            print(json.dumps({"ready": True, "port": sockets[0].getsockname()[1]}), flush=True)


def main() -> int:
    # Popped so that child processes (git, rg, the LLM CLI) never inherit it.
    token = os.environ.pop("UNFOGME_TOKEN", "")
    if not token:
        print("UNFOGME_TOKEN is not set", file=sys.stderr)
        return 2

    # Our own progress lines, on stderr. stdout carries only the ready message.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("app").setLevel(logging.INFO)

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]

    server = Sidecar(
        uvicorn.Config(
            create_app(token, port),
            log_level="warning",
            access_log=False,
            timeout_graceful_shutdown=2,
        )
    )

    def stop() -> None:
        server.should_exit = True
        # Backstop in case graceful shutdown hangs while holding the microphone.
        backstop = threading.Timer(4, os._exit, args=(0,))
        backstop.daemon = True
        backstop.start()

    watch_parent(stop)
    server.run(sockets=[listener])
    return 0


if __name__ == "__main__":
    sys.exit(main())
