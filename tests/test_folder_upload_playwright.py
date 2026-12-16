from __future__ import annotations

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_folder_upload_strips_a_shared_root_for_entry_preview_and_preflight() -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=browser_path, args=["--no-sandbox"])
        try:
            page = browser.new_page()
            page.set_content((ROOT / "cli/c2a/web/static/index.html").read_text(encoding="utf-8"))
            page.evaluate(
                """() => {
                    window.__preflightFiles = null;
                    window.__openedFilePickers = [];
                    window.langFetch = async (input, options = {}) => {
                        if (String(input).includes('/api/inspect')) {
                            window.__preflightFiles = [...options.body.entries()].map(([key, value]) => [
                                key, value instanceof File ? value.name : value
                            ]);
                            return new Response(JSON.stringify({
                                htmlFiles: ['index.html'], suggestedEntry: 'index.html',
                                selectedEntry: null, warnings: []
                            }), {status: 200, headers: {'Content-Type': 'application/json'}});
                        }
                        return new Response('{}', {status: 200, headers: {'Content-Type': 'application/json'}});
                    };
                    for (const [buttonId, inputId] of [
                        ['projectFolderBrowseButton', 'projectFolder'],
                        ['projectZipBrowseButton', 'projectZip']
                    ]) {
                        const input = document.querySelector(`#${inputId}`);
                        input.click = () => window.__openedFilePickers.push(inputId);
                        document.querySelector(`#${buttonId}`).click();
                    }
                    const input = document.querySelector('#projectFolder');
                    const transfer = new DataTransfer();
                    const add = (name, path, contents) => {
                        const file = new File([contents], name, {type: 'text/plain'});
                        Object.defineProperty(file, 'webkitRelativePath', {value: path});
                        transfer.items.add(file);
                    };
                    add('index.html', 'chosen-folder/index.html', '<html><title>Folder</title></html>');
                    add('app.js', 'chosen-folder/assets/app.js', 'window.ready = true;');
                    input.files = transfer.files;
                    input.dispatchEvent(new Event('change', {bubbles: true}));
                }"""
            )
            page.wait_for_function("window.__preflightFiles !== null", timeout=5000)
            assert page.evaluate("window.__openedFilePickers") == ["projectFolder", "projectZip"]
            page.wait_for_function("document.querySelector('#entrySelect').value === 'index.html'", timeout=5000)
            result = page.evaluate(
                """async () => {
                    const form = new FormData();
                    projectFormData(form);
                    return {
                        entry: document.querySelector('#entrySelect').value,
                        selectedHtml: await selectedProjectHtml().text(),
                        buildEntry: form.get('entry'),
                        buildFiles: form.getAll('project_file').map(file => file.name),
                        preflightFiles: window.__preflightFiles
                    };
                }"""
            )
            assert result["entry"] == "index.html"
            assert result["selectedHtml"] == "<html><title>Folder</title></html>"
            assert result["buildEntry"] == "index.html"
            assert result["buildFiles"] == ["index.html", "assets/app.js"]
            preflight_uploads = [
                value for key, value in result["preflightFiles"] if key == "project_file"
            ]
            assert preflight_uploads == ["index.html", "assets/app.js"]
        finally:
            browser.close()
