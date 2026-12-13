"""Command-line entry point for c2a."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from . import __version__
from . import analyze as analyze_module
from . import build as build_module
from . import doctor as doctor_module
from . import state as state_module
from . import toolchain as toolchain_module
from .errors import C2AError
from .keys.hkdf import rotate_key_and_ensure_keystore, validate_package
from .report import CheckResult, print_error, print_ndjson, print_table


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="c2a", description="Canvas HTML to Android APK converter")
    parser.add_argument("--version", action="version", version=f"c2a {__version__}")
    commands = parser.add_subparsers(dest="command")

    doctor_parser = commands.add_parser("doctor", help="빌드 환경과 템플릿을 점검합니다")
    doctor_parser.add_argument("--json", action="store_true", help="NDJSON 이벤트로 출력")
    doctor_parser.add_argument("--fonts", action="store_true", help="글꼴 설치 상태를 자세히 표시")

    setup_parser = commands.add_parser("setup", help="공식 Android 빌드 도구와 Java 17을 준비합니다")
    setup_parser.add_argument("--force", action="store_true", help="시스템 도구가 있어도 관리형 도구를 다시 설치")

    inspect_parser = commands.add_parser("inspect", help="HTML 입력을 분석합니다")
    inspect_parser.add_argument("input", help="분석할 단일 HTML 파일")
    inspect_parser.add_argument("--encoding", help="입력 문자 인코딩(예: utf-8, cp949)")
    inspect_parser.add_argument("--allow-multifile", action="store_true", help="상대 파일 참조를 경고로 낮춥니다")
    inspect_parser.add_argument("--json", action="store_true", help="분석 리포트를 JSON으로 출력")

    build_parser = commands.add_parser("build", help="HTML을 패치하고 서명된 APK를 생성합니다")
    build_parser.add_argument("input", help="빌드할 단일 HTML 파일")
    build_parser.add_argument("--name", required=True, help="런처에 표시할 앱 이름")
    build_parser.add_argument("--slug", help="패키지 유도용 이름")
    build_parser.add_argument("--package", help="18자 패키지명을 직접 지정")
    build_parser.add_argument("--fresh-package", action="store_true", help="새 앱 패키지를 유도합니다")
    build_parser.add_argument("--package-salt", help="새 패키지 재현용 4자리 16진 salt")
    icon_source = build_parser.add_mutually_exclusive_group()
    icon_source.add_argument("--icon", help="PNG/JPEG 런처 아이콘 경로")
    icon_source.add_argument("--emoji", help="1~2 grapheme 이모지 아이콘")
    icon_source.add_argument("--glyph", help="1~2자 글리프 아이콘")
    build_parser.add_argument("--bg", help="아이콘/테마 배경색 #RRGGBB")
    build_parser.add_argument("--fg", help="글리프 전경색 #RRGGBB")
    build_parser.add_argument("--orientation", choices=("portrait", "auto", "landscape"), default="auto")
    build_parser.add_argument("--safe", choices=("pad", "immersive"), default="pad")
    build_parser.add_argument("--zoom", choices=("lock", "free"), default="free")
    build_parser.add_argument("--dark", choices=("auto", "off"), default="auto")
    build_parser.add_argument("--selectable", choices=("auto", "all", "none"), default="auto")
    build_parser.add_argument("--select-scope", action="append", default=[], help="선택 허용 CSS 셀렉터(반복 가능)")
    build_parser.add_argument("--jsx", choices=("auto", "off", "runtime"), default="auto")
    build_parser.add_argument("--transpiler", choices=("esbuild", "none"), default="esbuild")
    build_parser.add_argument("--strict-jsx", action="store_true")
    build_parser.add_argument("--allow-multifile", action="store_true")
    build_parser.add_argument("--version-name", default="1.0")
    build_parser.add_argument("--engine", choices=("c", "d1", "d2", "d3"), default="c")
    build_parser.add_argument("--refactor", choices=("none",), default="none")
    build_parser.add_argument("--out", default="./out", help="APK/리포트 출력 디렉터리")
    build_parser.add_argument("--version-code", type=int)
    build_parser.add_argument("--dry-run", action="store_true", help="패치·분석 리포트만 생성")
    build_parser.add_argument("--keep-work", action="store_true", help="$C2A_HOME/work/<buildId>를 보존합니다")
    build_parser.add_argument("--yes", action="store_true", help="엄격 모드 덮어쓰기 확인을 생략합니다")
    build_parser.add_argument("--json", action="store_true", help="NDJSON 이벤트로 출력")
    build_parser.add_argument("--encoding", help="입력 문자 인코딩(예: utf-8, cp949)")
    build_parser.add_argument("--react", choices=("auto", "inject", "off", "esm"), default="auto")
    build_parser.add_argument("--react-version", default="18.3.1")
    build_parser.add_argument("--icon-fit", choices=("fullbleed", "safe", "contain"))
    build_parser.add_argument("--icon-preview", help="원형/스퀘어클/스퀴클 미리보기 PNG 경로")
    build_parser.add_argument("--no-backup", action="store_true")
    build_parser.add_argument("--strict", action="store_true", help="경고를 오류로 승격합니다")
    build_parser.add_argument("--strict-runtime", action="store_true")
    build_parser.add_argument("--strict-imports", action="store_true")

    state_parser = commands.add_parser("state", help="패키지별 상태와 키를 관리합니다")
    actions = state_parser.add_mutually_exclusive_group()
    actions.add_argument("--list", action="store_true", help="저장된 패키지 상태를 나열")
    actions.add_argument("--forget", metavar="PKG", help="이 패키지의 상태 파일을 제거")
    actions.add_argument("--rotate-key", metavar="PKG", help="이 패키지의 영속 서명 키를 회전")
    state_parser.add_argument("--yes", action="store_true", help="경고 확인을 두 번 생략")

    serve_parser = commands.add_parser("serve", help="로컬 Web UI를 실행합니다")
    serve_parser.add_argument("--port", type=int, default=8787)
    serve_parser.add_argument("--preview-port", type=int, default=8788)
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--token", help="접속 토큰(생략하면 자동 생성)")
    serve_parser.add_argument("--open", action="store_true", help="브라우저에서 UI를 엽니다")

    commands.add_parser("version", help="버전을 출력합니다")
    return parser


def _confirm_twice(pkg: str, action: str, *, warning_detail: str | None = None) -> bool:
    for number in (1, 2):
        detail = warning_detail or f"{pkg} 패키지의 {action} 작업은 앱 업데이트 또는 서명에 영향을 줄 수 있습니다."
        print(
            f"경고 {number}/2: {detail}",
            file=sys.stderr,
        )
        try:
            answer = input(f"계속하려면 패키지명 {pkg!r}을 입력하세요: ").strip()
        except EOFError:
            return False
        if answer != pkg:
            return False
    return True


def _state_command(args: argparse.Namespace) -> int:
    if args.forget:
        pkg = args.forget
        if not args.yes and not _confirm_twice(pkg, "상태 초기화"):
            print("취소했습니다.", file=sys.stderr)
            return 1
        existed = state_module.forget(pkg)
        print(f"{pkg}: 상태 파일 {'제거됨' if existed else '없음'}")
        return 0
    if args.rotate_key:
        pkg = args.rotate_key
        validate_package(pkg)
        warning = f"{pkg}의 서명 인증서를 교체합니다. 기존 설치본은 업데이트할 수 없습니다."
        if not args.yes and not _confirm_twice(pkg, "서명 키 회전", warning_detail=warning):
            print("취소했습니다.", file=sys.stderr)
            return 1
        keystore = rotate_key_and_ensure_keystore(pkg)
        print(
            f"{pkg}: 새 certSha256={keystore.certificate_sha256}; "
            "기존 설치본은 업데이트할 수 없습니다."
        )
        return 0

    packages = state_module.list_pkgs()
    if not packages:
        print("저장된 패키지 상태가 없습니다.")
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
    result = analyze_module.analyze_file(
        args.input,
        encoding=args.encoding,
        allow_multifile=args.allow_multifile,
    )
    if args.json:
        print(analyze_module.format_report(result))
        return 0

    analysis = result.analysis
    print(f"입력: {result.input_path} ({analysis.bytes} bytes)")
    print(f"제목: {analysis.title or '(없음)'}")
    print(f"JSX: {analysis.jsx.found} ({analysis.jsx.confidence}, blocks={analysis.jsx.blocks})")
    print(f"React 전역: {analysis.react.global_used}; React 스크립트: {analysis.react.script_present}")
    print(f"외부 호스트: {', '.join(analysis.hosts) if analysis.hosts else '(없음)'}")
    print(f"상대 참조: {', '.join(analysis.relative_refs) if analysis.relative_refs else '(없음)'}")
    for warning in result.warnings:
        print(f"[{warning.severity}] {warning.code}: {warning.detail}")
    return 0


def _build_command(args: argparse.Namespace) -> int:
    options = build_module.BuildOptions(
        input_path=args.input,
        name=args.name,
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
    )
    result = build_module.build_apk(options)
    if args.json:
        rows = list(result.steps)
        rows.extend(
            CheckResult("warning", "warn", warning.get("detail", ""), warning.get("code"))
            for warning in result.report.get("warnings", [])
            if warning.get("severity") == "warn"
        )
        rows.extend(CheckResult("package", "warn", notice) for notice in result.notices)
        print_ndjson(rows, ok=True, exit_code=0, report=str(result.report_path))
        return 0

    for notice in result.notices:
        print(f"기존 앱 업데이트: {notice}")
    for warning in result.report.get("warnings", []):
        if warning.get("severity") in {"warn", "error"}:
            print(f"[{warning['severity']}] {warning['code']}: {warning['detail']}")
    if result.fresh_salt:
        print(f"package salt: {result.fresh_salt}")
    if result.apk_path:
        size = result.report["apk"]["bytes"]
        print(f"✔ {result.apk_path} ({size} bytes, v{result.version_code}, {result.duration_ms / 1000:.2f}s)")
    else:
        print(f"✔ dry-run report: {result.report_path} ({result.duration_ms / 1000:.2f}s)")
    return 0


def _serve_command(args: argparse.Namespace) -> int:
    if not 1 <= args.port <= 65535:
        raise C2AError("E0001", "포트는 1~65535 범위여야 합니다", "--port 값을 확인하세요")
    if args.preview_port != 0 and not 1 <= args.preview_port <= 65535:
        raise C2AError("E0001", "프리뷰 포트는 1~65535 또는 0(임시 포트)이어야 합니다", "--preview-port 값을 확인하세요")
    if args.preview_port != 0 and args.port == args.preview_port:
        raise C2AError("E0001", "UI와 프리뷰는 서로 다른 포트를 사용해야 합니다", "UI 포트는 8788 이외의 값을 지정하세요")
    try:
        import uvicorn

        from .web.preview import PreviewServer, ui_origin_from_host
        from .web.server import create_app, lan_ips, preferred_lan_ip
    except ImportError as exc:
        raise C2AError("E0001", "웹 의존성이 없습니다", "pip install 'c2a[web]'을 실행하세요") from exc

    token = args.token
    job_root = state_module.home_dir() / "web" / "jobs"
    app_kwargs = {
        "host": args.host,
        "port": args.port,
        "token": token,
        "storage_root": job_root,
    }
    if args.preview_port != 8788:
        app_kwargs["preview_port"] = args.preview_port
    app = create_app(**app_kwargs)
    bind_host = args.host.strip().lower()
    if bind_host == "0.0.0.0":
        addresses = sorted(lan_ips())
        advertised_host = preferred_lan_ip(set(addresses), version=4) or "127.0.0.1"
    elif bind_host == "::":
        addresses = sorted(lan_ips())
        ipv6 = preferred_lan_ip(set(addresses), version=6)
        advertised_host = f"[{ipv6}]" if ipv6 else "[::1]"
    elif ":" in bind_host and not bind_host.startswith("["):
        advertised_host = f"[{bind_host}]"
    else:
        advertised_host = args.host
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
        if bind_host == "0.0.0.0":
            print("경고(1/3): 0.0.0.0 바인딩은 모든 네트워크 인터페이스에서 요청을 받습니다.", flush=True)
            print("경고(2/3): 같은 Wi-Fi/LAN의 다른 기기도 접속할 수 있습니다.", flush=True)
            print("경고(3/3): 토큰 URL을 공유하지 말고 사용이 끝나면 서버를 종료하세요.", flush=True)
        print(f"c2a UI: {access_url}", flush=True)
        print(f"c2a preview: http://{advertised_host}:{app.state.preview_port}/preview/<job-id>/", flush=True)
        if args.open:
            import webbrowser

            webbrowser.open(access_url)
        uvicorn.run(app, host=args.host, port=args.port, access_log=False)
    finally:
        preview.close()
        app.state.jobs.close()
    return 0


def _setup_command(args: argparse.Namespace) -> int:
    def progress(item: dict[str, object]) -> None:
        print(f"[{int(item.get('progress', 0)):3d}%] {item.get('message', '')}", flush=True)

    result = toolchain_module.setup_toolchain(force=args.force, progress=progress)
    if result["status"] == "skipped":
        print("필요한 도구를 이미 사용할 수 있어 다운로드를 건너뛰었습니다.")
        return 0
    manifest = result["manifest"]
    build_tools = manifest["buildTools"]
    java = manifest["java"]
    print(f"Android Build Tools {build_tools['version']}: {build_tools['url']} (SHA-1 {build_tools['checksum']})")
    print(f"Temurin JRE {java['version']}: {java['url']} (SHA-256 {java['checksum']})")
    print(f"설치 위치: {state_module.home_dir() / 'tools'}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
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
        if args.command == "inspect":
            return _inspect_command(args)
        if args.command == "build":
            return _build_command(args)
        if args.command == "serve":
            return _serve_command(args)
        if args.command == "state":
            return _state_command(args)
    except C2AError as exc:
        print_error(exc.code, exc.msg, exc.hint, json_mode=bool(getattr(args, "json", False)))
        return exc.exit_code
    except (OSError, ValueError) as exc:
        print_error("E0001", str(exc), "입력과 C2A_HOME 권한을 확인하세요", json_mode=bool(getattr(args, "json", False)))
        return 2

    parser.error("지원하지 않는 명령입니다")
    return 2
