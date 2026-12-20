"""Registration for the HTML inspection API route."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile

from ..errors import C2AError


def register_inspect_routes(
    app: FastAPI,
    *,
    error: Callable[[str, str, int], JSONResponse],
    translate: Callable[[str], str],
    read_uploaded_project: Callable[..., Any],
    run_analysis: Callable[..., Any],
    extract_metadata: Callable[[bytes], Any],
    list_profiles: Callable[[], list[dict[str, Any]]],
    max_html_bytes: Callable[[], int],
) -> None:
    @app.post("/api/inspect")
    async def inspect_html(request: Request):
        content_type = request.headers.get("content-type", "")
        input_path = "<web-input>"
        project_data = None
        project_entry = None
        if content_type.startswith("application/json"):
            try:
                payload = await request.json()
            except ValueError:
                return error("E0104", "Check the option values.", 400)
            if not isinstance(payload, dict) or not isinstance(payload.get("html"), str):
                return error("E0104", "An HTML string is required.", 422)
            html_bytes = payload["html"].encode("utf-8")
        elif content_type.startswith("multipart/form-data"):
            try:
                form = await request.form()
            except (ValueError, RuntimeError):
                return error("E0104", "Check the option values.", 400)
            try:
                uploaded_project = await read_uploaded_project(form, allow_unselected=True)
                if uploaded_project is not None:
                    project_data, _folder_files, _zip_bytes = uploaded_project
                    if not project_data.html_paths:
                        raise C2AError("E0104", "The project contains no HTML files.", "Add an .html file to the project.")
                    project_entry = project_data.entry_path or project_data.html_paths[0]
                    html_bytes = project_data.files[project_entry]
                    input_path = "<web-project>"
                else:
                    upload = form.get("file")
                    if isinstance(upload, UploadFile):
                        if not upload.filename:
                            return error("E0104", "An HTML filename is required.", 422)
                        input_path = upload.filename
                        html_bytes = await upload.read(max_html_bytes() + 1)
                    elif isinstance(form.get("html"), str):
                        html_bytes = str(form.get("html")).encode("utf-8")
                    else:
                        return error("E0104", "An HTML file or string is required.", 422)
            except C2AError as exc:
                return error(exc.code, exc.msg, 422)
            finally:
                await form.close()
        else:
            return error("E0104", "An HTML file or string is required.", 415)
        if len(html_bytes) > max_html_bytes():
            return error("E0703", "The HTML exceeds 30MB.", 413)
        try:
            result = run_analysis(
                html_bytes,
                input_path=input_path,
                allow_multifile=True,
                project_files=project_data.files if project_data is not None else None,
                entry_path=project_entry,
            )
            metadata = extract_metadata(html_bytes)
            profiles = list_profiles()
        except C2AError as exc:
            return error(exc.code, exc.msg, 409 if exc.code == "E0504" else 422)
        candidate_name, name_source, name_truncated, original_name_length = metadata.name_details()
        suggested_profiles = [
            {"profile_id": item["profile_id"], "display_name": item["display_name"]}
            for item in profiles
            if candidate_name and item["display_name"].casefold() == candidate_name.casefold()
        ]
        metadata_warnings = [translate(warning["detail"]) for warning in metadata.warnings]
        if name_truncated:
            metadata_warnings.append(
                translate(f"Auto-filled app name was {original_name_length} characters; it was truncated to 40 characters.")
            )
        return {
            "schema": 2,
            "mediaAutoplay": any(warning.code == "MEDIA_AUTOPLAY" for warning in result.warnings),
            "virtualDpadSuggestion": any(warning.code == "KEYBOARD_ONLY" for warning in result.warnings),
            "analysis": result.analysis.to_dict(),
            "metadata": {
                "title": metadata.title,
                "manifestName": metadata.manifest_name,
                "name": candidate_name,
                "nameSource": name_source,
                "nameTruncated": name_truncated,
                "nameOriginalLength": original_name_length if name_truncated else None,
                "iconSource": metadata.icon_source,
                "iconDimensions": list(metadata.icon_dimensions) if metadata.icon_dimensions else None,
                "themeColor": metadata.theme_color,
                "themeColorSource": metadata.theme_color_source,
                "orientation": metadata.orientation,
                "orientationSource": metadata.orientation_source,
                "warnings": metadata_warnings,
            },
            "profileSuggestions": suggested_profiles,
            "htmlFiles": project_data.html_paths if project_data is not None else [],
            "suggestedEntry": project_data.recommended_entry if project_data is not None else None,
            "selectedEntry": project_data.entry_path if project_data is not None else None,
            "warnings": [
                {
                    **warning.to_dict(),
                    "detail": translate(warning.detail),
                }
                for warning in result.warnings
            ],
        }
