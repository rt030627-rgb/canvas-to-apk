"""FastAPI app for c2a's local web UI and authenticated API."""
from __future__ import annotations

import json
import secrets
import socket
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)

from .. import __version__
from .. import toolchain as toolchain_module
from ..errors import C2AError
from ..paths import template_apk
from .guide import guide_payload, template_apk_metadata
from .guide import image_path as guide_image_path
from .jobs import MAX_HTML_BYTES, JobManager, report_summary

SESSION_COOKIE = "c2a_sess"
STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_ICON_BYTES = 8 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_HTML_BYTES + MAX_ICON_BYTES + 1024 * 1024
_ALLOWED_OPTIONS = {
    "slug",
    "fresh_package",
    "package_salt",
    "bg",
    "fg",
    "emoji",
    "glyph",
    "orientation",
    "safe",
    "zoom",
    "dark",
    "selectable",
    "select_scope",
    "jsx",
    "transpiler",
    "strict_jsx",
    "allow_multifile",
    "version_name",
    "react",
    "react_version",
    "icon_fit",
    "no_backup",
    "strict",
    "strict_runtime",
    "strict_imports",
}


def lan_ips() -> set[str]:
    ips: set[str] = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, type=socket.SOCK_STREAM):
            ips.add(info[4][0].split("%", 1)[0])
    except OSError:
        pass
    return {ip for ip in ips if not ip.startswith("127.") and ip != "::1"}


def build_allowed_hosts(host: str, port: int) -> set[str]:
    """Build Host allow-list from the actual bind address and port (R6)."""
    hosts = {"localhost", "127.0.0.1", "[::1]"}
    normalized = host.strip().lower()
    if normalized in {"0.0.0.0", "::"}:
        hosts.update(f"[{ip}]" if ":" in ip else ip for ip in lan_ips())
    elif normalized not in {"127.0.0.1", "::1", "localhost"}:
        hosts.add(f"[{normalized}]" if ":" in normalized and not normalized.startswith("[") else normalized)
    return {f"{item}:{port}" for item in hosts}


def _error(code: str, detail: str, status_code: int) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail}, status_code=status_code)


