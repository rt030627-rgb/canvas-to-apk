from __future__ import annotations

import http.client
import ipaddress
import socket
import socketserver
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

import pytest
from c2a.cli import _parser
from c2a.errors import C2AError
from c2a.web import server as server_module
from c2a.web import share as share_module
from c2a.web.preview import PreviewServer
from c2a.web.server import create_app
from c2a.web.share import (
    DOWNLOAD_PATH,
    LANShareSession,
    content_disposition,
    eligible_lan_addresses,
    make_download_url,
    make_qr_svg,
    sanitized_download_names,
)
from fastapi.testclient import TestClient

TOKEN = "c2a-p3-test-token-with-256-bits-of-entropy"
JOB_ID = "a" * 32
UI_TOKEN = "p3-ui-test-token"


def _session(tmp_path: Path, *, payload: bytes = b"apk-payload", app_name: str = "Test App") -> LANShareSession:
    apk = tmp_path / "app.apk"
    apk.write_bytes(payload)
    return LANShareSession(
        apk,
        app_name,
        {"192.168.1.12", "fd12:3456::12", "fe80::1", "127.0.0.1"},
        "192.168.1.12",
    )


def _request_status(url: str, *, method: str = "GET", headers: dict[str, str] | None = None) -> int:
    request = Request(url, method=method, headers=headers or {})
    try:
        with urlopen(request, timeout=3) as response:
            response.read()
            return response.status
    except HTTPError as error:
        error.read()
        return error.code


