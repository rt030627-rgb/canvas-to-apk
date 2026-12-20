"""Registration for authenticated toolchain and ADB setup routes."""
from __future__ import annotations

import secrets
import threading
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..errors import C2AError


def register_toolchain_routes(
    app: FastAPI,
    *,
    adb_module: Any,
    toolchain_module: Any,
    error: Callable[[str, str, int], JSONResponse],
    get_language: Callable[[], str],
    set_language: Callable[[str | None], Any],
    reset_language: Callable[[Any], None],
    translate: Callable[[str, str | None], str],
) -> None:
    def toolchain_snapshot() -> dict[str, Any]:
        status = toolchain_module.toolchain_status()
        with app.state.toolchain_lock:
            setup = dict(app.state.toolchain_setup) if app.state.toolchain_setup else None
        return {"toolchain": status, "setup": setup}

    @app.get("/api/toolchain/status")
    async def toolchain_status_route():
        return toolchain_snapshot()

    @app.get("/api/adb/status")
    async def adb_status_route():
        with app.state.adb_setup_lock:
            setup = dict(app.state.adb_setup) if app.state.adb_setup else None
        return {"adb": await run_in_threadpool(adb_module.status), "setup": setup}

    @app.post("/api/adb/setup", status_code=202)
    async def adb_setup_route(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            payload = {}
        try:
            adb_module.find_adb()
            return {"status": "skipped", "reason": "adb_already_available"}
        except C2AError:
            pass
        if not isinstance(payload, dict) or payload.get("accept_license") is not True:
            return error("E0600", "Explicit license and source consent is required before downloading managed Platform-Tools.", 403)
        setup_language = get_language()
        with app.state.adb_setup_lock:
            existing = app.state.adb_setup
            if existing and existing.get("status") in {"queued", "running"}:
                return {"id": existing["id"], "status": existing["status"]}
            setup_id = secrets.token_hex(16)
            app.state.adb_setup = {"id": setup_id, "status": "queued", "progress": 0, "message": "Preparing for installation…"}

        def update_adb_setup(**values: Any) -> None:
            with app.state.adb_setup_lock:
                if app.state.adb_setup and app.state.adb_setup.get("id") == setup_id:
                    app.state.adb_setup.update(values)

        def run_adb_setup() -> None:
            language_token = set_language(setup_language)
            update_adb_setup(status="running", message=translate("Checking the official installation files."))

            def on_progress(item: dict[str, Any]) -> None:
                update_adb_setup(
                    status="running",
                    progress=int(item.get("progress", 0)),
                    stage=str(item.get("stage", "")),
                    message=str(item.get("message", "Installing…")),
                )

            try:
                result = toolchain_module.setup_managed_adb(accept_licenses=True, progress=on_progress)
                update_adb_setup(
                    status="done",
                    progress=100,
                    message=translate("Official Android Platform-Tools are installed."),
                    result={"status": result.get("status"), "manifest": result.get("manifest")},
                )
            except C2AError as exc:
                update_adb_setup(status="error", message=translate(exc.msg, setup_language), error=exc.code)
            except Exception as exc:  # noqa: BLE001 - preserve visible setup state
                update_adb_setup(status="error", message=translate(f"An error occurred during installation: {type(exc).__name__}"), error="E0601")
            finally:
                reset_language(language_token)

        threading.Thread(target=run_adb_setup, name="c2a-adb-setup", daemon=True).start()
        return {"id": setup_id, "status": "queued"}

    @app.post("/api/toolchain/setup", status_code=202)
    async def toolchain_setup_route(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            payload = {}
        status = toolchain_module.toolchain_status()
        accept_licenses = isinstance(payload, dict) and payload.get("accept_licenses") is True
        if not status["ready"] and not accept_licenses:
            return error("E0600", "Explicit license and source consent is required before downloading the managed build tools.", 403)
        setup_language = get_language()
        with app.state.toolchain_lock:
            existing = app.state.toolchain_setup
            if existing and existing.get("status") in {"queued", "running"}:
                return {"id": existing["id"], "status": existing["status"]}
            setup_id = secrets.token_hex(16)
            app.state.toolchain_setup = {
                "id": setup_id,
                "status": "queued",
                "progress": 0,
                "message": "Preparing for installation…",
            }

        def update_setup(**values: Any) -> None:
            with app.state.toolchain_lock:
                if app.state.toolchain_setup and app.state.toolchain_setup.get("id") == setup_id:
                    app.state.toolchain_setup.update(values)

        def run_setup() -> None:
            language_token = set_language(setup_language)
            update_setup(status="running", message=translate("Checking for the official installation files."))

            def on_progress(item: dict[str, Any]) -> None:
                update_setup(
                    status="running",
                    progress=int(item.get("progress", 0)),
                    stage=str(item.get("stage", "")),
                    message=str(item.get("message", "Installing…")),
                )

            try:
                result = toolchain_module.setup_toolchain(accept_licenses=accept_licenses, progress=on_progress)
                update_setup(
                    status="done",
                    progress=100,
                    message=translate("The build tools are installed. You can now create an APK."),
                    result={"status": result.get("status"), "metadata": result.get("manifest")},
                )
            except C2AError as exc:
                update_setup(status="error", message=translate(exc.msg, setup_language), error=exc.code)
            except Exception as exc:  # noqa: BLE001 - preserve UI state for unexpected worker errors
                update_setup(status="error", message=translate(f"An error occurred during installation: {exc}"), error="E0001")
            finally:
                reset_language(language_token)

        threading.Thread(target=run_setup, name="c2a-toolchain-setup", daemon=True).start()
        return {"id": setup_id, "status": "queued"}
