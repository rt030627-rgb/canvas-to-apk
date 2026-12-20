"""Registration for authenticated desktop export routes."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from ..errors import C2AError


def register_desktop_routes(
    app: FastAPI,
    *,
    error: Callable[[str, str, int], JSONResponse],
    translate: Callable[[str], str],
    read_uploaded_project: Callable[..., Any],
    max_icon_bytes: int,
) -> None:
    def desktop_job_or_error(job_id: str):
        if len(job_id) != 32 or any(char not in "0123456789abcdef" for char in job_id):
            return None, error("E0001", "job id", 404)
        job = app.state.desktop_jobs.get(job_id)
        if job is None:
            return None, error("E0001", "job not found", 404)
        return job, None

    @app.post("/api/desktop/jobs", status_code=202)
    async def create_desktop_job(request: Request):
        content_type = request.headers.get("content-type", "")
        html: str | None = None
        project_files = None
        entry_path = None
        icon_bytes = None
        offline_bundle = False
        font_failure_policy = "strict"
        transparent = False
        always_on_top = False
        frameless = False
        if content_type.startswith("application/json"):
            try:
                payload = await request.json()
            except (ValueError, UnicodeDecodeError):
                return error("E0104", "The desktop request JSON is invalid.", 400)
            if not isinstance(payload, dict):
                return error("E0104", "The desktop request must be an object.", 422)
        elif content_type.startswith("multipart/form-data"):
            try:
                form = await request.form()
                uploaded = await read_uploaded_project(form, allow_unselected=False)
            except C2AError as exc:
                return error(exc.code, translate(exc.msg), 413 if exc.code == "E0703" else 422)
            if uploaded is not None:
                project_data, _folder_files, _zip_bytes = uploaded
                project_files = project_data.files
                entry_path = project_data.entry_path
            else:
                value = form.get("html")
                html = value if isinstance(value, str) else None
            name = form.get("name")
            desktop_id = form.get("desktop_id")
            platform = form.get("platform")
            output_format = form.get("format")
            lang = form.get("lang")
            offline_value = form.get("offline_bundle", "false")
            if offline_value not in {"true", "false"}:
                return error("E0104", "offline_bundle must be a boolean.", 422)
            offline_bundle = offline_value == "true"
            font_failure_policy = form.get("font_failure_policy", "strict")
            window_options = {}
            for key in ("transparent", "always_on_top", "frameless"):
                value = form.get(key, "false")
                if not isinstance(value, str) or value not in {"true", "false"}:
                    return error("E0104", f"{key} must be a boolean.", 422)
                window_options[key] = value == "true"
            transparent = window_options["transparent"]
            always_on_top = window_options["always_on_top"]
            frameless = window_options["frameless"]
            icon_upload = form.get("icon")
            if icon_upload is not None and hasattr(icon_upload, "read"):
                icon_bytes = await icon_upload.read(max_icon_bytes + 1)
                if len(icon_bytes) > max_icon_bytes:
                    return error("E0703", "The icon file exceeds 8MB.", 413)
            payload = None
        else:
            return error("E0104", "The desktop request format is not supported.", 415)
        if payload is not None:
            html = payload.get("html")
            name = payload.get("name")
            desktop_id = payload.get("desktop_id")
            platform = payload.get("platform")
            output_format = payload.get("format")
            lang = payload.get("lang")
            offline_bundle = payload.get("offline_bundle", False)
            if type(offline_bundle) is not bool:
                return error("E0104", "offline_bundle must be a boolean.", 422)
            font_failure_policy = payload.get("font_failure_policy", "strict")
            window_options = {}
            for key in ("transparent", "always_on_top", "frameless"):
                value = payload.get(key, False)
                if type(value) is not bool:
                    return error("E0104", f"{key} must be a boolean.", 422)
                window_options[key] = value
            transparent = window_options["transparent"]
            always_on_top = window_options["always_on_top"]
            frameless = window_options["frameless"]
        if (
            not isinstance(font_failure_policy, str)
            or font_failure_policy not in {"strict", "warn-fallback"}
        ):
            return error("E0104", "font_failure_policy must be strict or warn-fallback.", 422)
        try:
            job = app.state.desktop_jobs.submit(
                html=html,
                project_files=project_files,
                entry_path=entry_path,
                icon_bytes=icon_bytes,
                name=name,
                desktop_id=desktop_id,
                platform=platform,
                format=output_format,
                lang=lang,
                offline_bundle=offline_bundle,
                font_failure_policy=font_failure_policy,
                transparent=transparent,
                always_on_top=always_on_top,
                frameless=frameless,
            )
        except C2AError as exc:
            return error(exc.code, translate(exc.msg), 429 if exc.code == "E0701" else 422)
        return JSONResponse({"id": job.id, "status": job.status}, status_code=202, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/desktop/jobs/{job_id}")
    async def desktop_job_status(job_id: str):
        job, failure = desktop_job_or_error(job_id)
        if failure:
            return failure
        return JSONResponse(app.state.desktop_jobs.snapshot(job), headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/desktop/jobs/{job_id}/download")
    async def desktop_job_download(job_id: str):
        job, failure = desktop_job_or_error(job_id)
        if failure:
            return failure
        if job.status != "done":
            return error("E0001", "Desktop output is not ready.", 409)
        try:
            archive, media_type = app.state.desktop_jobs.archive(job)
        except (C2AError, OSError, ValueError) as exc:
            if isinstance(exc, C2AError):
                return error(exc.code, exc.msg, 409)
            return error("E0001", "Desktop output could not be packaged.", 500)
        safe_name = "".join(char if char.isalnum() or char in "._-" else "_" for char in job.name).strip("._") or "c2a-desktop"
        suffix = ".tar.gz" if job.platform == "linux" else ".zip"
        return FileResponse(
            archive,
            media_type=media_type,
            filename=f"{safe_name}{suffix}",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
