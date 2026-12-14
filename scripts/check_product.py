"""Check the two comparison workflows in a fresh, local browser context."""

import csv
import io
import shutil
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
        page = browser.new_page(viewport={"width": 1366, "height": 860})
        errors = []
        writes = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request", lambda r: writes.append(r.url) if r.method != "GET" else None
        )
        page.set_default_timeout(5000)
        page.goto("http://127.0.0.1:8731/?view=timeline")

        def button(name):
            return page.get_by_role("button", name=name, exact=True)

        def nav(name):
            page.locator("nav").get_by_role("button", name=name).click()

        def download(name):
            with page.expect_download() as event:
                button(name).click()
            return Path(event.value.path()).read_text(encoding="utf-8-sig")

        def mobile():
            page.set_viewport_size({"width": 375, "height": 840})
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            page.set_viewport_size({"width": 1366, "height": 860})

        button("Compare evidence").click()
        expect(page.locator(".compare-pair h3").first).to_contain_text("Vyera")
        expect(page.locator(".compare-pair h3").last).to_contain_text("Regnum")
        expect(page.locator(".evidence-table .reviewed")).to_have_count(3)
        page.locator(".stress summary").click()
        stress = page.locator(".stress")
        expect(stress.locator("h3")).to_contain_text("Regnum")
        button("Assignment agreement").click()
        expect(stress.locator("h3")).to_contain_text("Vyera")
        expect(stress).to_contain_text("Report only")
        export = download("Download source test")
        assert (
            "HYPOTHETICAL" in export
            and "Excluded" in export
            and "Report only" in export
        )
        assert "HYPOTHETICAL" not in download("Download memo")
        button("Restore sources").click()
        button("Regnum 8-K").click()
        expect(stress.locator("h3")).to_contain_text("Regnum")
        button("Restore sources").click()
        page.get_by_label("Withhold the 2020 recital", exact=False).check()
        expect(stress.locator("h3")).to_contain_text("Vyera")
        expect(stress).to_contain_text("Disconnected")
        mobile()
        button("License agreement").click()
        expect(stress.locator("h3")).to_contain_text("No connected party")
        expect(stress.locator(".stress-follow")).to_contain_text("§1.27")
        expect(page.locator(".compare-pair h3").last).to_contain_text("Regnum")
        page.get_by_label("Earlier cutoff").fill("2022-01-07")
        expect(page.locator(".memo-result")).to_contain_text("No change")
        link = page.get_by_role("link", name="Open dated link").get_attribute("href")
        assert link and "baseline=2022-01-07" in link
        page.goto("http://127.0.0.1:8731/" + link)
        expect(page.locator(".memo-result")).to_contain_text("No change")
        page.get_by_label("Later cutoff", exact=True).fill("2021-01-01")
        expect(page.get_by_role("alert")).to_be_visible()
        button("Reset comparison").click()
        button("Open earlier timeline").click()
        expect(page.locator(".chain h2")).to_contain_text("Vyera")
        nav("Review queue")
        page.get_by_label("Review note").fill("Internal note 195")
        page.locator(".review-form select").select_option("Reviewed")
        button("Save review").click()
        nav("Evidence changes")
        expect(page.locator(".impact-list .recheck")).to_have_count(1)
        memo = download("Download memo")
        assert "Vyera" in memo and "Regnum" in memo and "Internal note 195" not in memo
        assert (
            "Recheck" in memo
            and "Third recital" in memo
            and "https://www.sec.gov" in memo
        )
        page.get_by_label("Include saved notes").check()
        assert "Internal note 195" in download("Download memo")
        page.emulate_media(media="print")
        expect(page.locator(".print-sources").last).to_be_visible()
        expect(page.locator(".memo-actions")).not_to_be_visible()
        assert len(page.pdf(format="A4")) > 5000
        page.emulate_media(media="screen")
        button("Review §2.1 at later cutoff").click()
        expect(page.locator(".review-detail .warning")).to_contain_text("Regnum")
        nav("Compare drafts")
        button("Load example").click()
        button("Compare documents").click()
        expect(page.locator(".draft-result h3")).to_have_text("3 changed sections")
        expect(page.locator(".dependency").last).to_contain_text("§3.1 → §2.1 → §1.1")
        page.locator(".proof summary").last.click()
        expect(page.locator(".proof[open] mark")).to_have_count(2)
        page.locator(".dependency .followup summary").last.click()
        task = page.locator(".dependency .followup").last
        task.get_by_label("Assigned to").fill("Buyer team")
        task.get_by_label("Review by").fill("2026-12-15")
        task.get_by_label("Status").select_option("Investigate")
        task.get_by_label("Review note").fill("Check closing condition")
        mobile()
        rows = list(csv.DictReader(io.StringIO(download("Export impact CSV"))))
        assert all(None not in row and None not in row.values() for row in rows)
        assert any(
            row["Dependent clause"] == "§3.1"
            and "Restricted Product" in row["Evidence"]
            and row["Review status"] == "Investigate"
            and row["Assigned to"] == "Buyer team"
            and row["Draft note"] == "Check closing condition"
            for row in rows
        )
        nav("Rights timeline")
        nav("Compare drafts")
        expect(page.locator(".dependency .followup").last).to_contain_text("Buyer team")
        revised = page.locator(".draft-inputs textarea").last
        original = revised.input_value()
        revised.fill(original + " Extra.")
        button("Compare documents").click()
        expect(page.locator(".dependency .followup").last).not_to_contain_text(
            "Buyer team"
        )
        revised.fill(original)
        button("Compare documents").click()
        expect(page.locator(".dependency .followup").last).to_contain_text("Buyer team")
        page.once("dialog", lambda dialog: dialog.accept())
        button("Clear both drafts").click()
        for i, text in enumerate(
            ["1.1 Term\n2.1 See Section 1.1.", "2.1 See Section 1.1."]
        ):
            page.locator(".draft-inputs input").nth(i).set_input_files(
                {
                    "name": f"version{i}.txt",
                    "mimeType": "text/plain",
                    "buffer": text.encode(),
                }
            )
            expect(page.locator(".draft-inputs textarea").nth(i)).to_have_value(text)
        button("Compare documents").click()
        expect(page.locator(".draft-result")).to_contain_text("1 unresolved")
        rows = list(csv.DictReader(io.StringIO(download("Export impact CSV"))))
        assert all(None not in row and None not in row.values() for row in rows)
        assert any(row["Change"] == "Unresolved" for row in rows)
        button("Test a license edit").click()
        button("Model removal").click()
        button("Trace impact").click()
        expect(page.locator(".dependency").last).to_contain_text("§14.6 → §2.6 → §1.27")
        mobile()
        page.locator(".dependency .to-review").last.click()
        expect(page.locator(".review-detail h3")).to_have_text("Assignment")
        expect(button("Recheck · 1")).to_be_visible()
        nav("Compare drafts")
        button("Restore wording").click()
        button("Trace impact").click()
        expect(page.locator(".draft-result h3")).to_have_text("No section changes")
        nav("Clause explorer")
        button("Test a change to §14.6").click()
        expect(page.get_by_label("License section")).to_have_value("14.6")
        expect(page.locator(".draft-result")).to_have_count(0)
        page.goto("http://127.0.0.1:8731/?view=drafts")
        expect(button("Load example")).to_be_visible()
        assert not errors, errors
        assert not writes, writes
        browser.close()
        print(
            "Case cutoffs, memo, print, files, graph paths, simulation, review isolation and mobile passed."
        )


if __name__ == "__main__":
    run()
