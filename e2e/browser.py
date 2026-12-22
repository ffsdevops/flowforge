import os

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.getenv("CHROMIUM"), args=["--no-sandbox"]
    )
    p = browser.new_page(viewport={"width": 1440, "height": 920})
    p.set_default_timeout(12000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(os.getenv("BASE_URL", "http://127.0.0.1:8000"))

    def click(name):
        p.get_by_role("button", name=name, exact=True).click()

    click("Settings")
    p.get_by_placeholder("Bearer token").fill(os.environ["FLOWFORGE_TOKEN"])
    click("Connect")
    p.get_by_text("● Live", exact=False).wait_for()
    click("Security")
    p.get_by_text("Active sessions", exact=True).wait_for()
    p.get_by_text("Current session", exact=True).wait_for()
    click("Overview")
    click("Human approval")
    p.wait_for_timeout(600)
    if os.getenv("UPDATE_SCREENSHOTS"):
        p.screenshot(path="docs/builder.png")
    click("Share template")
    p.get_by_text("Copy added to Library", exact=False).wait_for()
    click("Library")
    p.get_by_role("button", name="Use template").first.click()
    click("Save & run")
    click("Approve")
    p.get_by_text("Purchase review · succeeded", exact=True).wait_for()
    click("Chaos lab")
    click("Recover on retry")
    p.get_by_text("Lab / flaky · succeeded", exact=True).wait_for()
    p.get_by_text("Attempts 2", exact=False).first.wait_for()
    click("Overview")
    if os.getenv("UPDATE_SCREENSHOTS"):
        p.screenshot(path="docs/overview.png")
    click("Event log")
    p.locator("button.line").first.wait_for()
    p.get_by_label("Event type").select_option("approved")
    p.locator("button.line .approved").first.wait_for()
    assert p.locator("button.line:not(:has(.approved))").count() == 0
    click("Analytics")
    p.get_by_text("Performance by workflow").wait_for()
    click("Settings")
    click("List accounts and credentials")
    click("Workflows")
    click("Conditional routing")
    p.locator(".react-flow__node").first.click()
    click("Preview step")
    p.locator("[role=alert]").filter(has_text="approved").wait_for()
    click("Settings")
    click("Sign out")
    p.get_by_role("alert").filter(has_text="Sign in under Settings").wait_for()
    assert not errors, errors
    print("Approval and retry passed")
