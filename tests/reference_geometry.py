"""Measure the geometry fixtures in a separate, network-blocked Playwright browser."""
import argparse
import asyncio
import json

from playwright.async_api import async_playwright
from test_geometry import (CHANGES, CSS_CASES, FROZEN, HTML, RESIZE, RESIZED, SETUP,
                           SITE, css_html, measure)


async def compare(browser):
    page = await browser.new_page(service_workers="block")
    page.set_default_timeout(5000)
    rows = []
    errors = []

    async def respond(route):
        if route.request.url == SITE and route.request.resource_type == "document":
            await route.fulfill(body=html, content_type="text/html; charset=utf-8")
        else:
            errors.append("Unexpected request")
            await route.abort()

    async def check(name, width, script, expected, resize=None):
        await page.set_viewport_size({"width":width, "height":800})
        await page.goto(SITE)
        await page.evaluate("()=>{" + script + "}")
        if resize:
            await page.set_viewport_size({"width":resize, "height":800})
            await page.wait_for_function("document.title !== 'Geometry'", timeout=3000)
        title = await page.title()
        try:
            actual = json.loads(title)
        except json.JSONDecodeError:
            actual = title
        return dict(case=name, width=width, actual=actual, expected=expected, matched=actual == expected)

    page.on("pageerror", lambda exc: errors.append(str(exc)))
    await page.route("**/*", respond)
    try:
        html = FROZEN["html"]
        for row in FROZEN["rows"]:
            rows.append(await check(row["case"], row["width"], FROZEN["script"][row["case"]],
                              json.loads(row["chromium"])))
        html = HTML
        for name, (code, expected) in CHANGES.items():
            rows.append(await check(name, 800, measure(code), expected))
        rows.append(await check("resize to 480", 800, SETUP + RESIZE, RESIZED, resize=480))
        css_rows = []
        for name, (css, code, expected) in CSS_CASES.items():
            html = css_html(css)
            css_rows.append(await check(name, 800, measure(code), expected))
        return dict(version=browser.version, errors=errors,
                    css=dict(matched=sum(r["matched"] for r in css_rows), rows=css_rows),
                    matched=sum(r["matched"] for r in rows), rows=rows)
    finally:
        await page.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "firefox", "webkit"), default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    async with async_playwright() as pw:
        browser = await getattr(pw, args.browser).launch(executable_path=args.executable)
        try:
            print(json.dumps(dict(browser=args.browser, **await compare(browser)), indent=2))
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
