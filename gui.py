"""Small Tkinter launcher window for lichess-stat-grabber.

Opens when you double-click the built executable: it lets you set/change the
Lichess username (validated against Lichess) and start/stop the local web
server that serves the dashboard and OBS overlays.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk

import config
from lichess_client import LichessError, collect_stats
from server import ServerController

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5000


class LauncherApp:
    """The launcher window."""

    def __init__(self, root: tk.Tk, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
        self.root = root
        self.server = ServerController()
        self.host = host
        self.initial_port = port

        root.title("Lichess Stat Grabber")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.username_var = tk.StringVar()
        self.port_var = tk.StringVar(value=str(port))
        self.status_var = tk.StringVar(value="")
        self.server_status_var = tk.StringVar(value="Server: stopped")
        # Worker threads push results here; the main thread drains it (Tk is not
        # thread-safe, so we never touch widgets off the main thread).
        self._results: queue.Queue[tuple[str, str]] = queue.Queue()

        self._build()
        self._load_saved_username()
        self.root.after(100, self._poll_results)
        # Start the web server shortly after the window appears.
        self.root.after(200, self._start_server)

    # -- UI construction ---------------------------------------------------

    def _build(self) -> None:
        frame = ttk.Frame(self.root, padding=16)
        frame.grid(row=0, column=0, sticky="nsew")

        ttk.Label(frame, text="Lichess Stat Grabber", font=("Segoe UI", 14, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 12)
        )

        ttk.Label(frame, text="Lichess username:").grid(row=1, column=0, sticky="w")
        entry = ttk.Entry(frame, textvariable=self.username_var, width=24)
        entry.grid(row=1, column=1, sticky="we", padx=8)
        entry.bind("<Return>", lambda _event: self._save_username())
        entry.focus_set()
        self.save_button = ttk.Button(frame, text="Save", command=self._save_username)
        self.save_button.grid(row=1, column=2, sticky="e")

        self.status_label = ttk.Label(frame, textvariable=self.status_var, foreground="#666")
        self.status_label.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 10))

        ttk.Separator(frame, orient="horizontal").grid(row=3, column=0, columnspan=3, sticky="we", pady=4)

        ttk.Label(frame, text="Port:").grid(row=4, column=0, sticky="w", pady=(10, 0))
        ttk.Entry(frame, textvariable=self.port_var, width=8).grid(
            row=4, column=1, sticky="w", padx=8, pady=(10, 0)
        )

        ttk.Label(frame, textvariable=self.server_status_var).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        self.toggle_button = ttk.Button(frame, text="Start", command=self._toggle_server, width=10)
        self.toggle_button.grid(row=5, column=2, sticky="e", pady=(8, 0))

        buttons = ttk.Frame(frame)
        buttons.grid(row=6, column=0, columnspan=3, sticky="we", pady=(12, 0))
        ttk.Button(buttons, text="Open dashboard", command=self._open_dashboard).grid(row=0, column=0)
        ttk.Button(buttons, text="Settings", command=lambda: self._open_path("/settings")).grid(
            row=0, column=1, padx=8
        )

        ttk.Label(
            frame,
            text=f"Overlay URL example:  http://{self.host}:{self.initial_port}/blitz_rating+rapid_rating",
            foreground="#888",
            wraplength=360,
        ).grid(row=7, column=0, columnspan=3, sticky="w", pady=(12, 0))

        frame.columnconfigure(1, weight=1)

    # -- username handling -------------------------------------------------

    def _load_saved_username(self) -> None:
        saved = config.get_username()
        if saved:
            self.username_var.set(saved)
            self._set_status(f"Loaded saved username '{saved}'.", "info")

    def _set_status(self, text: str, kind: str = "info") -> None:
        colors = {"info": "#666", "ok": "#217a21", "error": "#c03030", "busy": "#0b6bcb"}
        self.status_var.set(text)
        self.status_label.configure(foreground=colors.get(kind, "#666"))

    def _save_username(self) -> None:
        username = self.username_var.get().strip()
        if not username:
            self._set_status("Please enter a username.", "error")
            return

        self.save_button.configure(state="disabled")
        self._set_status("Checking username with Lichess...", "busy")

        def worker() -> None:
            try:
                user = collect_stats(username, max_age=0)["user"]
            except LichessError as exc:
                self._results.put(("error", str(exc)))
            else:
                self._results.put(("ok", user.get("username", username)))

        threading.Thread(target=worker, daemon=True, name="username-check").start()

    def _poll_results(self) -> None:
        """Drain worker results on the main thread and update the UI."""
        try:
            while True:
                kind, payload = self._results.get_nowait()
                if kind == "ok":
                    self._on_save_ok(payload)
                else:
                    self._on_save_failed(payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_results)

    def _on_save_failed(self, message: str) -> None:
        self.save_button.configure(state="normal")
        self._set_status(message, "error")

    def _on_save_ok(self, canonical: str) -> None:
        config.set_username(canonical)
        self.username_var.set(canonical)
        self.save_button.configure(state="normal")
        self._set_status(f"Saved. Showing stats for '{canonical}'.", "ok")

    # -- server control ----------------------------------------------------

    def _start_server(self) -> None:
        if self.server.is_running:
            return
        try:
            port = int(self.port_var.get())
        except ValueError:
            self._set_server_status("Server: invalid port", running=False)
            return
        try:
            self.server.start(self.host, port)
        except OSError as exc:
            self._set_server_status(f"Server: failed ({exc})", running=False)
            return
        self._set_server_status(f"Server: running at http://{self.host}:{port}/", running=True)

    def _stop_server(self) -> None:
        self.server.stop()
        self._set_server_status("Server: stopped", running=False)

    def _toggle_server(self) -> None:
        if self.server.is_running:
            self._stop_server()
        else:
            self._start_server()

    def _set_server_status(self, text: str, running: bool) -> None:
        self.server_status_var.set(text)
        self.toggle_button.configure(text="Stop" if running else "Start")

    # -- misc --------------------------------------------------------------

    def _open_dashboard(self) -> None:
        self._open_path("/")

    def _open_path(self, path: str) -> None:
        webbrowser.open(f"http://{self.host}:{self.port_var.get()}{path}")

    def _on_close(self) -> None:
        self.server.stop()
        self.root.destroy()


def run_gui(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """Create the launcher window and run the Tk event loop."""
    root = tk.Tk()
    LauncherApp(root, host=host, port=port)
    root.mainloop()

