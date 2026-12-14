"""Offline Return probe. Run at repo root with --browser crownboard or a Playwright engine."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys
from unittest.mock import patch

SITE = "https://library.test/"
VALUE = "blå & vit+#"
INPUT = "<input type=search name=q>"
FORM = '<form id=f action="/find?old=1">' + INPUT + '</form>'
CASES = {
    "get": FORM,
    "external": '<form id=f action="/find"></form><input type=search name=q form=f>',
    "current": "<form>"+INPUT+"</form>",
    "cancel": FORM+"""<script>
        const events=[];
        for(const type of ['input','change','click','submit']){
            document.addEventListener(type,e=>{
                events.push(type);
                if(type==='submit'){
                    e.preventDefault();
                    if(e.submitter===null && e.target===document.querySelector('form'))
                        document.title=events.join('/')+'/'+document.querySelector('input').value;
                }
            });
        }
        </script>""",
    "rewrite": FORM+"""<script>
        document.addEventListener('submit',()=>document.querySelector('input').value+='2');
        </script>""",
    "remove": FORM+"""<script>
        document.addEventListener('input',e=>{ e.target.remove();document.title="removed" });
        </script>""",
    "button": FORM.replace(INPUT, INPUT+"<button>Go</button>"),
    "disabled_button": FORM.replace(INPUT, INPUT+"<button disabled>Go</button>"),
    "two_fields": FORM.replace(INPUT, INPUT+"<input name=more>"),
    "hidden_filter": FORM.replace(INPUT, INPUT+"<input type=hidden name=scope value=library>"),
    "hidden_button": FORM.replace(INPUT, INPUT+"<button hidden name=submit value=yes>Go</button>"),
    "unnamed": FORM.replace(INPUT,"<input type=search>"),
}
RESULT = "<title>Hit</title>"


def markup(case):
    return '<!doctype html><meta charset=utf-8><title>Start</title>'+CASES[case]


def crownboard(root):
    sys.path.insert(0,str(root/"host"))
    from browser import Session
    from transport import Reply
    rows = {}
    for case in CASES:
        requests = []
        def respond(url, *args, **kwargs):
            if not requests:
                assert url==SITE
            assert not kwargs.get("body") and url.startswith(SITE)
            requests.append(url)
            return Reply(markup(case) if len(requests)==1 else RESULT,url,"text/html","","","")
        with patch("browser.fetch",side_effect=respond), closing(Session(SITE,"compatible",root/".build/hive-page")) as session:
            page = session.render()
            field, = [k for k,c in page["controls"].items() if c["kind"]=="search"]
            control = page["controls"][field]
            button = page["submitTargets"].get(str(control["form"]))
            if button is not None:
                page = session.click(button,{field:VALUE})
            elif control.get("implicitSearch"):
                page = session.commit_search(int(field),VALUE)
            assert not page["scriptErrors"]
            rows[case] = [page["title"], *requests[1:]]
    return rows


def compare(browser):
    rows = {}
    page = browser.new_page(service_workers="block")
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror",lambda exc:errors.append(str(exc)))
    def respond(route):
        req = route.request
        if req.resource_type!="document" or req.method!="GET" or not req.url.startswith(SITE):
            errors.append("Unexpected request")
            route.abort()
            return
        requests.append(req.url)
        route.fulfill(body=markup(case) if len(requests)==1 else RESULT,content_type="text/html; charset=utf-8")
    page.route("**/*", respond)
    for case in CASES:
        requests = []
        page.goto(SITE)
        field = page.locator("input[type=search]")
        field.fill(VALUE)
        # A listener can detach the edited field before Return.
        if field.count():
            page.keyboard.press("Enter")
        page.wait_for_timeout(200)
        page.wait_for_load_state()
        rows[case] = [page.title(), *requests[1:]]
    page.close()
    if errors:
        raise RuntimeError(errors)
    return rows


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium","firefox","webkit","crownboard"), required=True)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    if args.browser=="crownboard":
        rows = crownboard(args.root.resolve())
        version = None
    else:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            with closing(getattr(pw,args.browser).launch(
                    executable_path=args.executable.resolve() if args.executable else None)) as browser:
                rows = compare(browser)
                version = browser.version
    print(json.dumps(dict(browser=args.browser,version=version,rows=rows),ensure_ascii=False,indent=2))
