"""Single-instance loopback IPC server/client for forwarding nxm:// links."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import socket
import threading
from collections.abc import Callable
from pathlib import Path


class NxmIpcServer:
    """Loopback TCP listener that forwards incoming nxm:// links to the running GUI."""

    def __init__(self, session_file: Path, on_nxm_url: Callable[[str], None]) -> None:
        self._session_file = session_file
        self._on_nxm_url = on_nxm_url
        self._token = secrets.token_hex(32)
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self.port: int = 0

    def start(self) -> bool:
        """Bind a loopback port, write session metadata, and start accepting messages."""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", 0))
            sock.listen(5)
            sock.settimeout(0.5)
        except OSError:
            return False

        self._sock = sock
        self.port = int(sock.getsockname()[1])
        self._write_session_file()

        self._thread = threading.Thread(target=self._serve_loop, name="svmm-nxm-ipc", daemon=True)
        self._thread.start()
        return True

    def _write_session_file(self) -> None:
        self._session_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {"port": self.port, "token": self._token, "pid": os.getpid()}
        self._session_file.write_text(json.dumps(payload), encoding="utf-8")

    def _serve_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop_event.is_set():
            try:
                conn, _addr = sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            self._handle_connection(conn)

    def _handle_connection(self, conn: socket.socket) -> None:
        with conn:
            conn.settimeout(2.0)
            try:
                raw = conn.recv(8192).decode("utf-8", errors="replace").strip()
                msg = json.loads(raw)
                if not isinstance(msg, dict):
                    return
                token = str(msg.get("token") or "")
                nxm_url = str(msg.get("nxm_url") or "").strip()
                if not hmac.compare_digest(token, self._token):
                    conn.sendall(b'{"ok": false}\n')
                    return
                if not nxm_url.lower().startswith("nxm://"):
                    conn.sendall(b'{"ok": false}\n')
                    return
                conn.sendall(b'{"ok": true}\n')
                self._on_nxm_url(nxm_url)
            except (OSError, ValueError, json.JSONDecodeError):
                return

    def stop(self) -> None:
        """Stop the IPC listener and remove the session file if still owned by this instance."""
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

        if self._session_file.is_file():
            try:
                data = json.loads(self._session_file.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("token") == self._token:
                    self._session_file.unlink(missing_ok=True)
            except (OSError, json.JSONDecodeError):
                pass


def try_forward_nxm_link(session_file: Path, nxm_url: str, timeout: float = 1.5) -> bool:
    """Attempt to forward an nxm:// URL to an already-running SVMM instance."""
    if not nxm_url.lower().startswith("nxm://") or not session_file.is_file():
        return False
    try:
        data = json.loads(session_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return False
        port = int(data.get("port") or 0)
        token = str(data.get("token") or "")
        if port <= 0 or not token:
            return False
    except (OSError, ValueError, json.JSONDecodeError):
        return False

    payload = (json.dumps({"token": token, "nxm_url": nxm_url}) + "\n").encode("utf-8")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as conn:
            conn.settimeout(timeout)
            conn.sendall(payload)
            reply = conn.recv(1024).decode("utf-8", errors="replace").strip()
            ack = json.loads(reply)
            return isinstance(ack, dict) and bool(ack.get("ok"))
    except (OSError, ValueError, json.JSONDecodeError):
        return False
