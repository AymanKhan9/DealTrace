"""Run against the local app after make serve."""

import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
    page = browser.new_page(viewport={"width": 1366, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8731/?view=timeline")
    page.get_by_role("heading", name="Regnum Corp.").wait_for()
    page.screenshot(path=".cache/desktop.png", full_page=True)
    page.get_by_text("Mark reviewed").click()
    page.get_by_text("Use same date").click()
    page.get_by_text("Review required").wait_for()
    page.get_by_text("The evidence or dates changed.", exact=False).wait_for()
    page.get_by_text("Reset dates").click()
    page.get_by_text("Undo review").click()
    with page.expect_download() as download:
        page.get_by_text("Export CSV").click()
    assert "Regnum Corp." in Path(download.value.path()).read_text()
    page.get_by_role("button", name="Acquisition review").click()
    page.locator("mark").filter(has_text="[***]").first.wait_for()
    page.get_by_role("checkbox").check()
    page.get_by_text("Conditional actions", exact=False).wait_for()
    page.get_by_role("button", name="Clause explorer").click()
    page.get_by_text("Trace another public contract").click()
    page.locator("input[type=file]").set_input_files(
        {
            "name": "public.txt",
            "mimeType": "text/plain",
            "buffer": b'1.1 "Product" means fruit.\n2.1 Sales. Product returns are subject to Section 3.1.\n3.1 Notice. Send a receipt.',
        }
    )
    page.get_by_placeholder("Section e.g. 14.6").fill("2.1")
    page.get_by_text("Trace links").click()
    page.get_by_text("3 passages within two hops").wait_for()
    page.get_by_role("button", name="Benchmark").click()
    page.get_by_text("CUAD benchmark").wait_for()
    if Path("results/dev/summary.json").exists():
        page.get_by_text("Compare retrieved evidence").first.click()
        page.get_by_text("Gold evidence").first.wait_for()
        page.get_by_role("button", name="dense", exact=True).first.click()
        page.get_by_text("Direct retrieval", exact=False).first.wait_for()
    page.set_viewport_size({"width": 375, "height": 840})
    page.get_by_role("button", name="Menu").click()
    page.get_by_role("button", name="Rights timeline").click()
    page.screenshot(path=".cache/mobile.png", full_page=True)
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    assert not errors, errors
    print("Desktop, mobile, case, review, export, upload and results passed.")
    browser.close()
