"""Compare HTML paragraph boundaries to one network-blocked reference engine."""
import argparse
import json

from playwright.sync_api import sync_playwright
from test_paragraphs import parse


def cases():
    blocks = ("address article aside blockquote center details dialog dir div dl fieldset "
              "figcaption figure footer form h1 h2 h3 h4 h5 h6 header hgroup listing main "
              "menu nav ol pre search section summary table ul hr li dt dd")
    markup = {s: f'<p id="a">one<{s}>two</{s}></p><p id="b">three</p>' for s in blocks.split()}
    markup["hr"] = markup["hr"].replace("</hr>", "")
    markup.update({
        "empty": "</p>",
        "repeat": "</p></p><p>x</p></p>",
        "button": '<p id="a"><button></p><span></span></button></p>',
        "nested": '<p id="a"><button><div>text</div></button></p>',
        "inline": '<p id="a"><span>hi</span></p>',
        "table_cell": ('<p id="a"><table><tbody><tr><td><p id="c"></p></td></tr></tbody>'
                       '</table></p><p id="b"></p>'),
        "article": '<article><p id="a">one<figure>two</figure>three</p></article>',
        "list": '<ul><li><p id="a">a<li>b</li></ul>',
        "description": '<dl><dt><p id="a">one<dd>two</dd></dl>',
        "small": '<p id="a"><small>text</small></p><p id="b"></p>',
        "object": '<p id="a"><object></p><span></span></object></p>',
    })
    for key, source in markup.items():
        yield key, "<!doctype html>", source
        if key in ("table","table_cell","empty","button","object","search","li","nested"):
            yield "no-doctype-" + key, "", source


def compare(browser):
    page = browser.new_page(service_workers="block")
    page.route("**/*", lambda route: route.abort())
    failures = {}
    total = 0
    for key, prefix, source in cases():
        tree = parse(source, prefix)
        actual = []
        for node in tree.nodes[3:]:  # Skip the document, html and body wrappers.
            parent = tree.nodes[node["parent"]]
            actual.append([node["tag"],node["ident"],parent["tag"],parent["ident"]])
        html = prefix + "<html><body>" + source + "</body></html>"
        expected = page.evaluate("""html => {
            const doc = new DOMParser().parseFromString(html, "text/html");
            return Array.from(doc.body.querySelectorAll("*"),
                n => [n.localName, n.id, n.parentNode.localName, n.parentNode.id]);
        }""", html)
        total += 1
        if actual != expected:
            failures[key] = {"expected": expected, "actual": actual}
    return {"version": browser.version, "total": total, "failures": failures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium","firefox","webkit"), required=True)
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(executable_path=args.executable)
        try:
            report = compare(browser)
        finally:
            browser.close()
    print(json.dumps(dict(browser=args.browser, **report)))
    raise SystemExit(int(bool(report["failures"])))
