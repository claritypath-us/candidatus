"""Running on a host that starts the app on demand and stops it when nobody uses it.

Two things differ from Docker. Visitors come through a proxy on the public address, and resumes are
read by a second process that is started when there is work, so that both can stop in between.
"""

import logging
import threading
from collections.abc import Callable
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from candidatus import main, worker
from candidatus.config import get_settings

log = logging.getLogger("candidatus")

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_FIRST_FAILURE = 400
_PAUSE = 5.0


class _Herald:
    """Starts the reader soon after something changed, at most once every few seconds."""

    def __init__(self, start_reader: Callable[[], object]) -> None:
        """Begin listening.

        Args:
            start_reader: Starts the process that reads resumes. Starting it twice does no harm.
        """
        self._start_reader = start_reader
        self._changed = threading.Event()
        self._changed.set()  # Something may have been left over from last time.
        threading.Thread(target=self._run, name="reader-herald", daemon=True).start()

    def notify(self) -> None:
        """Say that something may be waiting to be read."""
        self._changed.set()

    def _run(self) -> None:
        """Look for work after every change."""
        pause = threading.Event()
        while self._changed.wait():
            self._changed.clear()
            try:
                if worker.waiting():
                    self._start_reader()
            except Exception:
                log.exception("the resume reader could not be started; trying again")
                self._changed.set()
            pause.wait(_PAUSE)


def create_app(start_reader: Callable[[], object]) -> ASGIApp:
    """Build the API for a host behind the public address.

    Args:
        start_reader: Starts a process that calls :func:`candidatus.worker.drain`.

    Returns:
        The app. It treats every request as sent to the public address, so requests that a browser
        sends to the host's own address are refused as coming from another website.
    """
    app = main.create_app()
    herald = _Herald(start_reader)
    public = urlsplit(get_settings().server.public_url)

    async def serve(scope: Scope, receive: Receive, send: Send) -> None:
        """Pass one request on under the public address."""
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        headers = [(name, value) for name, value in scope["headers"] if name != b"host"]
        headers.append((b"host", public.netloc.encode()))

        async def watch(message: Message) -> None:
            """Notice changes that worked."""
            await send(message)
            if (
                message["type"] == "http.response.start"
                and message["status"] < _FIRST_FAILURE
                and scope["method"] not in _SAFE_METHODS
            ):
                herald.notify()

        await app({**scope, "scheme": public.scheme, "headers": headers}, receive, watch)

    return serve
