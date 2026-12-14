"""Run the portable history and timing cases in one isolated reference engine.

    python3 tests/history_compare.py --browser firefox

Install Playwright separately. No reference browser is used by Queen's Hive.
"""
import argparse
import hashlib
import json
from pathlib import Path

from test_history_push import HistoryPush, PAGE, START, expected_output
from test_user_timing import PROBE

CASES = (
    "test_js_traversal_restores_cloned_state_and_event_order",
    "test_native_traversal_preserves_forward_after_rejection_and_prunes_on_push",
    "test_hash_assignment_encodes_once_and_duplicate_is_a_noop",
    "test_empty_location_fragment_keeps_delimiter_and_deduplicates",
    "test_distinct_state_at_identical_url_and_replace_after_back",
)


class Reference(HistoryPush):
    def open(self, html=PAGE):
        self.requests, self.errors = [], []

        def serve(route):
            self.requests.append(route.request.url)
            if route.request.url == START.split("#")[0]:
                route.fulfill(status=200, content_type="text/html", body=html)
            else:
                route.abort()

        self.context.route("**/*", serve)
        self.page = self.context.new_page()
        self.page.set_default_timeout(3000)
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.goto(START)

    def step(self, action, url, index, length, state, previous=None):
        page = self.page
        if action == -1:
            page.go_back()
        elif action == 1:
            page.go_forward()
        else:
            page.locator("#"+action).click()
        # A traversal can change state even at an identical URL. Wait for
        # the expected event sequence, then check for unexpected extra events.
        expected = expected_output(url, length, state, previous)
        page.wait_for_function("""([url, values]) => location.href === url &&
            document.querySelector('#out').textContent === JSON.stringify(values)""", arg=[url, expected])
        page.wait_for_timeout(75)
        self.assertEqual(page.url, url)
        self.assertEqual(json.loads(page.locator("#out").inner_text()), expected)
        self.assertEqual(self.errors, [])
        self.result["actions"].append(action)
        if action == "reject":
            self.result["identity_preserved"] = page.locator("#reject").get_attribute("data-same") == "true"
        return dict(runs=[dict(data="Book", href=page.locator("a").evaluate("a => a.href"))])


def compare(browser):
    tests = {}
    for name in CASES:
        case = Reference(name)
        case.context = browser.new_context(service_workers="block")
        case.result = tests[name] = dict(actions=[])
        try:
            getattr(case, name)()
            case.assertEqual(case.requests, [START.split("#")[0]])
            case.result["requests"] = len(case.requests)
        except Exception as error:
            case.result["error"] = str(error)
        finally:
            case.context.close()
    page = browser.new_page(offline=True, service_workers="block")
    try:
        timing = json.loads(page.evaluate("() => {" + PROBE + "\nreturn document.title;}"))
    finally:
        page.close()
    hashes = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
              for name in ("test_history_push.py", "test_user_timing.py")}
    return dict(version=browser.version, tests=tests, timing=timing, sources=hashes)


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", required=True, choices=("chromium", "firefox", "webkit"))
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(executable_path=args.executable,
                                                  proxy={"server":"http://127.0.0.1:1"})
        try:
            result = compare(browser)
        finally:
            browser.close()
    print(json.dumps(dict(browser=args.browser, **result), indent=2))
    return int(result["timing"] != [True]*34 or any("error" in v for v in result["tests"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
