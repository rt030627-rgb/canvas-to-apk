from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
SPIKE_DIR = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("p3_cdn_bundler", SPIKE_DIR / "bundler.py")
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load the isolated P3 bundler")
BUNDLER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = BUNDLER
SPEC.loader.exec_module(BUNDLER)

TAILWIND_FIXTURE = SPIKE_DIR / "fixtures" / "tailwind-play-cdn.html"
SRI_FIXTURE = SPIKE_DIR / "fixtures" / "bootstrap-sri.html"
CHROMIUM_PATH = os.environ.get("P3_CHROMIUM_PATH", "/usr/bin/chromium")


def _render_offline(index_html: Path, expected: str) -> dict[str, Any]:
    requested_urls: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=CHROMIUM_PATH)
        context = browser.new_context()
        context.set_offline(True)
        page = context.new_page()
        page.on("request", lambda request: requested_urls.append(request.url))
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto(index_html.resolve().as_uri(), wait_until="load", timeout=15_000)
        if expected == "tailwind":
            page.wait_for_function(
                "getComputedStyle(document.querySelector('#tailwind-probe')).backgroundColor "
                "!== 'rgba(0, 0, 0, 0)'",
                timeout=15_000,
            )
            observed = page.locator("#tailwind-probe").evaluate(
                "el => ({background: getComputedStyle(el).backgroundColor, padding: getComputedStyle(el).padding})"
            )
            assert observed["background"] == "rgb(37, 99, 235)", observed
            assert observed["padding"] != "0px", observed
        elif expected == "bootstrap-sri":
            page.wait_for_function(
                "getComputedStyle(document.querySelector('#bootstrap-probe')).paddingLeft === '12px'",
                timeout=15_000,
            )
            observed = page.locator("#bootstrap-probe").evaluate(
                "el => ({paddingLeft: getComputedStyle(el).paddingLeft, "
                "buttonColor: getComputedStyle(el).getPropertyValue('--bs-btn-color').trim()})"
            )
            assert observed["paddingLeft"] == "12px", observed
            assert observed["buttonColor"] == "#fff", observed
        else:
            raise ValueError(f"unknown offline rendering check: {expected}")
        context.close()
        browser.close()
    non_file = [url for url in requested_urls if not url.startswith("file:")]
    if non_file:
        raise AssertionError(f"offline page attempted a non-file request: {non_file}")
    if console_errors or page_errors:
        raise AssertionError(f"browser errors: console={console_errors}, page={page_errors}")
    return {
        "offline_mode": True,
        "requested_urls": requested_urls,
        "non_file_requests": non_file,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "render_observation": observed,
    }


def _bundle_fixture(source: Path, output: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    html = source.read_text(encoding="utf-8")
    result = BUNDLER.bundle_html(html, base_url=source.resolve().as_uri())
    if not result.successful:
        raise RuntimeError(json.dumps(result.report, ensure_ascii=False, indent=2))
    result.write(output)
    report = result.report["offline"]
    assert isinstance(report, dict)
    return result.report, report


def validate(output_dir: Path) -> dict[str, Any]:
    if not Path(CHROMIUM_PATH).exists():
        raise FileNotFoundError(f"Chromium executable not found: {CHROMIUM_PATH}")
    if output_dir.exists():
        raise FileExistsError(f"refusing to overwrite evidence directory: {output_dir}")
    output_dir.mkdir(parents=True)
    tailwind_dir = output_dir / "tailwind"
    sri_dir = output_dir / "sri"
    tailwind_report, _tailwind_offline = _bundle_fixture(TAILWIND_FIXTURE, tailwind_dir)
    tailwind_render = _render_offline(tailwind_dir / "index.html", "tailwind")
    sri_report, sri_offline = _bundle_fixture(SRI_FIXTURE, sri_dir)
    sri_render = _render_offline(sri_dir / "index.html", "bootstrap-sri")
    sri_downloads = sri_offline.get("downloads", [])
    if not isinstance(sri_downloads, list) or not any(
        item.get("sri_verified") and item.get("removed_sri") for item in sri_downloads
    ):
        raise AssertionError("the official SRI fixture was not verified and recorded")
    return {
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "repository": "rt030627-rgb/canvas-to-apk",
        "commit": os.environ.get("P3_VALIDATION_COMMIT", "uncommitted-worktree"),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "chromium_executable": CHROMIUM_PATH,
        },
        "user_agent": BUNDLER.CHROME_USER_AGENT,
        "gate_1_tailwind": {
            "source_fixture": str(TAILWIND_FIXTURE.relative_to(ROOT)),
            "report": tailwind_report,
            "offline_render": tailwind_render,
            "render_gate": "PASS",
            "play_cdn_notice": "development only; not for production",
        },
        "gate_2_sri_resource": {
            "source_fixture": str(SRI_FIXTURE.relative_to(ROOT)),
            "report": sri_report,
            "offline_render": sri_render,
            "sri_gate": "PASS",
            "render_gate": "PASS",
            "source_reference": "https://getbootstrap.com/docs/5.3/getting-started/introduction/",
        },
        "gate_4_android_device_airplane_mode": "미실행(본구현 후 Android 실기 대기)",
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One-time live CDN evidence run; never invoked by pytest or CI."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=SPIKE_DIR / "evidence" / "live-validation",
        help="new evidence directory; existing directories are not overwritten",
    )
    args = parser.parse_args()
    evidence = validate(args.output)
    report_path = args.output / "live-validation.json"
    report_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    print(f"evidence_json={report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
