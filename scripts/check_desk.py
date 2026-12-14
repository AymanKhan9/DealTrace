"""Full browser regression in disposable rooms. The graph store stays local."""

import os
import shutil
import socket
import tempfile
import threading
import zipfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright

from dealtrace.desk.api import router
from dealtrace.desk.verify import verify


def test_ui(server_url, folder):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        page.set_default_timeout(30000)
        expect.set_options(timeout=30000)

        def timed(response):
            if response.request.method == "POST":
                timing = response.request.timing
                print(
                    response.url.split("?")[0].rsplit("/", 1)[-1],
                    response.status,
                    round(timing["responseStart"]),
                    "ms",
                    flush=True,
                )

        page.on("response", timed)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def button(label):
            return page.get_by_role("button", name=label, exact=True)

        def capture(name):
            if os.environ.get("DESK_CAPTURE"):
                page.screenshot(path=f".cache/v5-{name}.png")
            assert page.locator("body").evaluate(
                "el=>el.scrollWidth<=window.innerWidth"
            )

        try:
            page.goto(server_url + "/?view=desk&room=practice")
            button("Open practice matter").click()
            expect(button("Review source")).to_be_visible()
            capture("schedule")
            button("Review source").click()
            expect(button("Preview impact")).to_be_visible()
            capture("reader")
            page.get_by_label("To", exact=True).fill("Northwind Bio")
            button("Preview impact").click()
            expect(page.get_by_role("alert")).to_contain_text("recipient")
            page.get_by_label("To", exact=True).fill("Meridian Pharma")
            button("Preview impact").click()
            expect(page.locator("dialog")).to_contain_text("2 approvals would reopen")
            capture("preview")
            button("Confirm evidence").click()
            expect(page.locator(".d-impact")).to_contain_text(
                "2 reopened · 4 unchanged"
            )
            capture("reopened")
            button("Re-approve").click()
            expect(page.locator("#evidence .d-status")).to_have_text("Approved")
            page.reload()
            expect(page.locator("#evidence h2")).to_have_text("Meridian Pharma")
            page.locator(".d-cite").last.click()
            expect(page.locator("mark")).to_contain_text("Meridian Pharma")
            button("Return").click()
            page.locator(".d-finding").nth(1).click()
            button("Find supporting consent").click()
            page.locator(".d-doc").first.click()
            page.get_by_label("Transfer covered by consent").select_option(index=1)
            button("Preview impact").click()
            button("Confirm evidence").click()
            expect(page.locator("#evidence h2")).to_have_text("1 of 1 evidenced")
            button("Handoff").click()
            with page.expect_download() as download:
                page.get_by_text("Download ZIP").click()
            path = folder / "handoff.zip"
            download.value.save_as(path)
            check = verify(path)
            assert check["internally_consistent"] and check["sources"] == 2
            offline = browser.new_page()
            with zipfile.ZipFile(path) as archive:
                offline.set_content(archive.read("index.html").decode())
            expect(offline.locator("article")).to_have_count(6)
            expect(offline.locator("article").first).to_contain_text("Meridian Pharma")
            expect(offline.locator("article").nth(1)).to_contain_text(
                "Northwind Bio hereby consents"
            )
            assert offline.locator("script").count() == 0
            offline.close()
            if os.environ.get("DESK_SAMPLE"):
                output = Path(os.environ["DESK_SAMPLE"])
                output.parent.mkdir(exist_ok=True, parents=True)
                with output.open("xb") as f:
                    f.write(path.read_bytes())
            button("Close").click()
            page.set_viewport_size({"width": 390, "height": 844})
            capture("phone")
            page.get_by_label("Evidence through").fill("2026-06-15")
            expect(page.locator(".d-finding").first).to_contain_text("Arbor Health")
            page.get_by_text("My room", exact=True).click()
            button("Import agreement").click()
            page.locator("input[type=file]").set_input_files(
                {
                    "name": "license.htm",
                    "mimeType": "text/html",
                    "buffer": b"<p>2.1 Everly grants to Bay Labs an exclusive US license effective May 1, 2025.</p>",
                }
            )
            page.get_by_label("Received in this room").fill("2025-05-14")
            button("Import and review").click()
            page.get_by_placeholder("US sales").fill("US sales")
            page.get_by_placeholder("Full name").fill("Morgan")
            capture("phone-reader")
            button("Preview impact").click()
            button("Confirm evidence").click()
            expect(page.locator("#evidence h2")).to_have_text("Bay Labs")
            expect(page.locator(".d-finding")).to_have_count(3)
            assert not errors, errors
            print(
                "Practice, local import, sign-off, consent, mobile layout and offline bundle passed"
            )
        except Exception:
            print("Browser errors", errors)
            print("Alerts", page.locator("[role=alert]").all_text_contents())
            page.screenshot(path=".cache/v5-failed.png")
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        os.environ["DEALTRACE_DESK_ROOT"] = tmp
        api = FastAPI()
        api.state.graph_receipt = {"store": "local"}
        api.include_router(router)
        api.mount("/", StaticFiles(directory="web/dist", html=True), name="web")
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(api, log_level="warning", proxy_headers=False)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            test_ui("http://127.0.0.1:" + str(sock.getsockname()[1]), Path(tmp))
        finally:
            server.should_exit = True
            thread.join(timeout=10)
