"""Exercise the local case and CSV in a fresh browser context with no database writes."""

import csv
import re
import shutil
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
        page = browser.new_page(viewport={"width": 1366, "height": 860})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(6000)
        page.goto("http://127.0.0.1:8731/?view=timeline")

        def button(name):
            return page.get_by_role("button", name=name, exact=True)

        def nav(name):
            page.locator("nav").get_by_role("button", name=name).click()

        button("Use same date").click()
        expect(page.locator(".chain h2")).to_contain_text("Vyera")
        nav("Review queue")
        expect(page.locator(".review-detail")).to_contain_text("Vyera Pharmaceuticals")
        page.get_by_label("Assigned to").fill("Deal team")
        page.locator(".review-list button").filter(has_text="§1.27").click()
        page.locator(".review-list button").filter(has_text="§2.1").click()
        expect(page.get_by_label("Assigned to")).to_have_value("Deal team")
        page.get_by_label("Review by").fill("2026-12-15")
        page.get_by_label("Review note").fill('=check, "grant"\nnext transfer')
        page.locator(".review-form select").select_option("Reviewed")
        button("Save review").click()
        expect(page.get_by_role("status")).to_contain_text("Saved §2.1")
        page.locator(".review-list button").filter(has_text="§1.27").click()
        page.locator(".review-form select").select_option("Reviewed")
        button("Save review").click()
        expect(button("Reviewed · 2")).to_be_visible()
        button("Change dates").click()
        button("Reset dates").click()
        expect(page.locator(".chain h2")).to_contain_text("Regnum")
        page.get_by_role(
            "button", name=re.compile("1 to recheck · Open review queue")
        ).click()
        expect(button("Recheck · 1")).to_be_visible()
        expect(button("Reviewed · 1")).to_be_visible()
        expect(page.locator(".review-detail .warning")).to_contain_text(
            "Vyera Pharmaceuticals, LLC → Regnum Corp."
        )
        expect(page.get_by_label("Assigned to")).to_have_value("Deal team")
        expect(page.get_by_label("Review by")).to_have_value("2026-12-15")
        with page.expect_download() as download:
            button("Export CSV").click()
        with Path(download.value.path()).open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        assert all(None not in r and None not in r.values() for r in rows)
        item = next(r for r in rows if r["Source"] == "§2.1")
        assert item["Review"] == "Recheck" and item["Owner"] == "Deal team"
        assert (
            item["Last decision"] == "Reviewed"
            and "Third recital" in item["Added records"]
        )
        assert item["Change"] == "Licensee evidence changed"
        assert item["Review note"].startswith("'=check")
        assert item["Previous licensee"].startswith("Vyera")
        assert next(r for r in rows if r["Source"] == "§1.27")["Review"] == "Reviewed"
        page.get_by_label("Review note").fill("Request missing instrument")
        page.locator(".review-form select").select_option("Investigate")
        button("Save review").click()
        page.reload()
        nav("Review queue")
        page.get_by_text("Decision history · 2").click()
        expect(page.locator(".review-record")).to_have_count(2)
        expect(page.locator(".review-record").last).to_contain_text("grant")
        nav("Clause explorer")
        page.get_by_placeholder("Find a clause").fill("1.104")
        page.locator(".scroll button").filter(
            has=page.locator("span", has_text=re.compile("^§1\\.104$"))
        ).first.click()
        button("Add to review queue").click()
        expect(page.locator(".review-detail h3")).to_contain_text("Territory")
        page.get_by_text("Read source and references").click()
        expect(page.locator(".review-detail .source").last).to_be_visible()
        page.set_viewport_size({"width": 375, "height": 840})
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()
        print(
            "Review history, selective recheck, persistence, clause tracking, export and mobile width passed."
        )


if __name__ == "__main__":
    run()
