"""Replay the Crownboard scripted form-filter fixtures offline in a reference browser."""
import argparse
import json
from pathlib import Path
import unittest
import sys

from playwright.sync_api import sync_playwright
from test_checked_state import CheckedState, URL


def compare(browser):
    # Reuse the fixture bodies and their check() assertions verbatim. Only the
    # page loader and the act of submitting a form are browser-specific.
    class Reference(CheckedState):
        def run_page(self, markup):
            # WebKit rejects navigation in offline mode before Playwright can
            # fulfill it. Intercept the whole context before the first page
            # opens. Only the two synthetic GETs below ever receive a response.
            context = browser.new_context(service_workers="block")
            self.addCleanup(context.close)
            context.route("**/*", self.route(markup))
            page = context.new_page()
            self.addCleanup(page.close)
            page.set_default_timeout(5000)
            errors = self.record["errors"]
            page.on("pageerror", lambda exc: errors.append(str(exc)))

            page.goto(URL)
            self.record["output"] = page.locator("#out").text_content()
            # A failed check() prevents the final output assignment. Keep the
            # actual selection and the GET below even when the script threw.
            self.record["entries"] = page.locator("form#filters").evaluate(
                "form => String(new URLSearchParams(new FormData(form)))")
            self.assertEqual(self.record["submissions"], [])
            return page

        def route(self, markup):
            errors = self.record["errors"]
            def respond(route):
                request = route.request
                if request.method == "GET" and request.url == URL:
                    route.fulfill(body=markup, content_type="text/html; charset=utf-8")
                elif request.method == "GET" and request.url.startswith(URL+"search?"):
                    self.record["submissions"].append(request.url)
                    route.fulfill(body="<p>Books</p>", content_type="text/html")
                else:
                    errors.append("Unexpected request")
                    route.abort()

            return respond

        def assert_submission(self, page, expected):
            self.record["expected"] = expected
            page.get_by_role("button", name="Search", exact=True).click()
            page.wait_for_url(URL+"search?*")
            self.assertEqual(self.record["entries"], expected)
            self.assertEqual(self.record["submissions"], [URL+"search?"+expected])

    results = {}
    for test in unittest.defaultTestLoader.getTestCaseNames(CheckedState):
        if test.startswith("test_no_script_"):
            continue
        case = Reference(test)
        case.record = dict(errors=[], submissions=[])
        result = case.run()
        case.record["complete"] = not result.errors and "entries" in case.record
        case.record["passed"] = (result.wasSuccessful() and not case.record["errors"] and
                                 "entries" in case.record and case.record["entries"]==case.record["output"])
        for _, details in result.failures + result.errors:
            lines = details.strip().splitlines()
            case.record["errors"].append(next((s for s in lines if "Error:" in s), lines[-1]))
        results[test.removeprefix("test_")] = case.record
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium","webkit","firefox"), default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--measure", action="store_true", help="Record reference differences as warnings, fail on incomplete runs")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw,args.browser).launch(executable_path=args.executable)
        try:
            results = compare(browser)
            report = dict(browser=args.browser, version=browser.version, results=results)
        finally:
            browser.close()
    raw = json.dumps(report, indent=2, ensure_ascii=False)+"\n"
    if args.report:
        args.report.write_text(raw, encoding="utf-8")
    print(raw, end="")
    if not results or not all(item["complete"] for item in results.values()):
        raise SystemExit(2)
    mismatches = [name for name,item in results.items() if not item["passed"]]
    print(args.browser,report["version"],len(results)-len(mismatches),"/",len(results),file=sys.stderr)
    if mismatches:
        if not args.measure:
            raise SystemExit(1)
        print(f"::warning::{args.browser} differences: {', '.join(mismatches)}",file=sys.stderr)


if __name__=="__main__":
    main()
