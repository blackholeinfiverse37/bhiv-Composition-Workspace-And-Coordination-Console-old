"""Run the Composer workflow in a real browser against an isolated local server."""

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def wait_for_ready(base_url: str, server: subprocess.Popen) -> None:
    for _ in range(60):
        if server.poll() is not None:
            raise RuntimeError("Composer stopped during startup")
        try:
            with urlopen(f"{base_url}/readyz", timeout=1):
                return
        except URLError:
            time.sleep(0.1)
    raise RuntimeError("Composer did not become ready")


def exercise_workflow(page, base_url: str) -> None:
    page.goto(base_url, wait_until="domcontentloaded")
    objective = page.get_by_role("textbox", name="What do you want to accomplish?")
    query = page.get_by_role("searchbox", name="Search by name, ID, or purpose")
    search = page.get_by_role("button", name="Search", exact=True)
    validate = page.get_by_role("button", name="Validate draft")
    status = page.locator("#capabilityStatus")
    expect(page.get_by_role("heading", name="Build a composition")).to_be_visible()
    expect(status).to_contain_text("3 versions found")
    expect(validate).to_be_disabled()

    def discovery_loading(route):
        expect(status).to_contain_text("Loading capabilities")
        route.continue_()

    discovery = "**/composer/capabilities?*"
    page.route(discovery, discovery_loading, times=1)
    query.fill("unmatched term")
    search.click()
    expect(status).to_contain_text("No capabilities match")

    page.route(discovery, lambda route: route.fulfill(status=503, body=""), times=1)
    search.click()
    expect(status).to_contain_text("registry is unavailable")

    objective.fill("Write a research report")
    query.fill("Document Writer")
    search.click()
    expect(status).to_contain_text("1 version found")
    page.get_by_role("button", name="Add to draft").click()
    expect(validate).to_be_enabled()
    validate.click()
    expect(page.locator("#compositionReviewStatus")).to_have_text("Draft passed validation.")
    graph = page.get_by_role("region", name="Dependency graph")
    graph.get_by_role("button", name="Document Writer").click()
    expect(graph.get_by_role("status")).to_contain_text("Document Writer requires Core Analyzer")

    page.get_by_label("Simulate missing permissions").check()
    validate.click()
    expect(page.locator("#compositionReviewStatus")).to_contain_text("Draft needs changes")
    expect(page.get_by_text("requires permission", exact=False).first).to_be_visible()
    expect(page.get_by_role("button", name="Save revision")).to_be_hidden()

    page.get_by_text("Service status and integrations", exact=True).click()
    page.get_by_role("button", name="Check service status").click()
    expect(page.locator("#workspaceReadiness")).to_have_text("Ready")
    expect(page.locator("#integrationHealth")).to_contain_text("Niyantran Kendra")
    page.get_by_text("About this capability", exact=True).click()
    expect(page.locator("#composerIdentity")).to_contain_text("Rhugved Chavan")
    expect(page.locator("#discoveryOutcome")).to_contain_text("HTTP 200")


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as temp:
        database = Path(temp, "browser.sqlite3").as_posix()
        env = dict(os.environ, COMPOSER_LOCAL_DEMO="1", COMPOSER_DATABASE_URL=f"sqlite:///{database}")
        server = subprocess.Popen(
            [sys.executable, "-B", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
             "--port", str(port), "--no-proxy-headers", "--no-access-log", "--log-level", "warning"],
            cwd=root, env=env,
        )
        try:
            wait_for_ready(base_url, server)
            with sync_playwright() as playwright:
                browser_path = os.getenv("COMPOSER_BROWSER_PATH")
                browser = playwright.chromium.launch(executable_path=browser_path)
                try:
                    exercise_workflow(browser.new_page(), base_url)
                finally:
                    browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    print("Browser checks passed: loading, empty, error, disabled, validation, graph and service status.")


if __name__ == "__main__":
    main()
