from __future__ import annotations

import json
import threading
from pathlib import Path

from src.core.nxm_ipc import NxmIpcServer, try_forward_nxm_link


def test_nxm_ipc_round_trip_and_token_rejection(tmp_path: Path) -> None:
    session_file = tmp_path / ".ipc_session.json"
    received: list[str] = []
    done = threading.Event()

    def _on_url(url: str) -> None:
        received.append(url)
        done.set()

    server = NxmIpcServer(session_file, on_nxm_url=_on_url)
    assert server.start()
    try:
        assert session_file.is_file()
        nxm_url = "nxm://stardewvalley/mods/1915/files/12345?key=abc&expires=999"
        assert try_forward_nxm_link(session_file, nxm_url)
        assert done.wait(timeout=2.0)
        assert received == [nxm_url]

        # Non-nxm URLs are rejected client-side
        assert not try_forward_nxm_link(session_file, "https://example.com")

        # Tampered token is rejected by server
        bad_session = tmp_path / ".bad_session.json"
        bad_session.write_text(
            json.dumps({"port": server.port, "token": "wrong-token"}), encoding="utf-8"
        )
        assert not try_forward_nxm_link(bad_session, nxm_url)
    finally:
        server.stop()

    assert not session_file.exists()
    assert not try_forward_nxm_link(session_file, "nxm://stardewvalley/mods/1/files/2")
