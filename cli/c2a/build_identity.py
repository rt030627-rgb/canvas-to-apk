"""Build identity and profile preparation, independent of build orchestration."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from .errors import C2AError


def prepare_build_options(
    options: Any,
    *,
    project_module: Any,
    metadata_module: Any,
    profiles_module: Any,
    state_module: Any,
    package_for_name: Callable[..., str],
    package_and_salt: Callable[[Any], tuple[str, str | None]],
    profile_options: Callable[[Any], dict[str, Any]],
    create_build_profile: Callable[..., dict[str, Any]],
    save_build_profile: Callable[..., dict[str, Any]],
    import_build_sidecar: Callable[..., dict[str, Any]],
    apply_profile_options: Callable[[Any, dict[str, Any]], Any],
) -> tuple[Any, dict[str, Any], list[str], str | None]:
    """Lock app identity first; resolve display metadata without network access."""
    input_path = Path(options.input_path).expanduser()
    project_data = project_module.load_project(input_path, options.entry)
    entry_path = project_data.entry_path
    if entry_path is None:
        raise C2AError("E0104", "An entry HTML file must be selected.", "Specify --entry with a project-relative HTML path.")
    raw = project_data.files[entry_path]
    options = replace(options, entry=entry_path)
    metadata = metadata_module.extract_metadata(raw)
    registry_was_present = profiles_module.registry_path().exists()
    registry_profiles = profiles_module.list_profiles()
    sidecar_path = profiles_module.sidecar_path(input_path) if input_path.is_file() and input_path.suffix.lower() == ".html" else None
    sidecar = profiles_module.read_sidecar(sidecar_path) if sidecar_path is not None else None
    notices: list[str] = []
    selected: dict[str, Any] | None = None
    fresh_salt: str | None = None
    package_source = "selected profile"
    locked_name_source: str | None = None
    name_truncated = False
    original_name_length = 0

    if options.fresh_package and options.package:
        raise C2AError("E0109", "--package cannot be combined with --fresh-package.", "Specify one explicit package identity choice.")
    if options.fresh_package and options.profile_id:
        raise C2AError("E0109", "--profile cannot be combined with --fresh-package.", "Select a profile or create a new app, not both.")

    if options.fresh_package:
        name, name_source, name_truncated, original_name_length = metadata.name_details(explicit=options.name)
        salt = options.package_salt.lower() if options.package_salt else os.urandom(2).hex()
        package = package_for_name(name, slug=options.slug, salt=salt)
        selected = create_build_profile(package, name, profile_options(options), dry_run=options.dry_run)
        fresh_salt = salt
        package_source = "Package ID derived from name — profile locked"
        locked_name_source = name_source
        options = replace(options, package=package, profile_id=selected["profile_id"], fresh_package=False, package_salt=None)
    elif options.profile_id:
        selected = profiles_module.get_profile(options.profile_id)
        if selected is None and sidecar and not registry_was_present:
            selected = import_build_sidecar(sidecar, dry_run=options.dry_run)
            if selected["profile_id"] != options.profile_id:
                raise C2AError("E0504", "The selected profile ID differs from the valid HTML sidecar.", "Select the sidecar profile explicitly or resolve the conflict first.")
        if selected is None:
            raise C2AError("E0504", f"The selected profile is unavailable: {options.profile_id}", "Import a valid sidecar or select an existing profile.")
        if options.package and options.package != selected["package_id"]:
            raise C2AError("E0504", "The selected profile conflicts with the requested package ID.", "Select the matching profile or use --fresh-package for a new app.")
        if sidecar and (sidecar["profile_id"], sidecar["package_id"]) != (selected["profile_id"], selected["package_id"]):
            notices.append("The HTML sidecar points to a different profile; the explicitly selected registry profile was kept and the sidecar was not overwritten.")
    elif sidecar and not registry_was_present:
        if options.package and options.package != sidecar["package_id"]:
            raise C2AError(
                "E0504",
                "The requested package conflicts with the HTML sidecar or local profile registry.",
                "Select a matching profile or use --fresh-package for a separate app; no profile was overwritten.",
            )
        else:
            selected = import_build_sidecar(sidecar, dry_run=options.dry_run)
            registry_profiles = profiles_module.list_profiles()
    elif sidecar and registry_was_present:
        match = next((item for item in registry_profiles if item["profile_id"] == sidecar["profile_id"]), None)
        if match is None or match["package_id"] != sidecar["package_id"]:
            raise C2AError(
                "E0504",
                "The requested package conflicts with the HTML sidecar or local profile registry.",
                "Select a matching profile or use --fresh-package for a separate app; no profile was overwritten.",
            )
        elif match != {key: sidecar[key] for key in ("profile_id", "package_id", "display_name", "options")}:
            notices.append("The HTML sidecar differs from the local registry; the registry is authoritative.")
        else:
            selected = match

    if selected is None and options.package:
        selected = profiles_module.find_by_package(options.package)
        if selected is None:
            resolved_name, name_source, name_truncated, original_name_length = metadata.name_details(explicit=options.name)
            selected = create_build_profile(options.package, resolved_name, profile_options(options), dry_run=options.dry_run)
            locked_name_source = name_source
        package_source = "explicit --package"

    if selected is None and registry_profiles:
        candidates = "; ".join(
            f"{item['display_name']} (--profile {item['profile_id']}, {item['package_id']})"
            for item in registry_profiles
        )
        raise C2AError(
            "E0504",
            f"No profile was selected. Candidate profiles: {candidates}",
            "Specify --profile PROFILE_ID or use --fresh-package.",
        )

    if selected is None:
        if not registry_profiles and not sidecar:
            existing_state_files = [item for item in state_module.state_dir().glob("*.json") if item.name != "_meta.json"]
            if existing_state_files:
                raise C2AError("E0504", "The profile registry is missing while package state exists.", "Use --package for an exact package recovery, or restore a valid HTML sidecar.")
        name, name_source, name_truncated, original_name_length = metadata.name_details(explicit=options.name)
        package, fresh_salt = package_and_salt(replace(options, name=name, profile_id=None))
        selected = create_build_profile(package, name, profile_options(options), dry_run=options.dry_run)
        package_source = "Package ID derived from name — profile locked"
        locked_name_source = name_source
        options = replace(options, package=package, profile_id=selected["profile_id"], fresh_package=False, package_salt=None)

    options = apply_profile_options(options, selected)
    explicit_name = options.name.strip() if isinstance(options.name, str) and options.name.strip() else None
    if explicit_name:
        name, name_source, name_truncated, original_name_length = metadata.name_details(explicit=explicit_name)
    elif locked_name_source:
        name, name_source = selected["display_name"], locked_name_source
    else:
        name, name_source, name_truncated, original_name_length = metadata.name_details(profile_name=selected["display_name"])
    if explicit_name and explicit_name != selected["display_name"]:
        selected = save_build_profile({**selected, "display_name": explicit_name, "options": profile_options(options) or selected["options"]}, dry_run=options.dry_run)
    elif not selected["options"] and profile_options(options):
        selected = save_build_profile({**selected, "options": profile_options(options)}, dry_run=options.dry_run)

    if name_truncated:
        notices.append(f"Auto-filled app name was {original_name_length} characters; it was truncated to 40 characters.")

    explicit_icon = bool(options.icon or options.emoji or options.glyph)
    icon_bytes = None if explicit_icon else metadata.icon_bytes
    icon_source = "explicit option" if explicit_icon else metadata.icon_source or "c2a default"
    bg_value = options.bg if options.bg is not None else metadata.theme_color
    bg_source = (
        "explicit option" if "bg" in options.explicit_option_keys
        else "selected profile" if "bg" in selected["options"]
        else metadata.theme_color_source or "c2a default"
    )
    orientation = options.orientation or metadata.orientation or "auto"
    orientation_source = (
        "explicit option" if "orientation" in options.explicit_option_keys
        else "selected profile" if "orientation" in selected["options"]
        else metadata.orientation_source or "c2a default"
    )
    name_info: dict[str, Any] = {"value": name, "source": name_source}
    if name_truncated:
        name_info.update({"truncated": True, "originalLength": original_name_length})
    metadata_info = {
        "name": name_info,
        "icon": {"source": icon_source, "dimensions": list(metadata.icon_dimensions) if icon_bytes is not None and metadata.icon_dimensions else None},
        "themeColor": {"value": bg_value, "source": bg_source},
        "orientation": {"value": orientation, "source": orientation_source},
        "packageId": {"value": selected["package_id"], "source": package_source},
    }
    options = replace(
        options,
        name=name,
        package=selected["package_id"],
        profile_id=selected["profile_id"],
        icon_bytes=icon_bytes,
        bg=bg_value,
        orientation=orientation,
        resolved_metadata={**metadata_info, "packageSalt": fresh_salt},
    )
    sidecar_conflict = bool(
        sidecar
        and sidecar != {
            key: selected[key]
            for key in ("profile_id", "package_id", "display_name", "options")
        }
    )
    sidecar_target = (
        str(sidecar_path)
        if sidecar_path is not None and options.write_sidecar and not options.dry_run and not sidecar_conflict
        else None
    )
    return options, metadata_info, notices, sidecar_target
