"""Registration for authenticated APK job and phone-share routes."""
from __future__ import annotations

import json
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ..errors import C2AError


def register_jobs_routes(
    app: FastAPI,
    *,
    error: Callable[[str, str, int], JSONResponse],
    translate: Callable[[str], str],
    options_from_payload: Callable[[Any], dict[str, Any]],
    validate_icon_sources: Callable[..., None],
    read_uploaded_project: Callable[..., Any],
    max_html_bytes: Callable[[], int],
    max_request_bytes: Callable[[], int],
    max_icon_bytes: Callable[[], int],
    get_toolchain_module: Callable[[], Any],
    report_summary: Callable[..., Any],
    lan_ips: Callable[[], set[str]],
    eligible_lan_addresses: Callable[[set[str]], set[str]],
    preferred_lan_ip: Callable[..., str | None],
    lan_share_session: Callable[..., Any],
    get_language: Callable[[], str],
    set_language: Callable[[str | None], Any],
    reset_language: Callable[[Any], None],
    stop_share: Callable[[str | None], bool],
    profiles_module: Any,
) -> None:
    @app.post("/api/jobs", status_code=202)
    async def create_job(request: Request):
        job_language = get_language()
        body_language_token = None
        if not get_toolchain_module().toolchain_status()["ready"]:
            return error("E0001", "The APK build tools are not ready. Click the automatic installation button at the top.", 503)
        content_type = request.headers.get("content-type", "")
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > max_request_bytes():
                    return error("E0703", "request too large", 413)
            except ValueError:
                return error("E0104", "content-length", 400)
        html_bytes: bytes | None = None
        project_files: dict[str, bytes] | None = None
        zip_bytes: bytes | None = None
        entry_path: str | None = None
        name: str
        options: dict[str, Any]
        icon_bytes: bytes | None = None
        icon_suffix = ".png"
        device_plan_id: str | None = None
        device_confirm = False
        try:
            if content_type.startswith("application/json"):
                payload = await request.json()
                if not isinstance(payload, dict):
                    raise C2AError("E0104", "The JSON request must be an object.", "Specify html and name.")
                body_language = payload.get("lang")
                if (
                    isinstance(body_language, str)
                    and request.query_params.get("lang") is None
                    and request.headers.get("x-c2a-lang") is None
                ):
                    body_language_token = set_language(body_language)
                    job_language = get_language()
                html = payload.get("html")
                if not isinstance(html, str):
                    raise C2AError("E0104", "An HTML string is required.", "Check the pasted HTML.")
                html_bytes = html.encode("utf-8")
                if len(html_bytes) > max_html_bytes():
                    return error("E0703", "The HTML exceeds 30MB.", 413)
                name_value = payload.get("name")
                name = name_value.strip() if isinstance(name_value, str) else ""
                options = options_from_payload(payload.get("options"))
                device_plan_id = payload.get("devicePlanId") if isinstance(payload.get("devicePlanId"), str) else None
                device_confirm = payload.get("deviceConfirm") is True
            elif content_type.startswith("multipart/form-data"):
                form = await request.form()
                body_language = form.get("lang")
                if (
                    isinstance(body_language, str)
                    and request.query_params.get("lang") is None
                    and request.headers.get("x-c2a-lang") is None
                ):
                    body_language_token = set_language(body_language)
                    job_language = get_language()
                uploaded_project = await read_uploaded_project(form, allow_unselected=False)
                if uploaded_project is not None:
                    project_data, project_files, zip_bytes = uploaded_project
                    entry_path = project_data.entry_path
                else:
                    upload = form.get("file")
                    pasted_html = form.get("html")
                    if upload is not None and hasattr(upload, "read"):
                        filename = str(getattr(upload, "filename", "") or "").lower()
                        if Path(filename).suffix not in {".html", ".htm"}:
                            raise C2AError("E0104", "The file is not an HTML file.", "Select an .html or .htm file.")
                        html_bytes = await upload.read(max_html_bytes() + 1)
                    elif isinstance(pasted_html, str):
                        html_bytes = pasted_html.encode("utf-8")
                    else:
                        raise C2AError("E0104", "An HTML file or pasted HTML is required.", "Select a single .html/.htm file or paste the complete HTML.")
                    if len(html_bytes) > max_html_bytes():
                        return error("E0703", "The HTML exceeds 30MB.", 413)
                name_value = form.get("name", "")
                name = name_value.strip() if isinstance(name_value, str) else ""
                device_plan_value = form.get("devicePlanId")
                device_plan_id = str(device_plan_value) if device_plan_value else None
                device_confirm = form.get("deviceConfirm") == "true"
                options_raw = form.get("options", "{}")
                try:
                    options = options_from_payload(json.loads(options_raw))
                except (TypeError, json.JSONDecodeError) as exc:
                    raise C2AError("E0104", "The options JSON is invalid.", "Check the option values.") from exc
                icon_upload = form.get("icon")
                if icon_upload is not None and hasattr(icon_upload, "read"):
                    icon_name = str(getattr(icon_upload, "filename", "") or "").lower()
                    icon_suffix = Path(icon_name).suffix
                    if icon_suffix not in {".png", ".jpg", ".jpeg"}:
                        raise C2AError("E0104", "The file is not a supported icon format.", "Select a PNG or JPEG file.")
                    icon_bytes = await icon_upload.read(max_icon_bytes() + 1)
                    if len(icon_bytes) > max_icon_bytes():
                        return error("E0703", "The icon file exceeds 8MB.", 413)
            else:
                return error("E0104", "The request format is not supported.", 415)
            validate_icon_sources(options, icon_uploaded=icon_bytes is not None)
            device_plan = None
            if device_plan_id is not None:
                if len(device_plan_id) != 32 or any(char not in "0123456789abcdef" for char in device_plan_id):
                    raise C2AError("E0618", "The device build plan is invalid.", "Refresh the device and confirm the build/install plan again.")
                if not device_confirm:
                    raise C2AError("E0619", "The device build/install action was not confirmed.", "Confirm the selected device and versionCode before submitting the job.")
                with app.state.device_plan_lock:
                    candidate = app.state.device_plans.get(device_plan_id)
                    if candidate is None or time.time() - float(candidate.get("createdAt", 0)) > 300:
                        raise C2AError("E0618", "The device build plan has expired.", "Refresh the device and confirm the build/install plan again.")
                    if candidate.get("requiresDowngrade") and not candidate.get("allowDowngrade"):
                        raise C2AError("E0619", "VERSION_DOWNGRADE", "Enable and explicitly confirm the downgrade option, or choose a higher versionCode.")
                    device_plan = dict(candidate)
                    app.state.device_plans.pop(device_plan_id, None)
                device_plan["confirmed"] = True
                options["version_code"] = int(device_plan["versionCode"])
            job = app.state.jobs.submit(
                html_bytes=html_bytes,
                name=name,
                options=options,
                project_files=project_files,
                zip_bytes=zip_bytes,
                entry=entry_path,
                icon_bytes=icon_bytes,
                icon_suffix=icon_suffix,
                lang=job_language,
                device_plan=device_plan,
            )
            return {"id": job.id, "status": "queued"}
        except C2AError as exc:
            status_code = 429 if exc.code == "E0701" else 422
            return error(exc.code, translate(exc.msg, job_language), status_code)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return error("E0104", translate(str(exc), job_language), 422)
        finally:
            if body_language_token is not None:
                reset_language(body_language_token)

    def get_job_or_error(job_id: str):
        if len(job_id) != 32 or any(char not in "0123456789abcdef" for char in job_id):
            return None, error("E0001", "job id", 404)
        job = app.state.jobs.get(job_id)
        if job is None:
            return None, error("E0001", "job not found", 404)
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
            return error("E0001", "report not ready", 409)
        return report_summary(job.report, language=job.lang)

    @app.post("/api/jobs/{job_id}/share", status_code=201)
    async def start_phone_share(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        if job.status != "done" or job.apk_path is None or not job.apk_path.is_file():
            return error("E0001", "The APK is not ready to share.", 409)
        addresses = eligible_lan_addresses(lan_ips())
        if not addresses:
            return error("E0001", "No supported LAN address is available.", 409)
        with app.state.share_lock:
            existing = app.state.share_session
            if existing is not None and existing.is_active:
                return error("E0001", "A phone-download share session is already active.", 409)
            if existing is not None:
                app.state.share_session = None
                existing.close()
            preferred = preferred_lan_ip(addresses)
            build_info = (job.report or {}).get("build", {})
            if not isinstance(build_info, dict):
                build_info = {}
            app_name = str(build_info.get("name") or getattr(job, "name", "c2a-app"))
            try:
                session = lan_share_session(job.apk_path, app_name, addresses, preferred)
            except (OSError, ValueError):
                return error("E0001", "Could not start the temporary download share.", 503)
            app.state.share_session = session
        return JSONResponse(
            {
                "shareId": session.share_id,
                "addresses": session.addresses,
                "preferredAddress": session.preferred_ip,
            },
            status_code=201,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/share/status")
    async def phone_share_status():
        with app.state.share_lock:
            session = app.state.share_session
            if session is None or not session.is_active:
                return JSONResponse(
                    {"active": False},
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
                )
            status = {
                "active": True,
                "shareId": session.share_id,
                "addresses": session.addresses,
                "preferredAddress": session.preferred_ip,
            }
        return JSONResponse(
            status,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.post("/api/share/qr")
    async def phone_share_qr(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            return error("E0104", "The share request is invalid.", 422)
        if not isinstance(payload, dict):
            return error("E0104", "The share request is invalid.", 422)
        share_id = payload.get("shareId")
        address = payload.get("address")
        if not isinstance(share_id, str) or not isinstance(address, str):
            return error("E0104", "The share request is invalid.", 422)
        with app.state.share_lock:
            session = app.state.share_session
            if (
                session is None
                or not session.is_active
                or not secrets.compare_digest(session.share_id, share_id)
            ):
                return error("E0001", "The share session is no longer active.", 404)
            try:
                url, svg = session.qr_for(address)
            except ValueError:
                return error(
                    "E0001",
                    "The selected network address is not available in this share session.",
                    404,
                )
        return JSONResponse(
            {"url": url, "svg": svg},
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.post("/api/share/stop")
    async def stop_phone_share(request: Request):
        try:
            payload = await request.json()
        except ValueError:
            return error("E0104", "The share request is invalid.", 422)
        share_id = payload.get("shareId") if isinstance(payload, dict) else None
        if not isinstance(share_id, str) or not stop_share(share_id):
            return error("E0001", "The share session is no longer active.", 404)
        return JSONResponse(
            {"stopped": True},
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/jobs/{job_id}/apk")
    async def job_apk(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        if job.status != "done" or job.apk_path is None or not job.apk_path.is_file():
            return error("E0001", "APK not ready", 409)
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

    @app.get("/api/jobs/{job_id}/sidecar")
    async def job_sidecar(job_id: str):
        job, failure = get_job_or_error(job_id)
        if failure:
            return failure
        profile_id = str((job.report or {}).get("build", {}).get("profileId") or "")
        profile = profiles_module.get_profile(profile_id) if profile_id else None
        if job.status != "done" or profile is None:
            return error("E0001", "Profile sidecar not ready", 409)
        filename = "input.html.c2a.json"
        return JSONResponse(
            profiles_module.sidecar_for(profile),
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