def _wait_until(predicate, timeout: float = 5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def _url(session: LANShareSession, token: str | None = None) -> str:
    return f"http://127.0.0.1:{session.port}{DOWNLOAD_PATH}?token={token or session.token}"


def test_head_range_get_consumes_once_and_replay_is_uniform_404(tmp_path: Path) -> None:
    payload = bytes(range(256)) * 512
    session = _session(tmp_path, payload=payload)
    original_expiry = session.expires_at
    try:
        request = Request(_url(session), method="HEAD")
        with urlopen(request, timeout=3) as response:
            assert response.status == 200
            assert response.headers["Content-Length"] == str(len(payload))
            assert response.headers["Accept-Ranges"] == "none"
            assert response.read() == b""
        assert session._consumed is False
        assert session.expires_at == original_expiry

        ranged = Request(_url(session), headers={"Range": "bytes=0-7"})
        with urlopen(ranged, timeout=3) as response:
            assert response.status == 200
            assert response.headers["Accept-Ranges"] == "none"
            assert response.headers["Content-Length"] == str(len(payload))
            assert response.read() == payload
        assert _wait_until(lambda: session._consumed, timeout=2)
        assert session._closed is False
        assert _request_status(_url(session)) == 404
    finally:
        session.close()
    assert session._closed is True


@pytest.mark.parametrize("method", ["PATCH", "TRACE", "CONNECT", "BREW"])
def test_unsupported_http_methods_return_empty_404(tmp_path: Path, method: str) -> None:
    session = _session(tmp_path)
    connection = http.client.HTTPConnection("127.0.0.1", session.port, timeout=3)
    try:
        connection.request(method, f"{DOWNLOAD_PATH}?token={session.token}")
        response = connection.getresponse()
        assert response.status == 404
        assert response.read() == b""
        assert response.getheader("Content-Length") == "0"
        assert session._consumed is False
    finally:
        connection.close()
        session.close()


def test_content_disposition_strips_controls_paths_and_keeps_utf8_filename() -> None:
    hostile_name = "앱\r\n/../evil\\name\x7f"
    ascii_name, utf8_name = sanitized_download_names(hostile_name)
    disposition = content_disposition(hostile_name)

    assert "\r" not in ascii_name + utf8_name + disposition
    assert "\n" not in ascii_name + utf8_name + disposition
    assert "/" not in ascii_name + utf8_name
    assert "\\" not in ascii_name + utf8_name
    assert disposition.startswith(f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'')
    encoded_name = disposition.split("filename*=UTF-8''", 1)[1]
    assert unquote(encoded_name) == utf8_name
    assert all(ord(char) < 128 for char in ascii_name)
    assert ascii_name.endswith(".apk") and utf8_name.endswith(".apk")


def test_forged_other_path_expired_and_rate_limited_requests_return_404(tmp_path: Path) -> None:
    session = _session(tmp_path)
    try:
        assert _request_status(_url(session, "forged-token")) == 404
        assert _request_status(f"http://127.0.0.1:{session.port}/other.apk?token={session.token}") == 404
        for _ in range(9):
            assert _request_status(_url(session, "wrong-token")) == 404
        assert len(session._failures["127.0.0.1"]) == 10
        # The per-IP gate blocks further comparisons/attempts once the 10-failure window is full.
        assert _request_status(_url(session)) == 404
        assert len(session._failures["127.0.0.1"]) == 10
    finally:
        session.close()


def test_failure_tracker_allows_exactly_ten_failures_per_minute(tmp_path: Path) -> None:
    session = _session(tmp_path)
    try:
        # This timestamp reproduces rounding when computing (now + 60) - 60.
        now = 500.667217881
        with session._lock:
            for _ in range(10):
                assert session._record_failure_locked("192.0.2.1", now)
            assert session._is_rate_limited_locked("192.0.2.1", now)
            assert not session._record_failure_locked("192.0.2.1", now)
            assert not session._is_rate_limited_locked("192.0.2.1", now + 60.0)
            assert session._record_failure_locked("192.0.2.1", now + 60.0)
    finally:
        session.close()


def test_failure_tracker_expires_stale_ip_entries_during_cleanup(tmp_path: Path) -> None:
    session = _session(tmp_path)
    try:
        now = time.monotonic()
        with session._lock:
            session._record_failure_locked("192.0.2.1", now - share_module.FAILURE_WINDOW_SECONDS - 1)
            session._record_failure_locked("192.0.2.2", now)
            session._is_rate_limited_locked("192.0.2.2", now)
            assert set(session._failures) == {"192.0.2.2"}
    finally:
        session.close()


def test_failure_tracker_capacity_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(share_module, "MAX_FAILURE_TRACKED_IPS", 2)
    session = _session(tmp_path)
    try:
        now = time.monotonic()
        with session._lock:
            for client_ip in ("192.0.2.1", "192.0.2.2", "192.0.2.3", "192.0.2.4"):
                session._record_failure_locked(client_ip, now)
                assert len(session._failures) <= 2
            assert len(session._failures) == 2
    finally:
        session.close()


def test_failure_tracker_evicts_least_recently_used_ip_when_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(share_module, "MAX_FAILURE_TRACKED_IPS", 2)
    session = _session(tmp_path)
    try:
        now = time.monotonic()
        with session._lock:
            session._record_failure_locked("192.0.2.1", now)
            session._record_failure_locked("192.0.2.2", now)
            session._is_rate_limited_locked("192.0.2.1", now)
            session._record_failure_locked("192.0.2.3", now)
            assert list(session._failures) == ["192.0.2.1", "192.0.2.3"]
    finally:
        session.close()


def test_expired_token_is_404_while_listener_is_open(tmp_path: Path) -> None:
    session = _session(tmp_path)
    try:
        session.expires_at = time.monotonic() - 0.01
        assert _request_status(_url(session)) == 404
        assert session._closed is False
        assert session.is_active is False
    finally:
        session.close()


def test_ttl_expiry_closes_the_download_listener(tmp_path: Path) -> None:
    apk = tmp_path / "expires.apk"
    apk.write_bytes(b"expires")
    session = LANShareSession(apk, "Expiry", {"192.168.1.12"}, None, ttl_seconds=0.05)
    port = session.port
    try:
        assert _wait_until(lambda: session._closed)
        assert _wait_until(
            lambda: _connection_refused(port),
            timeout=3,
        )
    finally:
        session.close()


def _connection_refused(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.1):
            return False
    except OSError:
        return True


def test_idle_connections_time_out_and_active_connection_limit_is_enforced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(share_module, "SOCKET_TIMEOUT_SECONDS", 1.0)
    monkeypatch.setattr(share_module, "MAX_ACTIVE_CONNECTIONS", 1)
    session = _session(tmp_path)
    idle = socket.create_connection(("127.0.0.1", session.port), timeout=2)
    rejected = socket.create_connection(("127.0.0.1", session.port), timeout=2)
    try:
        assert _wait_until(lambda: session.httpd._connection_slots._value == 0)
        rejected.settimeout(1)
        assert rejected.recv(1) == b""
        idle.settimeout(0.02)
        with pytest.raises(socket.timeout):
            idle.recv(1)
        idle.settimeout(2)
        assert idle.recv(1) == b""
        assert _wait_until(lambda: session.httpd._connection_slots._value == 1)
        assert _request_status(_url(session), method="HEAD") == 200
    finally:
        idle.close()
        rejected.close()
        session.close()


@pytest.mark.parametrize("write_error", [BrokenPipeError, socket.timeout])
def test_interrupted_or_timed_out_get_can_retry_without_extending_original_ttl(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_error: type[OSError],
) -> None:
    payload = b"x" * (2 * 1024 * 1024)
    session = _session(tmp_path, payload=payload)
    original_expiry = session.expires_at
    original_setup = socketserver.StreamRequestHandler.setup
    interrupted_once = False

    class FailAfterOneChunk:
        def __init__(self, wrapped, error_type):
            self.wrapped = wrapped
            self.error_type = error_type
            self.headers_complete = False
            self.body_writes = 0

        def write(self, data: bytes) -> int:
            if self.headers_complete:
                self.body_writes += 1
                if self.body_writes > 1:
                    raise self.error_type("simulated interrupted response stream")
            written = self.wrapped.write(data)
            if data.endswith(b"\r\n\r\n"):
                self.headers_complete = True
            return written

        def flush(self) -> None:
            self.wrapped.flush()

        def close(self) -> None:
            self.wrapped.close()

        @property
        def closed(self) -> bool:
            return self.wrapped.closed

    def interrupt_first_response(handler) -> None:
        nonlocal interrupted_once
        original_setup(handler)
        if handler.server is session.httpd and not interrupted_once:
            interrupted_once = True
            handler.wfile = FailAfterOneChunk(handler.wfile, write_error)

    monkeypatch.setattr(socketserver.StreamRequestHandler, "setup", interrupt_first_response)
    try:
        with pytest.raises(http.client.IncompleteRead), urlopen(_url(session), timeout=5) as response:
            assert response.status == 200
            response.read()
        assert _wait_until(lambda: not session._active_get)
        assert session._consumed is False
        assert session.expires_at == original_expiry

        with urlopen(_url(session), timeout=5) as retry:
            assert retry.status == 200
            assert retry.read() == payload
        assert session._consumed is True
        assert session.expires_at == original_expiry
    finally:
        session.close()


def test_concurrent_get_is_rejected_without_interrupting_active_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"c2a" * (1024 * 1024)
    session = _session(tmp_path, payload=payload)
    entered_second_read = threading.Event()
    release_read = threading.Event()
    real_open = Path.open
    target = session.apk_path.resolve()
    open_count = 0

    class GatedStream:
        def __init__(self, wrapped):
            self.wrapped = wrapped
            self.reads = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.wrapped.close()

        def read(self, size: int = -1) -> bytes:
            self.reads += 1
            if self.reads == 2:
                entered_second_read.set()
                release_read.wait(timeout=5)
            return self.wrapped.read(size)

    def gated_open(path, *args, **kwargs):
        nonlocal open_count
        opened = real_open(path, *args, **kwargs)
        if Path(path).resolve() == target and open_count == 0:
            open_count += 1
            return GatedStream(opened)
        return opened

    monkeypatch.setattr(Path, "open", gated_open)
    try:
        connection = http.client.HTTPConnection("127.0.0.1", session.port, timeout=5)
        connection.request("GET", f"{DOWNLOAD_PATH}?token={session.token}")
        response = connection.getresponse()
        assert response.status == 200
        assert entered_second_read.wait(timeout=3)
        assert _request_status(_url(session)) == 404
        release_read.set()
        assert response.read() == payload
        assert _wait_until(lambda: not session._active_get)
        assert session._consumed is True
        assert session._closed is False
    finally:
        release_read.set()
        session.close()


def test_request_target_token_is_not_written_to_http_logs(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    secret_token = "p3-unique-log-redaction-token"
    session = _session(tmp_path)
    try:
        assert _request_status(_url(session, secret_token)) == 404
        captured = capfd.readouterr()
        full_url = _url(session, secret_token)
        assert secret_token not in captured.out + captured.err
        assert full_url not in captured.out + captured.err
    finally:
        session.close()


def test_address_filtering_preference_and_local_svg_qr() -> None:
    eligible = eligible_lan_addresses(
        {"127.0.0.1", "0.0.0.0", "192.168.1.7", "fe80::1", "fd12:3456::7", "2606:4700:4700::1111"}
    )
    assert eligible == {"192.168.1.7", "fd12:3456::7", "2606:4700:4700::1111"}

    session_url = make_download_url("fd12:3456::7", 43210, "test-token")
    assert session_url.startswith("http://[fd12:3456::7]:43210/")
    assert urlsplit(session_url).query == "token=test-token"
    svg = make_qr_svg(session_url)
    assert svg.lstrip().startswith("<svg")
    assert "<path" in svg
    assert ipaddress.ip_address("fd12:3456::7").is_private


def test_api_share_start_address_choice_qr_stop_and_listener_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    apk = tmp_path / "built.apk"
    apk.write_bytes(b"built-apk")
    job = SimpleNamespace(
        status="done",
        apk_path=apk,
        report={"build": {"name": "P3 Test App"}},
        name="fallback name",
    )
    manager = SimpleNamespace(
        storage_root=tmp_path,
        get=lambda job_id: job if job_id == JOB_ID else None,
        close=lambda: None,
    )
    monkeypatch.setattr(server_module, "lan_ips", lambda: {"192.168.1.12", "fd12:3456::12", "fe80::1"})
    monkeypatch.setattr(server_module, "preferred_lan_ip", lambda addresses: "fd12:3456::12")
    app = create_app(host="127.0.0.1", port=9000, token=UI_TOKEN, job_manager=manager)
    headers = {"Host": "127.0.0.1:9000", "Authorization": f"Bearer {UI_TOKEN}"}
    try:
        with TestClient(app, base_url="http://127.0.0.1:9000") as client:
            lan_host_api = client.get(
                "/api/health",
                headers={"Host": "192.168.1.12:9000", "Authorization": f"Bearer {UI_TOKEN}"},
            )
            assert lan_host_api.status_code == 403
            start = client.post(f"/api/jobs/{JOB_ID}/share", headers=headers)
            assert start.status_code == 201
            payload = start.json()
            status = client.get("/api/share/status", headers=headers)
            assert status.status_code == 200
            assert status.json() == {
                "active": True,
                "shareId": payload["shareId"],
                "addresses": ["192.168.1.12", "fd12:3456::12"],
                "preferredAddress": "fd12:3456::12",
            }
            assert "token" not in status.text.lower() and "url" not in status.text.lower()
            assert payload["addresses"] == ["192.168.1.12", "fd12:3456::12"]
            assert payload["preferredAddress"] == "fd12:3456::12"
            assert "token" not in start.text
            assert "/download.apk" not in start.text
            session = app.state.share_session
            assert session is not None
            assert session.httpd.server_address[0] in {"::", "0.0.0.0"}
            listener_port = session.port
            assert listener_port not in {9000, app.state.preview_port}

            duplicate = client.post(f"/api/jobs/{JOB_ID}/share", headers=headers)
            assert duplicate.status_code == 409

            for address, expected_host in (
                ("192.168.1.12", "192.168.1.12"),
                ("fd12:3456::12", "[fd12:3456::12]"),
            ):
                qr = client.post(
                    "/api/share/qr",
                    headers=headers,
                    json={"shareId": payload["shareId"], "address": address},
                )
                assert qr.status_code == 200
                qr_data = qr.json()
                assert qr_data["url"].startswith(f"http://{expected_host}:{listener_port}/download.apk?")
                assert "<svg" in qr_data["svg"] and "<path" in qr_data["svg"]

            bad_address = client.post(
                "/api/share/qr",
                headers=headers,
                json={"shareId": payload["shareId"], "address": "fe80::1"},
            )
            assert bad_address.status_code == 404

            stopped = client.post("/api/share/stop", headers=headers, json={"shareId": payload["shareId"]})
            assert stopped.status_code == 200
            assert stopped.json() == {"stopped": True}
            assert app.state.share_session is None
            assert client.get("/api/share/status", headers=headers).json() == {"active": False}
            with pytest.raises(OSError):
                socket.create_connection(("127.0.0.1", listener_port), timeout=0.2)

            restarted = client.post(f"/api/jobs/{JOB_ID}/share", headers=headers)
            assert restarted.status_code == 201
            shutdown_session = app.state.share_session
            assert shutdown_session is not None
            shutdown_port = shutdown_session.port
            app.state.close_resources()
            assert app.state.share_session is None
            assert _connection_refused(shutdown_port)
    finally:
        app.state.close_resources()


def test_loopback_ui_api_preview_boundaries_and_no_cli_share_option(tmp_path: Path) -> None:
    with pytest.raises(C2AError, match="loopback"):
        create_app(host="0.0.0.0", port=9000, token=UI_TOKEN, storage_root=tmp_path / "ui")

    with pytest.raises(ValueError, match="loopback"):
        PreviewServer(
            "0.0.0.0",
            0,
            tmp_path,
            "http://127.0.0.1:9000",
            session_id="test-preview-session",
        )

    preview = PreviewServer(
        "127.0.0.1",
        0,
        tmp_path,
        "http://127.0.0.1:9000",
        session_id="test-preview-session",
    )
    preview.start()
    try:
        assert preview.httpd.server_address[0] == "127.0.0.1"
    finally:
        preview.close()

    with pytest.raises(SystemExit):
        _parser().parse_args(["build", "input.html", "--share"])
