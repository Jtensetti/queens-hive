"""Run the same four synthetic DOM fixtures in a separate reference browser."""
import argparse
import json
from playwright.sync_api import sync_playwright
from test_components import LIFECYCLE, CREATION, TEMPLATE, SEARCH

URL = "https://library.test/books/?q=hive"


def compare(browser, name, source):
    page = browser.new_page(service_workers="block")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def respond(route):
        req = route.request
        if req.url == URL and req.method == "GET":
            route.fulfill(body=source,content_type="text/html; charset=utf-8")
        elif req.url == "https://library.test/books/find" and req.method == "POST" and req.post_data == "q=hive":
            route.fulfill(json=[dict(title="Alpha",path="/one"),dict(title="Beta",path="/two")])
        else:
            errors.append("Unexpected request")
            route.abort()

    try:
        page.route("**/*",respond)
        page.goto(URL)
        if name=="search":
            page.wait_for_selector("a",timeout=3000)
        return dict(text=page.locator("body").inner_text(),
                    links=page.locator("a").evaluate_all("aa=>aa.map(a=>[a.textContent,a.href])"),
                    errors=errors)
    finally:
        page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser",choices=("chromium","webkit","firefox"),default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw,args.browser).launch(executable_path=args.executable)
        try:
            fixtures = dict(lifecycle=LIFECYCLE,creation=CREATION,template=TEMPLATE,search=SEARCH)
            results = {name:compare(browser,name,source) for name,source in fixtures.items()}
            print(json.dumps(dict(browser=args.browser,version=browser.version,results=results),indent=2))
        finally:
            browser.close()


if __name__=="__main__":
    main()
