"""Command-line entry point for c2a."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from . import adb as adb_module
from . import analyze as analyze_module
from . import build as build_module
from . import doctor as doctor_module
from . import metadata as metadata_module
from . import project as project_module
from . import state as state_module
from . import toolchain as toolchain_module
from .errors import C2AError
from .i18n import (
    ensure_utf8_streams,
    language_context,
    localized_streams,
    normalize_language,
    resolve_language,
    set_language,
    translate,
)
from .keys.hkdf import rotate_key_and_ensure_keystore, validate_package
from .report import (
    CheckResult,
    print_analysis_warning,
    print_error,
    print_ndjson,
    print_table,
)


class _LanguageAction(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None) -> None:
        language = normalize_language(values)
        setattr(namespace, self.dest, language)
        set_language(language)


class _I18nHelpFormatter(argparse.HelpFormatter):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("width", 80)
        super().__init__(*args, **kwargs)

    def _format_usage(self, usage, actions, groups, prefix):
        if prefix is None:
            prefix = translate("usage: ")
        return super()._format_usage(usage, actions, groups, prefix)

    def _format_text(self, text: str) -> str:
        return super()._format_text(translate(text))

    def _expand_help(self, action: argparse.Action) -> str:
        original = action.help
        if isinstance(original, str):
            action.help = translate(original)
        try:
            return super()._expand_help(action)
        finally:
            action.help = original

    def start_section(self, heading: str) -> None:
        super().start_section(translate(heading))


class _I18nArgumentParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("formatter_class", _I18nHelpFormatter)
        super().__init__(*args, **kwargs)
        for action in self._actions:
            if action.dest == "help" and isinstance(action.help, str):
                action.help = translate(action.help)


def _language_from_argv(argv: Sequence[str]) -> str | None:
    selected: str | None = None
    for index, argument in enumerate(argv):
        if argument == "--lang" and index + 1 < len(argv):
            selected = argv[index + 1]
        elif argument.startswith("--lang="):
            selected = argument.partition("=")[2]
    return normalize_language(selected) if selected is not None else None


def _parser() -> argparse.ArgumentParser:
    language_parent = argparse.ArgumentParser(add_help=False)
    language_parent.add_argument(
        "--lang",
        metavar="LANG",
        action=_LanguageAction,
        default=argparse.SUPPRESS,
        help="Output language (en or ko)",
    )
    parser = _I18nArgumentParser(
        prog="c2a",
        description="Canvas HTML to Android APK converter",
        parents=[language_parent],
    )
    parser.add_argument("--version", action="version", version=f"c2a {__version__}")
    commands = parser.add_subparsers(dest="command", parser_class=_I18nArgumentParser, metavar="COMMAND")

    doctor_parser = commands.add_parser("doctor", parents=[language_parent], help="Check the build environment and templates")
    doctor_parser.add_argument("--json", action="store_true", help="Output as NDJSON event")
    doctor_parser.add_argument("--fonts", action="store_true", help="Show font installation status in detail")

    setup_parser = commands.add_parser("setup", parents=[language_parent], help="Prepare the official Android build tools and Java 17")
    setup_parser.add_argument("--force", action="store_true", help="Reinstall managed tools even if system tools are available")
    setup_parser.add_argument("--accept-licenses", action="store_true", help="Confirm the displayed Google Android SDK and Temurin license/source notices")

    adb_setup_parser = commands.add_parser("adb-setup", parents=[language_parent], help="Opt in to download official Android Platform-Tools 37.0.3")
    adb_setup_parser.add_argument("--accept-licenses", action="store_true", help="Confirm the displayed Google Android SDK Platform-Tools license/source notice")
    commands.add_parser("devices", parents=[language_parent], help="List attached USB Android devices using ADB")

    inspect_parser = commands.add_parser("inspect", parents=[language_parent], help="Parse HTML input")
    inspect_parser.add_argument("input", help="HTML file, project folder, or ZIP archive to analyze")
    inspect_parser.add_argument("--entry", help="Project-relative entry HTML path when the project has multiple HTML files")
    inspect_parser.add_argument("--encoding", help="Input character encoding (e.g., utf-8, cp949)")
    inspect_parser.add_argument("--allow-multifile", action="store_true", help="Downgrade relative file references to warnings")
    inspect_parser.add_argument("--json", action="store_true", help="Export analysis report as JSON")

    build_parser = commands.add_parser("build", parents=[language_parent], help="Patch the HTML and generate a signed APK.")
    build_parser.add_argument("input", help="HTML file, project folder, or ZIP archive to build")
    build_parser.add_argument("--entry", help="Project-relative entry HTML path when the project has multiple HTML files")
    build_parser.add_argument("--name", help="App name to display in the launcher (otherwise use the locked profile or local HTML metadata)")
    build_parser.add_argument("--slug", help="Optional slug used to derive the package name")
    build_parser.add_argument("--package", help="Manually specify an 18-character package name")
    build_parser.add_argument("--profile", dest="profile_id", help="Explicitly select a locked app profile")
    build_parser.add_argument("--fresh-package", action="store_true", help="Prompt for a new app package")
    build_parser.add_argument("--package-salt", help="4-digit hexadecimal salt for recreating the new package")
    icon_source = build_parser.add_mutually_exclusive_group()
    icon_source.add_argument("--icon", help="PNG or JPEG launcher icon image")
    icon_source.add_argument("--emoji", help="1–2 grapheme emoji icon")
    icon_source.add_argument("--glyph", help="1–2 character glyph icon")
    build_parser.add_argument("--bg", help="Icon and theme background color (#RRGGBB)")
    build_parser.add_argument("--fg", help="Glyph icon foreground color (#RRGGBB)")
    build_parser.add_argument("--orientation", choices=("portrait", "auto", "landscape"))
    build_parser.add_argument("--safe", choices=("pad", "immersive"), default="pad")
    build_parser.add_argument("--zoom", choices=("lock", "free"), default="free")
    build_parser.add_argument("--dark", choices=("auto", "off"), default="auto")
    build_parser.add_argument("--selectable", choices=("auto", "all", "none"), default="auto")
    build_parser.add_argument("--select-scope", action="append", default=[], help="CSS selector to allow (repeatable)")
    build_parser.add_argument("--jsx", choices=("auto", "off", "runtime"), default="auto")
    build_parser.add_argument("--transpiler", choices=("esbuild", "none"), default="esbuild")
    build_parser.add_argument("--strict-jsx", action="store_true")
    build_parser.add_argument("--allow-multifile", action="store_true")
    build_parser.add_argument("--version-name", default="1.0")
    build_parser.add_argument(
        "--engine",
        choices=("c", "d1", "d2", "d3"),
        default="c",
        help=translate("Use --engine c until P1-6 is complete"),
    )
    build_parser.add_argument(
        "--refactor",
        choices=("none",),
        default="none",
        help=translate("The only currently supported --refactor value is none"),
    )
    build_parser.add_argument("--out", default="./out", help="APK/Report Output Directory")
    build_parser.add_argument("--version-code", type=int)
    build_parser.add_argument("--install-to", metavar="SERIAL", help="Build and install on one explicitly selected USB device")
    build_parser.add_argument("--run-after-install", action="store_true", help="Launch the app after a successful install (requires --install-to)")
    build_parser.add_argument("--allow-downgrade", action="store_true", help="Permit an explicitly confirmed ADB version downgrade (requires --version-code and --install-to)")
    build_parser.add_argument("--dry-run", action="store_true", help="Generate only patch and analysis reports")
    build_parser.add_argument("--keep-work", action="store_true", help="Retain intermediate files under $C2A_HOME/work/<buildId>")
    build_parser.add_argument("--yes", action="store_true", help="Skip confirmation prompts")
    build_parser.add_argument("--json", action="store_true", help="Output as NDJSON event")
    build_parser.add_argument("--encoding", help="Input character encoding (e.g., utf-8, cp949)")
    build_parser.add_argument("--react", choices=("auto", "inject", "off", "esm"), default="auto")
    build_parser.add_argument("--react-version", default="18.3.1")
    build_parser.add_argument("--icon-fit", choices=("fullbleed", "safe", "contain"))
    build_parser.add_argument("--icon-preview", help="Path to save the circle, square, and squircle icon preview PNG")
    build_parser.add_argument("--no-backup", action="store_true")
    build_parser.add_argument("--strict", action="store_true", help="Promote warning to error")
    build_parser.add_argument("--strict-runtime", action="store_true")
    build_parser.add_argument("--strict-imports", action="store_true")
    build_parser.add_argument(
        "--offline-bundle",
        action="store_true",
        help="Opt in to fetch supported CDN resources and bundle them for offline use",
    )
    build_parser.add_argument(
        "--font-failure-policy",
        choices=("strict", "warn-fallback"),
        default="strict",
        help=translate("Font failure policy: strict stops the build; warn-fallback continues with a warning."),
    )
    build_parser.add_argument(
        "--keep-screen-on",
        action=argparse.BooleanOptionalAction,
        default=False,
        help=translate("Keep the screen on while this app runs (may increase battery use)."),
    )
    build_parser.add_argument(
        "--media-autoplay",
        action=argparse.BooleanOptionalAction,
        default=False,
        help=translate("Allow media autoplay without a user gesture (media may play sound)."),
    )
    build_parser.add_argument(
        "--virtual-dpad",
        action=argparse.BooleanOptionalAction,
        default=False,
        help=translate("Enable the optional on-screen keyboard controls."),
    )

    desktop_parser = commands.add_parser("desktop", parents=[language_parent], help="Export a Windows/Linux desktop app")
    desktop_parser.add_argument("input", help="HTML file, project folder, or ZIP archive to export")
    desktop_parser.add_argument("--entry", help="Project-relative entry HTML path when the project has multiple HTML files")
    desktop_parser.add_argument("--platform", choices=("windows", "linux"), required=True)
    desktop_parser.add_argument("--format", choices=("folder", "zip", "tar.gz"), required=True)
    desktop_parser.add_argument("--desktop-id", required=True, help="Stable app storage ID (1–64 lowercase ASCII letters, digits, . _ -)")
    desktop_parser.add_argument("--name", help="App name shown in the desktop window")
    desktop_parser.add_argument("--icon", help="PNG or JPEG window icon image")
    desktop_parser.add_argument("--out", required=True, help="Output folder or archive path")
    desktop_parser.add_argument("--encoding", help="Input character encoding (e.g., utf-8, cp949)")
    desktop_parser.add_argument("--jsx", choices=("auto", "off", "runtime"), default="auto")
    desktop_parser.add_argument("--transpiler", choices=("esbuild", "none"), default="esbuild")
    desktop_parser.add_argument("--strict-jsx", action="store_true")
    desktop_parser.add_argument("--react", choices=("auto", "inject", "off", "esm"), default="auto")
    desktop_parser.add_argument("--react-version", default="18.3.1")
    desktop_parser.add_argument(
        "--offline-bundle",
        action="store_true",
        help="Opt in to fetch supported CDN resources and bundle them for offline use",
    )
    desktop_parser.add_argument(
        "--font-failure-policy",
        choices=("strict", "warn-fallback"),
        default="strict",
        help=translate("Font failure policy: strict stops the build; warn-fallback continues with a warning."),
    )
    desktop_parser.add_argument("--transparent", action="store_true", help="Use a transparent desktop window (desktop export only)")
    desktop_parser.add_argument("--always-on-top", action="store_true", help="Keep the desktop window above other windows (desktop export only)")
    desktop_parser.add_argument("--frameless", action="store_true", help="Remove the desktop window decorations and add drag/close controls (desktop export only)")

    state_parser = commands.add_parser("state", parents=[language_parent], help="Manage the status and keys for each package")
    actions = state_parser.add_mutually_exclusive_group()
    actions.add_argument("--list", action="store_true", help="List the statuses of saved packages")
    actions.add_argument("--forget", metavar="PKG", help="Remove the status file for this package")
    actions.add_argument("--rotate-key", metavar="PKG", help="Rotate the persistent signing key for this package")
    state_parser.add_argument("--yes", action="store_true", help="Skip warning confirmation twice")

    serve_parser = commands.add_parser("serve", parents=[language_parent], help="Launch the local Web UI")
    serve_parser.add_argument("--port", type=int, default=8787)
    serve_parser.add_argument("--preview-port", type=int, default=8788)
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--token", help="Access Token (automatically generated if omitted)")
    serve_parser.add_argument("--open", action="store_true", help="Open the UI in your browser")

    commands.add_parser("version", parents=[language_parent], help="Print the version")
    return parser


def _confirm_twice(pkg: str, action: str, *, warning_detail: str | None = None) -> bool:
    for number in (1, 2):
        detail = warning_detail or f"The {action} action for package {pkg} may affect app updates or signatures."
        print(
            f"Warning {number}/2: {detail}",
            file=sys.stderr,
        )
        try:
            answer = input(f"Enter the package name to continue: {pkg!r} ").strip()
        except EOFError:
            return False
        if answer != pkg:
            return False
    return True


def _state_command(args: argparse.Namespace) -> int:
    if args.forget:
        pkg = args.forget
        if not args.yes and not _confirm_twice(pkg, "Reset Status"):
            print("Canceled.", file=sys.stderr)
            return 1
        existed = state_module.forget(pkg)
        print(f"{pkg}: Status file {'removed' if existed else 'not found'}.")
        return 0
    if args.rotate_key:
        pkg = args.rotate_key
        validate_package(pkg)
        warning = f"Replace the signing certificate for {pkg}. Existing installations cannot be updated."
        if not args.yes and not _confirm_twice(pkg, "Signing Key Rotation", warning_detail=warning):
            print("Canceled.", file=sys.stderr)
            return 1
        keystore = rotate_key_and_ensure_keystore(pkg)
        print(
            f"{pkg}: New certSha256={keystore.certificate_sha256}; "
            "Existing installations cannot be updated."
        )
        return 0

    packages = state_module.list_pkgs()
    if not packages:
        print("There is no saved package status.")
        return 0
    rows = []
    for pkg in packages:
        state = state_module.load(pkg)
        rows.append(
            {
                "package": pkg,
                "name": state.get("name", ""),
                "versionCode": state.get("versionCode", ""),
                "certSha256": state.get("certSha256", ""),
                "lastBuild": state.get("lastBuild", ""),
            }
        )
    widths = {
        key: max(len(key), *(len(str(row[key])) for row in rows))
        for key in ("package", "name", "versionCode", "certSha256", "lastBuild")
    }
    print("  ".join(f"{key:<{widths[key]}}" for key in widths))
    print("  ".join("-" * widths[key] for key in widths))
    for row in rows:
        print("  ".join(f"{row[key]!s:<{widths[key]}}" for key in widths))
    return 0


def _inspect_command(args: argparse.Namespace) -> int:
    result = _analyze_project_input(
        args.input,
        entry=args.entry,
        encoding=args.encoding,
        allow_multifile=args.allow_multifile,
    )
    if args.json:
        print(analyze_module.format_report(result))
        return 0

    analysis = result.analysis
    print(translate(f"Input: {result.input_path} ({analysis.bytes} bytes)"))
    title = analysis.title if analysis.title else translate("(Empty)")
    print(translate(f"Title : {title}"))
    found = translate(str(analysis.jsx.found))
    confidence = translate(analysis.jsx.confidence)
    print(translate(f"JSX: {found} ({confidence}, blocks={analysis.jsx.blocks})"))
    react_global = translate(str(analysis.react.global_used))
    react_script = translate(str(analysis.react.script_present))
    print(translate(f"React Global: {react_global}; React script: {react_script}"))
    hosts = ", ".join(analysis.hosts) if analysis.hosts else translate("(Empty)")
    print(translate(f"External host: {hosts}"))
    references = ", ".join(analysis.relative_refs) if analysis.relative_refs else translate("(Empty)")
    print(translate(f"relative reference {references}"))
    for warning in result.warnings:
        severity = translate(warning.severity.casefold())
        print(f"[{severity}] {warning.code}: {translate(warning.detail)}")
    return 0


def _analyze_project_input(
    input_path: str,
    *,
    entry: str | None,
    encoding: str | None,
    allow_multifile: bool,
):
    path = Path(input_path).expanduser()
    project_data = project_module.load_project(path, entry)
    entry_path = project_data.entry_path
    if entry_path is None:
        raise C2AError("E0104", "An entry HTML file must be selected.", "Specify --entry with a project-relative HTML path.")
    project_mode = path.is_dir() or path.suffix.lower() == ".zip"
    return analyze_module.analyze_bytes(
        project_data.files[entry_path],
        input_path=str(path),
        encoding=encoding,
        allow_multifile=allow_multifile,
        project_files=project_data.files if project_mode else None,
        entry_path=entry_path,
    )


def _explicit_profile_option_keys(parser: argparse.ArgumentParser, argv: Sequence[str]) -> frozenset[str]:
    """Return profile option destinations explicitly present on the command line."""
    build_parser = parser._subparsers._group_actions[0].choices["build"]
    supplied = {argument.partition("=")[0] for argument in argv if argument.startswith("-")}
    return frozenset(
        action.dest
        for action in build_parser._actions
        if action.dest in build_module.PROFILE_OPTION_KEYS
        and supplied.intersection(action.option_strings)
    )


def _build_command(args: argparse.Namespace, *, explicit_option_keys: frozenset[str] = frozenset()) -> int:
    if args.offline_bundle:
        print(translate("Offline bundling is enabled; c2a will connect to allowlisted external CDNs to retrieve resources."))
    options = build_module.BuildOptions(
        input_path=args.input,
        entry=args.entry,
        name=args.name,
        profile_id=args.profile_id,
        write_sidecar=True,
        slug=args.slug,
        package=args.package,
        fresh_package=args.fresh_package,
        package_salt=args.package_salt,
        icon=args.icon,
        emoji=args.emoji,
        glyph=args.glyph,
        bg=args.bg,
        fg=args.fg,
        orientation=args.orientation,
        explicit_option_keys=explicit_option_keys,
        safe=args.safe,
        zoom=args.zoom,
        dark=args.dark,
        selectable=args.selectable,
        select_scope=tuple(args.select_scope),
        jsx=args.jsx,
        transpiler=args.transpiler,
        strict_jsx=args.strict_jsx,
        allow_multifile=args.allow_multifile,
        version_name=args.version_name,
        engine=args.engine,
        refactor=args.refactor,
        out=args.out,
        version_code=args.version_code,
        dry_run=args.dry_run,
        keep_work=args.keep_work,
        yes=args.yes,
        encoding=args.encoding,
        react=args.react,
        react_version=args.react_version,
        icon_fit=args.icon_fit,
        icon_preview=args.icon_preview,
        no_backup=args.no_backup,
        strict=args.strict,
        strict_runtime=args.strict_runtime,
        strict_imports=args.strict_imports,
        keep_screen_on=args.keep_screen_on,
        media_autoplay=args.media_autoplay,
        virtual_dpad=args.virtual_dpad,
        offline_bundle=args.offline_bundle,
        font_failure_policy=args.font_failure_policy,
    )
    preflight = _analyze_project_input(
        args.input,
        entry=args.entry,
        encoding=args.encoding,
        allow_multifile=True,
    )
    preflight_keys: set[tuple[str, str, str]] = set()
    for warning in preflight.warnings:
        preflight_keys.add((warning.code, warning.severity, warning.detail))
        print_analysis_warning(warning.to_dict(), json_mode=args.json)
    if args.run_after_install and not args.install_to:
        raise C2AError("E0104", "--run-after-install requires --install-to.", "Select a USB device with --install-to SERIAL.")
    if args.allow_downgrade and (not args.install_to or args.version_code is None):
        raise C2AError("E0104", "--allow-downgrade requires --install-to and --version-code.", "Use an explicit device and versionCode; confirmation is required before the build.")
    if args.install_to:
        plan = adb_module.plan_build(options, args.install_to, allow_downgrade=args.allow_downgrade)
        print(
            f"Device {plan['serial']} ({plan.get('model') or 'model unknown'}): package={plan['package']}; "
            f"local next={plan['localNextVersionCode']}; device={plan['deviceVersionCode']}; "
            f"chosen={plan['versionCode']} ({plan['versionCodeSource']})."
        )
        if plan["requiresDowngrade"]:
            print(f"[warn] VERSION_DOWNGRADE: explicit versionCode {plan['versionCode']} is not greater than device versionCode {plan['deviceVersionCode']}.", file=sys.stderr)
            if not plan["allowDowngrade"]:
                raise C2AError("E0619", "VERSION_DOWNGRADE", "Re-run with --allow-downgrade and confirm the exact device/package/version at the prompt, or choose a higher versionCode.")
            confirmation = f"DOWNGRADE {plan['serial']} {plan['package']} {plan['versionCode']}"
            if not sys.stdin.isatty():
                raise C2AError("E0619", "Explicit downgrade confirmation requires an interactive terminal.", f"Type {confirmation!r} at the prompt after re-running interactively.")
            try:
                answer = input(f"This installs a lower/equal versionCode. Type {confirmation!r} to confirm: ").strip()
            except EOFError:
                answer = ""
            if answer != confirmation:
                raise C2AError("E0619", "The version downgrade was not confirmed.", "No build or install was started.")
            plan["confirmed"] = True
        result = adb_module.build_and_install(options, plan, run_after_install=args.run_after_install)
    else:
        result = build_module.build_apk(options)
    if args.json:
        rows = list(result.steps)
        rows.extend(
            CheckResult("warning", "warn", warning.get("detail", ""), warning.get("code"))
            for warning in result.report.get("warnings", [])
            if warning.get("severity") == "warn"
            and (warning.get("code", ""), warning.get("severity", ""), warning.get("detail", "")) not in preflight_keys
        )
        rows.extend(CheckResult("package", "warn", notice) for notice in result.notices)
        rows.extend(
            CheckResult("offline", "warn", warning.get("detail", ""), warning.get("code"))
            for warning in result.report.get("offline", {}).get("warnings", [])
        )
        print_ndjson(rows, ok=True, exit_code=0, report=str(result.report_path))
        return 0

    for notice in result.notices:
        print(f"Update to existing app: {notice}")
    for warning in result.report.get("warnings", []):
        warning_key = (warning.get("code", ""), warning.get("severity", ""), warning.get("detail", ""))
        if warning.get("severity") in {"warn", "error"} and warning_key not in preflight_keys:
            print(f"[{warning['severity']}] {warning['code']}: {translate(warning['detail'])}")
    for warning in result.report.get("offline", {}).get("warnings", []):
        if isinstance(warning, dict):
            print(f"[warn] {warning.get('code', 'OFFLINE')}: {translate(warning.get('detail', ''))}")
    if result.fresh_salt:
        print(f"package salt: {result.fresh_salt}")
    if result.apk_path:
        size = result.report["apk"]["bytes"]
        print(f"✔ {result.apk_path} ({size} bytes, v{result.version_code}, {result.duration_ms / 1000:.2f}s)")
        if result.report.get("device"):
            device_result = result.report["device"]
            print(f"Installed on {device_result['serial']} ({device_result.get('model') or 'model unknown'}).")
            if device_result.get("launch"):
                print("App launched.")
    else:
        print(f"✔ dry-run report: {result.report_path} ({result.duration_ms / 1000:.2f}s)")
    return 0


def _desktop_command(args: argparse.Namespace) -> int:
    from .desktop_export import export_desktop

    project = project_module.load_project(Path(args.input).expanduser(), args.entry)
    if project.entry_path is None:
        raise C2AError("E0104", "An entry HTML file must be selected.", "Specify --entry with a project-relative HTML path.")
    metadata = metadata_module.extract_metadata(project.files[project.entry_path])
    name = args.name.strip() if isinstance(args.name, str) and args.name.strip() else metadata.name_value()[0]
    icon_bytes = Path(args.icon).expanduser().read_bytes() if args.icon else None
    if args.offline_bundle:
        print(translate("Offline bundling is enabled; c2a will connect to allowlisted external CDNs to retrieve resources."))
    if args.transparent:
        print(translate("Opaque HTML/body backgrounds can hide desktop window transparency."), file=sys.stderr)
    result = export_desktop(
        project.files,
        project.entry_path,
        Path(args.out).expanduser(),
        platform=args.platform,
        format=args.format,
        desktop_id=args.desktop_id,
        name=name,
        icon_bytes=icon_bytes,
        offline_bundle=args.offline_bundle,
        font_failure_policy=args.font_failure_policy,
        transparent=args.transparent,
        always_on_top=args.always_on_top,
        frameless=args.frameless,
        patch_options={
            "encoding": args.encoding,
            "jsx": args.jsx,
            "jsx_transpiler": args.transpiler,
            "strict_jsx": args.strict_jsx,
            "react": args.react,
            "react_version": args.react_version,
        },
    )
    print(translate("Desktop app exported: ") + str(result.output_path))
    print(translate("Platform: ") + f"{result.platform}; {result.format}")
    print(translate("Template executable SHA-256: ") + result.executable_sha256)
    offline_report = getattr(result, "offline_report", {})
    if isinstance(offline_report, dict):
        for warning in offline_report.get("warnings", []):
            if isinstance(warning, dict):
                print(f"[warn] {warning.get('code', 'OFFLINE')}: {warning.get('detail', '')}")
    return 0


def _serve_command(args: argparse.Namespace) -> int:
    if not 1 <= args.port <= 65535:
        raise C2AError("E0001", "The port must be in the range of 1–65535.", "-- Check the port value")
    if args.preview_port != 0 and not 1 <= args.preview_port <= 65535:
        raise C2AError("E0001", "The preview port must be 1–65535 or 0 (ephemeral port).", "Check the --preview-port value.")
    if args.preview_port != 0 and args.port == args.preview_port:
        raise C2AError("E0001", "The UI and the preview must use different ports.", "Specify a value other than 8788 for the UI port.")
    try:
        import uvicorn

        from .web.preview import PreviewServer, ui_origin_from_host
        from .web.server import create_app, is_loopback_host
    except ImportError as exc:
        raise C2AError("E0001", "No web dependencies", "Run pip install 'c2a[web]'") from exc

    if not is_loopback_host(args.host):
        raise C2AError(
            "E0001",
            "The c2a UI, API, and preview server must use a loopback host.",
            "Use --host 127.0.0.1. LAN sharing uses a separate temporary download listener.",
        )

    token = args.token
    job_root = state_module.home_dir() / "web" / "jobs"
    app_kwargs = {
        "host": args.host,
        "port": args.port,
        "token": token,
        "storage_root": job_root,
    }
    if getattr(args, "lang", None) is not None:
        app_kwargs["language_override"] = args.lang
    if args.preview_port != 8788:
        app_kwargs["preview_port"] = args.preview_port
    app = create_app(**app_kwargs)
    bind_host = args.host.strip().lower()
    advertised_host = f"[{bind_host}]" if ":" in bind_host and not bind_host.startswith("[") else bind_host
    ui_origin = ui_origin_from_host(advertised_host, args.port)
    preview = PreviewServer(
        args.host,
        args.preview_port,
        app.state.storage_root,
        ui_origin,
        allowed_hosts=app.state.allowed_hosts,
        session_id=app.state.session_id,
    )
    try:
        preview_httpd = getattr(preview, "httpd", None)
        preview_address = getattr(preview_httpd, "server_address", None)
        app.state.preview_port = int(preview_address[1]) if preview_address else args.preview_port
        preview.start()
        access_url = f"http://{advertised_host}:{args.port}/?t={app.state.token}"
        print(f"c2a UI: {access_url}", flush=True)
        print(f"c2a preview: http://{advertised_host}:{app.state.preview_port}/preview/<job-id>/", flush=True)
        if args.open:
            import webbrowser

            webbrowser.open(access_url)
        uvicorn.run(app, host=args.host, port=args.port, access_log=False)
    finally:
        preview.close()
        app.state.close_resources()
    return 0


def _setup_command(args: argparse.Namespace) -> int:
    def progress(item: dict[str, object]) -> None:
        print(f"[{int(item.get('progress', 0)):3d}%] {item.get('message', '')}", flush=True)

    if args.force or not toolchain_module.toolchain_status()["ready"]:
        print("Google Android SDK Terms: https://developer.android.com/studio/terms")
        print("Temurin JRE license: GNU GPL v2 with Classpath Exception; source: https://adoptium.net/docs/faq")
        print("Explicitly accept both by passing --accept-licenses before any managed download.")
    result = toolchain_module.setup_toolchain(force=args.force, accept_licenses=args.accept_licenses, progress=progress)
    if result["status"] == "skipped":
        print("The required tools are already available, so the download was skipped.")
        return 0
    manifest = result["manifest"]
    build_tools = manifest["buildTools"]
    java = manifest["java"]
    print(f"Android Build Tools {build_tools['version']}: {build_tools['url']} (SHA-1 {build_tools['checksum']})")
    print(f"Temurin JRE {java['version']}: {java['url']} (SHA-256 {java['checksum']})")
    print(f"Install location: {state_module.home_dir() / 'tools'}")
    return 0


def _adb_setup_command(args: argparse.Namespace) -> int:
    print(f"Android SDK Platform-Tools terms: {adb_module.ANDROID_SDK_TERMS_URL}")
    print(f"Pinned release 37.0.3 and source: {adb_module.PLATFORM_TOOLS_RELEASES_URL}")
    if not args.accept_licenses:
        raise C2AError("E0600", "Explicit license and source consent is required before downloading managed Platform-Tools.", "Review the notices above, then re-run with --accept-licenses.")
    result = toolchain_module.setup_managed_adb(accept_licenses=True)
    if result["status"] == "skipped":
        print(f"ADB is already available: {result['path']}")
    else:
        manifest = result["manifest"]
        print(f"Installed Android Platform-Tools {manifest['version']}: {manifest['url']} (SHA-1 {manifest['checksum']})")
        print(f"Install location: {result['path']}")
    return 0


def _devices_command() -> int:
    result = adb_module.list_devices()
    print(f"ADB: {result['adbPath']}")
    if not result["devices"]:
        print("No USB Android devices attached.")
        return 0
    for device in result["devices"]:
        model = device.get("model") or "model unknown"
        print(f"{device['status']:<12} {device['serial']}  {model}")
    print("Select one `device` serial explicitly; wireless ADB is not supported.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    ensure_utf8_streams()
    with language_context(resolve_language()), localized_streams():
        language_override = _language_from_argv(arguments)
        if language_override is not None:
            set_language(language_override)
        parser = _parser()
        args = parser.parse_args(arguments)
        explicit_language = getattr(args, "lang", None)
        if explicit_language is not None:
            set_language(explicit_language)
        if args.command is None:
            parser.print_help()
            return 0
        if args.command == "version":
            print(f"c2a {__version__}")
            return 0

        try:
            if args.command == "doctor":
                results = doctor_module.collect_checks(fonts=args.fonts)
                code = doctor_module.exit_code_for(results)
                if args.json:
                    print_ndjson(results, ok=code == 0, exit_code=code, report=None)
                else:
                    print_table(results)
                return code
            if args.command == "setup":
                return _setup_command(args)
            if args.command == "adb-setup":
                return _adb_setup_command(args)
            if args.command == "devices":
                return _devices_command()
            if args.command == "inspect":
                return _inspect_command(args)
            if args.command == "build":
                return _build_command(args, explicit_option_keys=_explicit_profile_option_keys(parser, arguments))
            if args.command == "desktop":
                return _desktop_command(args)
            if args.command == "serve":
                return _serve_command(args)
            if args.command == "state":
                return _state_command(args)
        except C2AError as exc:
            offline_report = getattr(exc, "offline_report", None)
            if isinstance(offline_report, dict):
                if bool(getattr(args, "json", False)):
                    print(json.dumps({"t": "offline_report", "report": {"offline": offline_report}}, ensure_ascii=False))
                else:
                    for warning in offline_report.get("warnings", []):
                        if isinstance(warning, dict):
                            print(f"[warn] {warning.get('code', 'OFFLINE')}: {warning.get('detail', '')}", file=sys.stderr)
                    for unresolved in offline_report.get("unresolved", []):
                        if isinstance(unresolved, dict):
                            print(f"[offline unresolved] {unresolved.get('url', '')}: {unresolved.get('reason', '')}", file=sys.stderr)
                    if offline_report.get("limit_exceeded"):
                        print(f"[offline limit] {offline_report['limit_exceeded']}", file=sys.stderr)
            print_error(exc.code, exc.msg, exc.hint, json_mode=bool(getattr(args, "json", False)))
            return exc.exit_code
        except (OSError, ValueError) as exc:
            print_error("E0001", str(exc), "Check the input and C2A_HOME permissions.", json_mode=bool(getattr(args, "json", False)))
            return 2

        parser.error("This command is not supported.")
        return 2
