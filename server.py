"""Run the Flask app on a background thread so a GUI can start/stop it."""

from __future__ import annotations

import threading

from werkzeug.serving import make_server

import webapp


class ServerController:
    """Owns a Werkzeug server running on a daemon thread."""

    def __init__(self) -> None:
        self._server = None
        self._thread: threading.Thread | None = None
        self.host: str | None = None
        self.port: int | None = None

    @property
    def is_running(self) -> bool:
        return self._server is not None

    def start(self, host: str = "127.0.0.1", port: int = 5000) -> None:
        """Start the server, raising OSError if the port can't be bound."""
        if self.is_running:
            return
        app = webapp.create_app()
        self._server = make_server(host, port, app, threaded=True)
        self.host, self.port = host, port
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True, name="flask-server"
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the server and release the port (idempotent)."""
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        self._server = None
        self._thread = None
