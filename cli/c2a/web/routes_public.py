"""Registration for c2a web UI and low-coupling public API routes."""
from __future__ import annotations

import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from ..errors import C2AError


def register_public_routes(
    app: FastAPI,
    *,
    session_cookie: str,
    compare_digest: Callable[[str, str], bool],
    static_dir: Path,
    ui_csp: Callable[[str, int], str],
    error: Callable[[str, str, int], JSONResponse],
    template_apk: Callable[[], Any],
    template_apk_metadata: Callable[[], Any],
    guide_payload: Callable[..., Any],
    guide_image_path: Callable[[str], Path | None],
    version: str,
    toolchain_module: Any,
    get_language: Callable[[], str],
    write_persisted_language: Callable[[str], Any],
    read_ui_scale_setting: Callable[[], int],
    write_ui_scale_setting: Callable[[int], Any],
    profiles_module: Any,
) -> None:
    @app.get("/")
    async def index(request: Request, t: str | None = None):
        if t and compare_digest(t, app.state.token):
            language = request.query_params.get("lang")
            redirect_params = []
            if language in {"en", "ko"}:
                redirect_params.append(f"lang={language}")
            if request.query_params.get("desktop") == "1":
                redirect_params.append("desktop=1")
            redirect_url = "/?" + "&".join(redirect_params) if redirect_params else "/"
            response = RedirectResponse(url=redirect_url, status_code=303)
            response.set_cookie(
                session_cookie,
                app.state.session_id,
                httponly=True,
                samesite="lax",
                path="/",
            )
            response.headers["Cache-Control"] = "no-store"
            return response
        response = FileResponse(static_dir / "index.html", media_type="text/html; charset=utf-8")
        ui_host = request.url.hostname or "127.0.0.1"
        response.headers["Content-Security-Policy"] = ui_csp(ui_host, app.state.preview_port)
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
            "version": version,
            "engine": "c",
            "template": template_state,
            "toolchainReady": toolchain_module.toolchain_status()["ready"],
        }

    @app.get("/api/language")
    async def get_language_route():
        return {"language": get_language()}

    @app.post("/api/language")
    async def set_language_route(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            return error("E0104", "Check the option values.", 422)
        if not isinstance(payload, dict):
            return error("E0104", "Check the option values.", 422)
        language = payload.get("language")
        if not isinstance(language, str) or language not in {"en", "ko"}:
            return error("E0104", "Check the option values.", 422)
        try:
            write_persisted_language(language)
        except (C2AError, OSError):
            return error("E0501", "Check the file permissions of C2A_HOME.", 500)
        return {"language": language}

    @app.get("/api/ui-scale")
    async def get_ui_scale_route():
        return {"scale": read_ui_scale_setting()}

    @app.post("/api/ui-scale")
    async def set_ui_scale_route(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            return error("E0104", "Check the option values.", 422)
        scale = payload.get("scale") if isinstance(payload, dict) else None
        if type(scale) is not int or scale not in {50, 75, 100}:
            return error("E0104", "UI scale must be 50, 75, or 100.", 422)
        try:
            write_ui_scale_setting(scale)
        except (C2AError, OSError):
            return error("E0501", "Check the file permissions of C2A_HOME.", 500)
        return {"scale": scale}

    @app.get("/api/profiles")
    async def list_profiles_route():
        try:
            profiles = profiles_module.list_profiles()
            candidates = profiles_module.recovery_candidates() if not profiles else []
        except C2AError as exc:
            return error(exc.code, exc.msg, 409)
        return {"schemaVersion": profiles_module.SCHEMA_VERSION, "profiles": profiles, "recoveryCandidates": candidates}

    @app.post("/api/profiles/import")
    async def import_profile_route(request: Request):
        try:
            value = await request.json()
            profile = profiles_module.import_sidecar(value)
        except C2AError as exc:
            return error(exc.code, exc.msg, 409)
        except (ValueError, TypeError, UnicodeDecodeError):
            return error("E0104", "The profile sidecar JSON is invalid.", 422)
        return {"profile": profile}

    @app.post("/api/profiles/recover")
    async def recover_profile_route(request: Request):
        try:
            value = await request.json()
        except ValueError:
            return error("E0104", "The recovery request is invalid.", 422)
        if not isinstance(value, dict) or value.get("confirm") is not True or not isinstance(value.get("package_id"), str):
            return error("E0104", "Explicitly confirm one exact recovery candidate.", 422)
        try:
            if profiles_module.registry_path().exists() and profiles_module.list_profiles():
                return error("E0504", "The profile registry already contains records.", 409)
            candidate = next((item for item in profiles_module.recovery_candidates() if item["package_id"] == value["package_id"]), None)
            if candidate is None:
                return error("E0504", "No exact state/certificate recovery candidate matches this package.", 409)
            name = value.get("display_name")
            if not isinstance(name, str) or not name.strip():
                name = candidate["display_name"]
            profile = profiles_module.create_profile(candidate["package_id"], name)
        except C2AError as exc:
            return error(exc.code, exc.msg, 409)
        return {"profile": profile, "certificateSha256": candidate["cert_sha256"]}
