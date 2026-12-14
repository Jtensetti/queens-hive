"""Measure the geometry fixtures in a separate, network-blocked Playwright browser."""
import argparse
import json

from playwright.sync_api import sync_playwright
from test_geometry import CHANGES, FROZEN, HTML, RESIZE, RESIZED, SETUP, SITE, measure


def compare(browser):
    page = browser.new_page(service_workers="block")
    rows = []
    errors = []

    def respond(route):
        if route.request.url == SITE and route.request.resource_type == "document":
            route.fulfill(body=html, content_type="text/html; charset=utf-8")
        else:
            errors.append("Unexpected request")
            route.abort()

    def check(name, width, script, expected, resize=None):
        page.set_viewport_size({"width":width, "height":800})
        page.goto(SITE)
        page.evaluate("()=>{" + script + "}")
        if resize:
            page.set_viewport_size({"width":resize, "height":800})
            page.wait_for_function("document.title !== 'Geometry'", timeout=3000)
        title = page.title()
        try:
            actual = json.loads(title)
        except json.JSONDecodeError:
            actual = title
        rows.append(dict(case=name, width=width, actual=actual, expected=expected,
                         matched=actual == expected))

    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.route("**/*", respond)
    try:
        html = FROZEN["html"]
        for row in FROZEN["rows"]:
            check(row["case"], row["width"], FROZEN["script"][row["case"]], json.loads(row["chromium"]))
        html = HTML
        for name, (code, expected) in CHANGES.items():
            check(name, 800, measure(code), expected)
        check("resize to 480", 800, SETUP + RESIZE, RESIZED, resize=480)
        return dict(version=browser.version, errors=errors,
                    matched=sum(r["matched"] for r in rows), rows=rows)
    finally:
        page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "firefox", "webkit"), default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(executable_path=args.executable)
        try:
            print(json.dumps(dict(browser=args.browser, **compare(browser)), indent=2))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