def _options_from_payload(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise C2AError("E0104", "옵션은 JSON 객체여야 합니다", "옵션 패널의 값을 확인하세요")
    unexpected = set(value) - _ALLOWED_OPTIONS
    if unexpected:
        raise C2AError("E0104", f"지원하지 않는 옵션: {', '.join(sorted(unexpected))}", "P1 build 옵션만 지정하세요")
    options = dict(value)
    if "select_scope" in options:
        if not isinstance(options["select_scope"], list) or not all(isinstance(item, str) for item in options["select_scope"]):
            raise C2AError("E0104", "select_scope는 문자열 배열이어야 합니다", "옵션 값을 확인하세요")
        options["select_scope"] = tuple(options["select_scope"])
    return options


def _validate_icon_sources(options: dict[str, Any], *, icon_uploaded: bool) -> None:
    sources = [name for name in ("emoji", "glyph") if options.get(name) is not None]
    if icon_uploaded:
        sources.append("icon")
    if len(sources) > 1:
        raise C2AError(
            "E0104",
            "아이콘 입력은 파일, 이모지, 글리프 중 하나만 선택할 수 있습니다",
            "아이콘 파일·이모지·글리프 중 하나만 지정하세요",
        )


def _ui_csp(host: str, preview_port: int = 8788) -> str:
    authority_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    preview_origin = f"http://{authority_host}:{preview_port}"
    return (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        f"connect-src 'self' {preview_origin}; "
        f"frame-src {preview_origin}; "
        "frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )


def create_app(
    *,
    host: str = "127.0.0.1",
    port: int = 8787,
    preview_port: int = 8788,
    token: str | None = None,
    storage_root: Path | None = None,
    job_manager: JobManager | None = None,
) -> FastAPI:
    app = FastAPI(title="c2a local web", docs_url=None, redoc_url=None, openapi_url=None)
    tempdir: tempfile.TemporaryDirectory[str] | None = None
    if job_manager is not None:
        storage_root = job_manager.storage_root
    elif storage_root is None:
        tempdir = tempfile.TemporaryDirectory(prefix="c2a-serve-")
        storage_root = Path(tempdir.name)
    else:
        Path(storage_root).mkdir(parents=True, exist_ok=True)
    app.state.tempdir = tempdir
    app.state.storage_root = Path(storage_root).resolve()
    app.state.jobs = job_manager or JobManager(app.state.storage_root)
    app.state.token = token or secrets.token_urlsafe(24)
    app.state.session_id = secrets.token_urlsafe(32)
    app.state.allowed_hosts = build_allowed_hosts(host, port)
    app.state.bind_host = host.strip().lower()
    app.state.port = port
    app.state.preview_port = preview_port
    app.state.toolchain_lock = threading.Lock()
    app.state.toolchain_setup: dict[str, Any] | None = None

    def close_resources() -> None:
        app.state.jobs.close()
        if app.state.tempdir is not None:
            app.state.tempdir.cleanup()

    app.router.add_event_handler("shutdown", close_resources)

    @app.middleware("http")
    async def guard_api(request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        host_header = request.headers.get("host", "").lower()
        if host_header not in app.state.allowed_hosts:
            return _error("E0006", "host", 403)
        origin = request.headers.get("origin")
        site = request.headers.get("sec-fetch-site")
        expected_origin = f"http://{host_header}"
        if (origin is not None and origin != expected_origin) or (site is not None and site != "same-origin"):
            return _error("E0007", "origin", 403)
        auth = request.headers.get("authorization", "")
        scheme, _, bearer = auth.partition(" ")
        bearer_ok = scheme.lower() == "bearer" and bool(bearer) and secrets.compare_digest(bearer, app.state.token)
        cookie = request.cookies.get(SESSION_COOKIE, "")
        cookie_ok = bool(cookie) and secrets.compare_digest(cookie, app.state.session_id)
        if not (cookie_ok or bearer_ok):
            return _error("E0008", "token", 401)
        return await call_next(request)

    @app.get("/")
    async def index(request: Request, t: str | None = None):
        if t and secrets.compare_digest(t, app.state.token):
            response = RedirectResponse(url="/", status_code=303)
            response.set_cookie(
                SESSION_COOKIE,
                app.state.session_id,
                httponly=True,
                samesite="lax",
                path="/",
            )
            response.headers["Cache-Control"] = "no-store"
            return response
        response = FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")
        ui_host = request.url.hostname or "127.0.0.1"
        response.headers["Content-Security-Policy"] = _ui_csp(ui_host, app.state.preview_port)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/guide/images/{filename}")
    async def guide_image(filename: str):
        path = guide_image_path(filename)
        if path is None:
            return JSONResponse({"error": "E0001", "detail": "guide image not found"}, status_code=404)
        return FileResponse(path, headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/guide")
    async def installation_guide_data():
        try:
            apk_metadata = template_apk_metadata()
        except (C2AError, OSError, ValueError, KeyError, zipfile.BadZipFile):
            apk_metadata = None
        return guide_payload(
            bind_host=app.state.bind_host,
            port=app.state.port,
            preview_port=app.state.preview_port,
            token=app.state.token,
            lan_addresses=lan_ips(),
            apk_metadata=apk_metadata,
        )

    @app.get("/api/health")
    async def health():
        try:
            template_apk()
            template_state = "ok"
        except C2AError:
            template_state = "missing"
        return {
            "ok": template_state == "ok",
            "version": __version__,
            "engine": "c",
            "template": template_state,
            "toolchainReady": toolchain_module.toolchain_status()["ready"],
        }

    def toolchain_snapshot() -> dict[str, Any]:
        status = toolchain_module.toolchain_status()
        with app.state.toolchain_lock:
            setup = dict(app.state.toolchain_setup) if app.state.toolchain_setup else None
        return {"toolchain": status, "setup": setup}

    @app.get("/api/toolchain/status")
    async def toolchain_status_route():
        return toolchain_snapshot()

    @app.post("/api/toolchain/setup", status_code=202)
    async def toolchain_setup_route():
        with app.state.toolchain_lock:
            existing = app.state.toolchain_setup
            if existing and existing.get("status") in {"queued", "running"}:
                return {"id": existing["id"], "status": existing["status"]}
            setup_id = secrets.token_hex(16)
            app.state.toolchain_setup = {
                "id": setup_id,
                "status": "queued",
                "progress": 0,
                "message": "설치 준비 중…",
            }

        def update_setup(**values: Any) -> None:
            with app.state.toolchain_lock:
                if app.state.toolchain_setup and app.state.toolchain_setup.get("id") == setup_id:
                    app.state.toolchain_setup.update(values)

        def run_setup() -> None:
            update_setup(status="running", message="공식 설치 파일을 확인하고 있습니다.")

            def on_progress(item: dict[str, Any]) -> None:
                update_setup(
                    status="running",
                    progress=int(item.get("progress", 0)),
                    stage=str(item.get("stage", "")),
                    message=str(item.get("message", "설치 중…")),
                )

            try:
                result = toolchain_module.setup_toolchain(progress=on_progress)
                update_setup(
                    status="done",
                    progress=100,
                    message="빌드 도구 설치가 끝났습니다. 이제 APK를 만들 수 있습니다.",
                    result={"status": result.get("status"), "metadata": result.get("manifest")},
                )
            except C2AError as exc:
                update_setup(status="error", message=exc.msg, error=exc.code)
            except Exception as exc:  # noqa: BLE001 - preserve UI state for unexpected worker errors
                update_setup(status="error", message=f"설치 중 오류가 발생했습니다: {exc}", error="E0001")

        threading.Thread(target=run_setup, name="c2a-toolchain-setup", daemon=True).start()
        return {"id": setup_id, "status": "queued"}

    @app.post("/api/jobs", status_code=202)
    async def create_job(request: Request):
        if not toolchain_module.toolchain_status()["ready"]:
            return _error("E0001", "APK 제작 도구가 준비되지 않았습니다. 상단의 자동 설치 버튼을 눌러 주세요.", 503)
        content_type = request.headers.get("content-type", "")
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > MAX_REQUEST_BYTES:
                    return _error("E0703", "request too large", 413)
            except ValueError:
                return _error("E0104", "content-length", 400)
        html_bytes: bytes
        name: str
        options: dict[str, Any]
        icon_bytes: bytes | None = None
        icon_suffix = ".png"
        try:
            if content_type.startswith("application/json"):
                payload = await request.json()
                if not isinstance(payload, dict):
                    raise C2AError("E0104", "JSON 요청은 객체여야 합니다", "html과 name을 지정하세요")
                html = payload.get("html")
                if not isinstance(html, str):
                    raise C2AError("E0104", "HTML 문자열이 필요합니다", "붙여넣은 HTML을 확인하세요")
                html_bytes = html.encode("utf-8")
                if len(html_bytes) > MAX_HTML_BYTES:
                    return _error("E0703", "HTML이 30MB를 초과합니다", 413)
                name_value = payload.get("name")
                name = name_value.strip() if isinstance(name_value, str) else ""
                options = _options_from_payload(payload.get("options"))
            elif content_type.startswith("multipart/form-data"):
                form = await request.form()
                upload = form.get("file")
                pasted_html = form.get("html")
                if upload is not None and hasattr(upload, "read"):
                    filename = str(getattr(upload, "filename", "") or "").lower()
                    if Path(filename).suffix not in {".html", ".htm"}:
                        raise C2AError("E0104", "HTML 파일 형식이 아닙니다", ".html 또는 .htm 파일을 선택하세요")
                    html_bytes = await upload.read(MAX_HTML_BYTES + 1)
                elif isinstance(pasted_html, str):
                    html_bytes = pasted_html.encode("utf-8")
                else:
                    raise C2AError("E0104", "HTML 파일 또는 붙여넣은 HTML이 필요합니다", "단일 .html/.htm 파일을 선택하거나 HTML 전체를 붙여넣으세요")
                if len(html_bytes) > MAX_HTML_BYTES:
                    return _error("E0703", "HTML이 30MB를 초과합니다", 413)
                name_value = form.get("name", "")
                name = name_value.strip() if isinstance(name_value, str) else ""
                options_raw = form.get("options", "{}")
                try:
                    options = _options_from_payload(json.loads(options_raw))
                except (TypeError, json.JSONDecodeError) as exc:
                    raise C2AError("E0104", "options JSON이 올바르지 않습니다", "옵션 값을 확인하세요") from exc
                icon_upload = form.get("icon")
                if icon_upload is not None and hasattr(icon_upload, "read"):
                    icon_name = str(getattr(icon_upload, "filename", "") or "").lower()
                    icon_suffix = Path(icon_name).suffix
                    if icon_suffix not in {".png", ".jpg", ".jpeg"}:
                        raise C2AError("E0104", "아이콘 파일 형식이 아닙니다", "PNG 또는 JPEG를 선택하세요")
                    icon_bytes = await icon_upload.read(MAX_ICON_BYTES + 1)
                    if len(icon_bytes) > MAX_ICON_BYTES:
                        return _error("E0703", "아이콘 파일이 8MB를 초과합니다", 413)
            else:
                return _error("E0104", "지원하지 않는 요청 형식입니다", 415)
            _validate_icon_sources(options, icon_uploaded=icon_bytes is not None)
            if not name:
                name = "Canvas App"
            job = app.state.jobs.submit(
                html_bytes=html_bytes,
                name=name,
                options=options,
                icon_bytes=icon_bytes,
                icon_suffix=icon_suffix,
            )
            return {"id": job.id, "status": "queued"}
        except C2AError as exc:
            status_code = 429 if exc.code == "E0701" else 422
            return _error(exc.code, exc.msg, status_code)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return _error("E0104", str(exc), 422)

    def get_job_or_error(job_id: str):
        if len(job_id) != 32 or any(char not in "0123456789abcdef" for char in job_id):
            return None, _error("E0001", "job id", 404)
        job = app.state.jobs.get(job_id)
        if job is None:
            return None, _error("E0001", "job not found", 404)
        return job, None

    @app.get("/api/jobs/{job_id}")
    async def job_status(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        return app.state.jobs.snapshot(job)

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: str):
        _job, failure = get_job_or_error(job_id)
        if failure:
            return failure

        async def stream_events():
            offset = 0
            while True:
                items, terminal = await __import__("asyncio").to_thread(app.state.jobs.events_since, job_id, offset, 15.0)
                if not items and not terminal:
                    yield ": keep-alive\n\n"
                    continue
                for item in items:
                    offset += 1
                    event = item.get("event", "step")
                    data = json.dumps({key: val for key, val in item.items() if key != "event"}, ensure_ascii=False)
                    yield f"event: {event}\ndata: {data}\n\n"
                if terminal:
                    break

        return StreamingResponse(
            stream_events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/jobs/{job_id}/report")
    async def job_report(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        if job.status == "error":
            return JSONResponse({"error": job.error}, status_code=409)
        if job.report is None:
            return _error("E0001", "report not ready", 409)
        return report_summary(job.report)

    @app.get("/api/jobs/{job_id}/apk")
    async def job_apk(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        if job.status != "done" or job.apk_path is None or not job.apk_path.is_file():
            return _error("E0001", "APK not ready", 409)
        package = str((job.report or {}).get("build", {}).get("package", "c2a-app"))
        path = job.apk_path
        filename = f"{package}.apk"

        def stream_apk():
            with path.open("rb") as stream:
                while chunk := stream.read(64 * 1024):
                    yield chunk

        return StreamingResponse(
            stream_apk(),
            media_type="application/vnd.android.package-archive",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Accept-Ranges": "none",
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    return app
