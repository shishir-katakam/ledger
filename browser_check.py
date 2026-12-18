"""Launch the app with a fresh temporary database and exercise the UI."""

import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

root = Path(__file__).parent
product = (root / "name.txt").read_text().strip()


def exercise(p):
    c = p.click

    def fill(id, v):
        p.fill("#" + id, v)

    def text(id, s):
        expect(p.locator("#" + id)).to_contain_text(s)

    p.wait_for_selector(".node")
    c("#in")
    c("#fit")
    c('.node[aria-label="Pricing"]')
    text("inspector", "monthly")
    c("#list")
    c("#new")
    fill("topic", "Queue")
    fill("body", "Use Redis for background jobs")
    fill("source", "Review 19")
    c("#commit")
    text("inspector", "Redis")
    c("#revise")
    fill("body", "Move jobs to RabbitMQ")
    c("#commit")
    text("inspector", "RabbitMQ")
    c('[data-restore="1"]')
    c("#commit")
    text("inspector", "v3")
    c("#extract")
    fill("origin", "Kickoff")
    fill("notes", "Caching: Valkey\nUse DynamoDB for analytics")
    c("#analyze")
    text("content", "2 recognized")
    c("#import")
    text("listview", "Valkey")
    c("#pack")
    fill("task", "caching")
    c("#build")
    text("context", "Valkey")
    with p.expect_download() as dl:
        c("#jsonl")
    assert "Valkey" in dl.value.path().read_text()
    with p.expect_download() as receipt:
        c("#saveReview")
    subprocess.run(
        [
            sys.executable,
            "verify_context.py",
            str(dl.value.path()),
            str(receipt.value.path()),
        ],
        check=True,
        capture_output=True,
    )
    c("#explain summary")
    text("explain", "Kickoff")
    c("#close")
    fill("query", "queue")
    text("title", "Search results")
    fill("query", "")
    c("#map")
    c("#timeline" if p.viewport_size["width"] > 1050 else "#mobiletime")
    p.locator("[data-snapshot]").last.click()
    text("inspector", "Singapore")
    c("#compare")
    text("comparison", "Singapore")
    text("comparison", "Mumbai")
    with p.expect_download() as diff:
        c("#saveChanges")
    assert "DynamoDB" in diff.value.path().read_text()
    c("#close")
    c("#latest")
    text("inspector", "DynamoDB")
    c("#remove")
    c("#forget")
    text("notice", "removed")
    c("#project")
    fill("newSpace", "Orion")
    c("#openSpace")
    text("subtitle", "0 memories")
    c("#project")
    c('[data-space="Atlas"]')
    text("space", "Atlas")
    c("#extract")
    fill("origin", "Design review")
    fill("notes", "\n".join(f"Theme {i}: Setting {i}" for i in range(7)))
    c("#analyze")
    text("content", "7 recognized")
    c("#import")
    p.wait_for_selector("#nextGroup")
    c("#fit")
    start_range = p.inner_text("#mapRange")
    c("#nextGroup")
    assert start_range != p.inner_text("#mapRange")
    assert p.locator(".node.selected").count() == 1
    assert p.eval_on_selector("#canvas", "el=>el.scrollWidth<=el.clientWidth+2")
    c("#prevGroup")
    text("mapRange", start_range)
    if p.viewport_size["width"] <= 1050:
        with p.expect_download() as export:
            c("#mobileexport")
        assert "Theme 6" in export.value.path().read_text()
    c("#account")
    c("#exit")
    p.wait_for_selector("#login")
    fill_login = p.locator("input[name=username]")
    fill_login.fill("unknown")
    p.fill("input[name=password]", "invalid")
    c("#login button")
    text("issue", "Check your")
    c("#try")
    p.wait_for_selector(".avatar")


def run():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        port = int(os.getenv("TEST_PORT", "8749"))
        url = f"http://127.0.0.1:{port}"
        proc = subprocess.Popen(
            [sys.executable, "manage.py", "demo", "--port", str(port)],
            cwd=root,
            env=dict(
                os.environ,
                DB_PATH=tmp + "/test.db",
                SECURE_COOKIE="0",
                PUBLIC_ORIGIN="",
            ),
            stdout=open(tmp + "/server.log", "w"),
            stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(250):
                try:
                    urllib.request.urlopen(url + "/health", timeout=1)
                    break
                except OSError:
                    time.sleep(0.1)
            for browser in os.getenv("BROWSERS", "chromium,firefox").split(","):
                path = os.getenv("CHROMIUM_PATH") if browser == "chromium" else None
                b = getattr(pw, browser).launch(executable_path=path)
                for w in [1440, 390]:
                    page = b.new_page(
                        viewport=dict(width=w, height=960),
                        reduced_motion="reduce" if w == 390 else "no-preference",
                    )
                    errors = []
                    page.on("pageerror", lambda ex: errors.append(str(ex)))
                    page.set_default_timeout(11000)
                    page.goto(url)
                    page.wait_for_selector(".node")
                    page.wait_for_timeout(650)
                    if os.getenv("SHOTS"):
                        page.screenshot(
                            path=os.environ["SHOTS"] + "/" + product + str(w) + ".png",
                            full_page=True,
                        )
                    if os.getenv("AXE"):
                        page.evaluate(Path(os.environ["AXE"]).read_text())
                        results = page.evaluate(
                            "async()=> (await axe.run()).violations.map(v=>[v.id,v.impact,v.nodes.map(n=>n.target.join()).slice(0,8)])"
                        )
                        print(product, browser, w, "axe", results, flush=True)
                        assert not results, results
                    for width in (
                        [320, 360, 375, 390]
                        if w == 390
                        else [768, 820, 1024, 1280, 1440]
                    ):
                        page.set_viewport_size(dict(width=width, height=960))
                        assert page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        ), width
                    exercise(page)
                    assert not errors, errors
                    print(product, browser, w, "PASS", flush=True)
                    page.close()
                b.close()
        except Exception:
            print(Path(tmp + "/server.log").read_text()[-600:])
            if "page" in locals():
                print(errors)
                print(page.locator("body").inner_text(timeout=1500)[-650:])
            raise
        finally:
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    run()
