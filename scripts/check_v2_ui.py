"""Exercise the completed results screen privately with smoke traces."""

import argparse
import json
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--version", choices=("v2", "v3"), default="v2")
version = parser.parse_args().version
folder = Path("results") / (version + "-smoke")
report = json.loads((folder / "summary.json").read_text())
with (folder / "traces.jsonl").open() as f:
    example = next(
        r
        for r in map(json.loads, f)
        if r["gold"] and any(h["path"] for h in r["arms"]["graph"]["passages"])
    )
for arm in example["arms"].values():
    arm["hits"] = [
        {
            **p,
            "passage": "Smoke fixture",
            "probability": p["score"],
            "snippets": [h for h in arm["hits"] if h["start"] == p["start"]],
        }
        for p in arm["passages"]
    ]
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route(
        "**/api/results", lambda route: route.fulfill(json={version + "-dev": report})
    )
    page.route(
        "**/api/examples/" + version + "-dev",
        lambda route: route.fulfill(json={"graph": example}),
    )
    page.goto("http://127.0.0.1:8731/?view=timeline")
    page.get_by_role("button", name="Benchmark").click()
    page.get_by_text("What counts as a win?").click()
    page.get_by_text("Compare retrieved evidence").click()
    page.get_by_text(
        "Strongest linked evidence"
        if version == "v2"
        else "Linked to an earlier passage",
        exact=False,
    ).first.wait_for()
    page.get_by_text("Predicted spans", exact=False).first.click()
    page.get_by_role("button", name="shuffled", exact=True).click()
    page.get_by_text("Shuffled control", exact=False).first.wait_for()
    for width in (1366, 375):
        page.set_viewport_size({"width": width, "height": 860})
        assert page.evaluate("document.body.scrollWidth<=innerWidth")
    assert not errors, errors
    browser.close()
    print(
        f"{version} intervals, linked passages, span drilldown, shuffled control and mobile layout passed."
    )
