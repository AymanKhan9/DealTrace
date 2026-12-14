"""Check the running read-only preview and local app without sending cloud requests."""

import shutil

import httpx
from playwright.sync_api import expect, sync_playwright

LOCAL = "http://127.0.0.1:8731"
PREVIEW = "http://127.0.0.1:8732"


def compare():
    with httpx.Client(trust_env=False) as client:
        for effective, cutoff in [
            ("2019-12-31", "2019-12-31"),
            ("2021-06-01", "2022-01-07"),
            ("2021-12-31", "2021-12-31"),
            ("2021-12-31", "2022-01-07"),
        ]:
            params = {"effective": effective, "cutoff": cutoff}
            local, hosted = [
                client.get(url + "/api/case", params=params).raise_for_status().json()
                for url in (LOCAL, PREVIEW)
            ]
            assert not hosted.pop("inbox_store")
            local.pop("inbox_store", None)
            assert local.pop("graph_store", {"store": "local"})["store"] == "local"
            receipt = hosted.pop("graph_store")
            assert receipt["store"] == "ship" and receipt["operation"] == "read only"
            assert (receipt["nodes"], receipt["edges"], receipt["two_hop_paths"]) == (
                17,
                18,
                11,
            )
            assert hosted == local, (effective, cutoff)
        for route in ("/api/trace", "/api/inbox/index"):
            assert client.post(PREVIEW + route, json={}).status_code == 403


def workflow():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda req: (
                errors.append(req.method)
                if req.method != "GET" or not req.url.startswith(PREVIEW + "/")
                else None
            ),
        )
        page.goto(PREVIEW + "/?view=map")

        def button(name):
            return page.get_by_role("button", name=name, exact=True)

        def nav(name):
            page.locator("nav").get_by_role("button", name=name).click()

        expect(page.locator(".ship-store")).to_contain_text("11 two-hop paths verified")
        page.locator(".ship-store summary").click()
        expect(page.locator(".ship-store code")).to_be_visible()
        expect(page.locator(".map-canvas")).to_contain_text("Regnum")
        page.locator(".vertex").filter(has_text="SevenScore").click()
        expect(page.locator(".map-inspect")).to_contain_text("Third recital")
        button("Clause paths").click()
        page.locator(".clause-node button").filter(has_text="§2.6").click()
        expect(page.locator(".map-inspect")).to_contain_text("Competitive Products")
        nav("Clause explorer")
        expect(page.get_by_text("Trace another public contract")).to_have_count(0)
        nav("Evidence inbox")
        expect(
            page.get_by_text("The Ship collection is read-only.", exact=False)
        ).to_be_visible()
        nav("Ask DealTrace")
        button("Who held the license?").click()
        expect(page.locator(".ask-result h3")).to_contain_text("Regnum")
        page.get_by_label("Question", exact=True).fill(
            "Who held the license on December 31, 2021 with evidence through 2021-12-31?"
        )
        button("Ask").click()
        expect(page.locator(".ask-result h3")).to_contain_text("Vyera")
        page.set_viewport_size({"width": 375, "height": 820})
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    compare()
    workflow()
    print(
        "Four matching snapshots, write protection, map, clauses, inbox and dated answers passed."
    )
