"""Exercise the deal room in an isolated local browser. No API writes."""

import csv
import io
import shutil
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        errors = []
        writes = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request", lambda r: writes.append(r.url) if r.method != "GET" else None
        )
        page.set_default_timeout(4500)
        page.goto("http://127.0.0.1:8731/?view=inbox")

        def button(v):
            return page.get_by_role("button", name=v, exact=True)

        def nav(v):
            page.locator("nav").get_by_role("button", name=v).click()

        def mobile():
            page.set_viewport_size({"width": 375, "height": 820})
            assert page.evaluate("document.body.scrollWidth <= innerWidth"), (
                page.locator("h1").inner_text()
            )
            page.set_viewport_size({"width": 1366, "height": 900})

        def example(v):
            button("Example " + v).click()
            button("Extract transfer").click()
            expect(page.get_by_label("Assignor", exact=True)).to_have_value(
                "Regnum Corp."
            )
            expect(button("Confirm and add")).to_be_disabled()
            page.get_by_label("I checked").check()
            button("Confirm and add").click()
            expect(page.locator(".notice")).to_contain_text("Added")

        def download(v):
            with page.expect_download() as event:
                button(v).click()
            return Path(event.value.path()).read_text(encoding="utf-8-sig")

        nav("Review queue")
        page.locator(".review-form select").select_option("Reviewed")
        button("Save review").click()
        page.locator(".review-list button").filter(has_text="§1.27").click()
        page.locator(".review-form select").select_option("Reviewed")
        button("Save review").click()
        nav("Evidence inbox")
        example("A")
        mobile()
        nav("Rights timeline")
        expect(page.locator(".chain h2")).to_contain_text("Juniper")
        expect(page.locator(".timeline button")).to_have_count(4)
        mobile()
        nav("Review queue")
        expect(button("Recheck · 1")).to_be_visible()
        expect(button("Reviewed · 1")).to_be_visible()
        nav("Evidence changes")
        page.get_by_label("Rights effective on").fill("2022-01-10")
        page.get_by_label("Later cutoff", exact=True).fill("2022-01-14")
        expect(page.locator(".compare-pair h3").last).to_contain_text("Juniper")
        assert "Illustrative" in download("Download memo")
        nav("Evidence inbox")
        example("B")
        nav("Conflicts")
        expect(page.locator(".conflict-box")).to_contain_text("Competing assignees")
        expect(page.locator(".conflict-box")).to_contain_text("Juniper")
        expect(page.locator(".conflict-box")).to_contain_text("Harbor")
        mobile()
        nav("Rights timeline")
        expect(page.locator(".chain h2")).to_have_text("Unresolved transfer")
        expect(button("Mark reviewed")).to_be_disabled()
        nav("Ask DealTrace")
        button("Who held the license?").click()
        expect(page.locator(".ask-result h3")).to_contain_text("Unresolved")
        page.get_by_label("Question", exact=True).fill(
            "Who held the license on December 31, 2021 with evidence through 2021-12-31?"
        )
        button("Ask").click()
        expect(page.locator(".ask-result h3")).to_contain_text("Vyera")
        expect(page.locator(".ask-result")).not_to_contain_text("Juniper")
        page.get_by_label("Question", exact=True).fill("Who held it in 2021?")
        button("Ask").click()
        expect(page.get_by_role("alert")).to_contain_text("complete date")
        page.get_by_label("Question", exact=True).fill("What is the EBITDA?")
        button("Ask").click()
        expect(page.locator(".ask-result h3")).to_have_text("Insufficient evidence")
        mobile()
        nav("Evidence inbox")
        page.get_by_label("Reason for change").fill("Illustrative duplicate")
        button("Withdraw source").click()
        expect(page.locator(".notice")).to_contain_text("withdrawn")
        nav("Evidence map")
        expect(page.locator(".map-canvas")).to_contain_text("Juniper")
        expect(page.locator(".map-canvas")).not_to_contain_text("Harbor")
        page.locator(".edge-node").filter(has_text="Juniper").click()
        expect(page.locator(".map-inspect")).to_contain_text("Juniper")
        page.locator(".vertex").filter(has_text="SevenScore").click()
        expect(page.locator(".map-inspect")).to_contain_text("Third recital")
        button("Clause paths").click()
        expect(page.locator(".clause-node")).to_have_count(3)
        page.locator(".clause-node button").filter(has_text="§2.6").click()
        expect(page.locator(".map-inspect")).to_contain_text("Competitive Products")
        page.locator(".vertex").filter(has_text="§1.19").click()
        expect(page.locator(".map-inspect")).to_contain_text("Change of Control")
        mobile()
        nav("Acquisition review")
        page.get_by_label("Assume a qualifying").check()
        page.get_by_label("Closing date").fill("2026-01-31")
        page.get_by_label("Binding agreement date").fill("2026-04-10")
        expect(page.locator(".simulator")).to_contain_text("2026-07-31")
        expect(page.locator(".simulator")).to_contain_text("2026-07-09")
        rows = list(csv.DictReader(io.StringIO(download("Export scenario"))))
        assert any(r["Planning date"] == "2026-07-31" for r in rows)
        mobile()
        nav("Closing readiness")
        expect(page.locator(".desk")).to_contain_text("2026-07-09")
        expect(page.locator(".desk")).to_contain_text("Remove illustrative")
        assert "Hypothetical" in download("Closing CSV")
        mobile()
        page.reload()
        expect(page.locator(".register")).to_contain_text("Withdrawn")
        expect(page.locator(".register")).to_contain_text("Juniper")
        assert not errors, errors
        assert not writes, writes
        browser.close()
        print(
            "Inbox, dated conflict, rechecks, questions, map, planning, dashboard, persistence and mobile checks passed."
        )


if __name__ == "__main__":
    run()
