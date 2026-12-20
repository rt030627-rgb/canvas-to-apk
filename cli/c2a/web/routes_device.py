"""Registration for the authenticated device build-plan route."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..errors import C2AError


def register_device_plan_routes(
    app: FastAPI,
    *,
    adb_module: Any,
    build_module: Any,
    toolchain_module: Any,
    error: Callable[[str, str, int], JSONResponse],
    read_uploaded_project: Callable[..., Any],
    options_from_payload: Callable[[Any], dict[str, Any]],
    max_html_bytes: Callable[[], int],
    token_hex: Callable[[int], str],
    now: Callable[[], float],
) -> None:
    @app.post("/api/device/plan")
    async def device_build_plan_route(request: Request):
        content_type = request.headers.get("content-type", "")
        form = None
        try:
            if content_type.startswith("application/json"):
                try:
                    payload = await request.json()
                except ValueError:
                    return error("E0104", "The device build request is invalid.", 422)
                if not isinstance(payload, dict) or not isinstance(payload.get("html"), str):
                    return error("E0104", "An HTML string and a selected device serial are required.", 422)
                html_bytes = payload["html"].encode("utf-8")
            elif content_type.startswith("multipart/form-data"):
                try:
                    form = await request.form()
                except (ValueError, RuntimeError):
                    return error("E0104", "The device build request is invalid.", 422)
                try:
                    uploaded_project = await read_uploaded_project(form, allow_unselected=False)
                    if uploaded_project is None:
                        raise C2AError("E0104", "A project ZIP or folder upload is required.", "Select a project ZIP or folder and an HTML entry file.")
                    project_data, _project_files, _zip_bytes = uploaded_project
                    if project_data.entry_path is None or project_data.entry_path not in project_data.files:
                        raise C2AError("E0104", "The selected project entry is invalid.", "Select an HTML entry file from the project.")
                    html_bytes = project_data.files[project_data.entry_path]

                    options_value = form.get("options", "{}")
                    if not isinstance(options_value, str):
                        raise C2AError("E0104", "Options must be a JSON object.", "Check the values in the options panel.")
                    try:
                        options_payload = json.loads(options_value)
                    except json.JSONDecodeError as exc:
                        raise C2AError("E0104", "The options JSON is invalid.", "Check the option values.") from exc

                    version_value = form.get("versionCode")
                    if version_value in (None, ""):
                        explicit_code = None
                    elif isinstance(version_value, str) and version_value.isascii() and version_value.isdecimal():
                        explicit_code = int(version_value)
                    else:
                        raise C2AError("E0104", "versionCode must be an integer.", "Specify a positive Android versionCode.")

                    allow_downgrade_value = form.get("allowDowngrade", "false")
                    run_after_install_value = form.get("runAfterInstall", "false")
                    if allow_downgrade_value not in {"true", "false"} or run_after_install_value not in {"true", "false"}:
                        raise C2AError("E0104", "Device install options must be booleans.", "Check the device install options.")
                    payload = {
                        "serial": form.get("serial"),
                        "name": form.get("name", ""),
                        "options": options_payload,
                        "versionCode": explicit_code,
                        "allowDowngrade": allow_downgrade_value == "true",
                        "runAfterInstall": run_after_install_value == "true",
                    }
                finally:
                    await form.close()
            else:
                return error("E0104", "The device build request format is not supported.", 415)

            if not toolchain_module.toolchain_status()["ready"]:
                return error("E0001", "The APK build tools are not ready.", 503)
            if len(html_bytes) > max_html_bytes():
                return error("E0703", "The HTML exceeds 30MB.", 413)
            serial = payload.get("serial")
            if not isinstance(serial, str) or not serial.strip():
                return error("E0104", "A selected device serial is required.", 422)
            name_value = payload.get("name", "")
            if name_value is not None and not isinstance(name_value, str):
                raise C2AError("E0104", "The app name is invalid.", "Enter a valid app name.")
            name = name_value.strip() if isinstance(name_value, str) else ""
            allow_downgrade = payload.get("allowDowngrade", False)
            run_after_install = payload.get("runAfterInstall", False)
            if type(allow_downgrade) is not bool or type(run_after_install) is not bool:
                return error("E0104", "Device install options must be booleans.", 422)

            options = options_from_payload(payload.get("options"))
            explicit_code = payload.get("versionCode")
            if explicit_code is not None:
                if (
                    isinstance(explicit_code, bool)
                    or not isinstance(explicit_code, int)
                    or not 1 <= explicit_code <= adb_module.MAX_ANDROID_VERSION_CODE
                ):
                    raise C2AError("E0104", "versionCode must be an integer.", "Specify a positive Android versionCode.")
                options["version_code"] = explicit_code
            options["dry_run"] = False
            options["write_sidecar"] = False
            input_file = app.state.storage_root / f".device-plan-{token_hex(16)}.html"
            input_file.write_bytes(html_bytes)
            try:
                build_options = build_module.BuildOptions(
                    input_path=str(input_file),
                    name=name or None,
                    out=str(app.state.storage_root / "plan-output"),
                    **options,
                )
                plan = await run_in_threadpool(
                    adb_module.plan_build,
                    build_options,
                    serial,
                    allow_downgrade=allow_downgrade,
                )
            finally:
                input_file.unlink(missing_ok=True)
            plan["runAfterInstall"] = run_after_install
            if plan["requiresDowngrade"] and not plan["allowDowngrade"]:
                return JSONResponse(
                    {"warning": {"code": "VERSION_DOWNGRADE"}, "plan": plan},
                    headers={"Cache-Control": "no-store"},
                )
            plan_id = token_hex(16)
            with app.state.device_plan_lock:
                current_time = now()
                for stale_id, stale_plan in list(app.state.device_plans.items()):
                    if current_time - float(stale_plan.get("createdAt", 0)) > 300:
                        app.state.device_plans.pop(stale_id, None)
                if len(app.state.device_plans) >= 64:
                    oldest_id = min(
                        app.state.device_plans,
                        key=lambda item: float(app.state.device_plans[item].get("createdAt", 0)),
                    )
                    app.state.device_plans.pop(oldest_id, None)
                app.state.device_plans[plan_id] = plan
            return JSONResponse(
                {"planId": plan_id, "plan": plan, "requiresConfirmation": True},
                headers={"Cache-Control": "no-store"},
            )
        except C2AError as exc:
            return error(exc.code, exc.msg, 409 if exc.code.startswith("E06") or exc.code == "E0504" else 422)
        except OSError as exc:
            return error("E0001", f"Could not prepare the device build plan: {type(exc).__name__}.", 500)
