"""Exercise both release targets without reading credentials or contacting Ship."""

import mimetypes
import shutil
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

LOCAL = "http://127.0.0.1:8731/"
SITE = "https://dealtrace.invalid/release/"


def check():
    with (
        sync_playwright() as pw,
        zipfile.ZipFile(Path("results/dealtrace-site.zip")) as site,
    ):
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
        page = browser.new_page(viewport={"width": 1366, "height": 840})
        page.set_default_timeout(6000)
        failures = []
        page.on("pageerror", lambda exc: failures.append(str(exc)))
        page.on(
            "console",
            lambda msg: (
                failures.append(msg.text[:160]) if msg.type == "error" else None
            ),
        )

        def route(request):
            url = request.request.url
            if url.startswith(SITE):
                path = urlparse(url).path[len("/release/") :]
                if not path or path.endswith("/"):
                    path += "index.html"
                if path in site.namelist():
                    return request.fulfill(
                        body=site.read(path),
                        content_type=mimetypes.guess_type(path)[0]
                        or "application/octet-stream",
                    )
            if (
                url == LOCAL + "personal"
                and request.request.post_data == '{"action":"load"}'
            ):
                return request.fulfill(json={"record": None})
            if url.startswith(LOCAL) and request.request.method == "GET":
                return request.continue_()
            failures.append("Unexpected request " + url[:90])
            return request.abort()

        page.route("**/*", route)

        def fits():
            assert page.evaluate("document.body.scrollWidth <= innerWidth"), (
                page.url,
                page.viewport_size,
            )

        def button(name):
            return page.get_by_role("button", name=name, exact=True)

        for root in (LOCAL, SITE):
            for mode, width in [
                ("light", 1366),
                ("dark", 390),
                ("light", 320),
                ("dark", 1024),
            ]:
                page.emulate_media(
                    color_scheme=mode,
                    reduced_motion="reduce" if width < 400 else "no-preference",
                )
                page.set_viewport_size({"width": width, "height": 800})
                page.goto(root)
                expect(page.locator("h1")).to_contain_text("Every clause")
                page.wait_for_function(
                    "[...document.querySelectorAll('.l-frame img')].some(i=>i.checkVisibility()&&i.naturalWidth>0)"
                )
                if width < 768:
                    button("Open navigation").click()
                button("Product").click()
                expect(page.locator("#l-menu")).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.locator("#l-menu")).to_be_hidden()
                if width < 768:
                    page.keyboard.press("Escape")
                fits()
                button("Follow the exception").click()
                expect(page.locator(".l-pane mark")).to_have_text(
                    "retain a single archival copy"
                )
                button("Verify the finding").click()
                expect(page.locator(".l-result")).to_have_text(
                    "Only for legal compliance"
                )
                page.locator("#faq summary").first.click()
                expect(page.locator("#faq details[open]")).to_have_count(1)
                fits()
            page.goto(root + "browser/#hydradb")
            expect(page.locator("dialog")).to_be_visible()
            if root == LOCAL:
                expect(page.get_by_label("HydraDB API key", exact=True)).to_be_visible()
            else:
                expect(page.get_by_label("HydraDB API key", exact=True)).to_have_count(
                    0
                )
                expect(page.get_by_text("Download personal package")).to_be_visible()
            button("Close settings").click()
            button("Try a fictional NDA").click()
            expect(page.locator(".n-find")).to_have_count(17)
            page.get_by_role("searchbox").fill("retention")
            expect(page.locator(".n-find")).to_have_count(1)
            page.locator(".n-detail article button").first.click()
            expect(page.locator(".n-source mark")).to_be_visible()
            button("Close document").click()
            button("Assess").click()
            expect(page.locator(".n-edit select")).to_be_focused()
            button("Save & continue").click()
            expect(page.locator(".n-meta")).to_contain_text("1 of 17 reviewed")
            with page.expect_download():
                button("Evidence JSON").click()
            page.set_viewport_size({"width": 375, "height": 820})
            fits()
            button("Benchmarks").click()
            expect(page.locator("#v6-title")).to_be_visible()
            fits()
            button("Review").click()
            page.goto(root + "demo/")
            expect(page.locator(".n-detail")).to_contain_text("single archival copy")
            fits()
            print(
                "Local" if root == LOCAL else "Static",
                "navigation, reader, sample, key boundaries, citations, exports and benchmark passed.",
                flush=True,
            )
        page.set_viewport_size({"width": 1280, "height": 840})
        page.goto(LOCAL + "?view=timeline")
        expect(page.locator(".chain h2")).to_contain_text("Regnum")
        page.keyboard.press("Control+k")
        page.get_by_label("Search case tools").fill("map")
        page.keyboard.press("Enter")
        expect(page.locator(".map-canvas")).to_be_visible()
        for view in (
            "timeline",
            "acquisition",
            "evidence",
            "clauses",
            "conflicts",
            "reviews",
            "map",
            "closing",
            "ask",
            "drafts",
            "inbox",
            "desk",
            "nda",
            "benchmark",
        ):
            page.goto(LOCAL + "?view=" + view)
            page.locator("h1").first.wait_for()
            for width in (320, 390, 768, 1024, 1440):
                page.set_viewport_size({"width": width, "height": 820})
                if not page.evaluate("document.body.scrollWidth <= innerWidth"):
                    failures.append(
                        (view, width, page.evaluate("document.body.scrollWidth"))
                    )
        browser.close()
        assert not failures, failures[:12]
        print("Shortcut and all workspace routes passed at five widths.")


if __name__ == "__main__":
    check()
