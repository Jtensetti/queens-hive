"""Run URL and URLSearchParams in the same isolated realm as page scripts."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "host"))
from browser import Session
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT / ".build/hive-page"))

CASES = {
    "form": r"""
        const p = new URLSearchParams("?q=r%C3%B6da+hus&q=tr%C3%A4d&&empty&=a=b&plus=%2B");
        check(p.size === 5 && p.get("q") === "röda hus" && p.getAll("q").join(":") === "röda hus:träd");
        check(p.get("missing") === null && p.get("empty") === "" && p.get("") === "a=b");
        check(p.get("plus") === "+" && String(p) === "q=r%C3%B6da+hus&q=tr%C3%A4d&empty=&=a%3Db&plus=%2B");
        check(String(new URLSearchParams("??x=y")) === "%3Fx=y");
        check(String(new URLSearchParams({q:"A B+~!'()*-_."})) === "q=A+B%2B%7E%21%27%28%29*-_.");
    """,
    "mutations": r"""
        const p = new URLSearchParams([["z", 1], ["a","first"], ["z",2], ["a","last"]]);
        const copy = new URLSearchParams(p);
        p.set("z", 3);
        check(String(p) === "z=3&a=first&a=last" && copy.getAll("z").length === 2);
        p.append("a", "last");
        p.set("new", false);
        check(p.has("a","last") && !p.has("a","missing") && p.has("a",undefined));
        p.delete("a","last");
        p.delete("new");
        check(String(p) === "z=3&a=first");
        copy.sort();
        check(String(copy) === "a=first&a=last&z=1&z=2");
        const unicode = new URLSearchParams([["\ue000",1],["😀",2]]);
        unicode.sort();
        check([...unicode.keys()][0] === "😀");
    """,
    "iteration": r"""
        const p = new URLSearchParams(new Map([["a",1],["b",2]]));
        const iterator = p.entries();
        iterator.next().value[1] = "changed";
        p.append("c", 3);
        check(p.get("a") === "1" && [...iterator].length === 2);
        check([...p.keys()].join("") === "abc" && [...p.values()].join("") === "123");
        const seen = [];
        p.forEach(function (v,k,owner) {
            check(owner === p && this === seen);
            this.push(k+v);
            if (k === "b") p.append("d", 4);
        }, seen);
        check(seen.join("") === "a1b2c3d4");
        check(p[Symbol.iterator] === p.entries && Object.prototype.toString.call(p) === "[object URLSearchParams]");
    """,
    "url_live_query": r"""
        const url = new URL("https://EXAMPLE.test:443/a?q=two%20words~#keep");
        const params = url.searchParams;
        check(url.href === "https://example.test/a?q=two%20words~#keep");
        params.append("name", "a+b");
        check(url.href === "https://example.test/a?q=two+words%7E&name=a%2Bb#keep");
        url.search = "?a=1&b=2";
        check(params === url.searchParams && params.get("b") === "2");
        const iter = params.entries();
        check(iter.next().value[0] === "a");
        url.search = "x=3&y=4";
        check(iter.next().value[1] === "4");
        url.href = "http://localhost:8000/query?k#end";
        check(params === url.searchParams && params.has("k"));
        params.delete("k");
        check(url.search === "" && url.href === "http://localhost:8000/query#end");
    """,
    "url_resolution": r"""
        const base = "https://example.test/a/b/index.htm?q=1#ref";
        const url = new URL("../c/./räk smörgås?q=a b#x y", base);
        check(url.origin === "https://example.test");
        check(url.pathname === "/a/c/r%C3%A4k%20sm%C3%B6rg%C3%A5s");
        check(url.search === "?q=a%20b" && url.hash === "#x%20y");
        check(new URL("?page=3",base).href === "https://example.test/a/b/index.htm?page=3");
        check(new URL("#new",base).href === "https://example.test/a/b/index.htm?q=1#new");
        check(String(new URL("//Site.test:443",base)) === "https://site.test/");
        check(URL.canParse("/x",base) && URL.parse("https://host:70000") === null);
        // Restricted value object only. Browser navigation is validated separately by the host.
        check(!URL.canParse("file:///example") && !URL.canParse("https://user:pass@example.test/"));
    """,
    "opaque_url": r"""
        const u = new URL("data:text/plain,héllo  ?theme=red#top");
        check(u.origin === "null" && u.pathname === "text/plain,h%C3%A9llo %20");
        u.searchParams.delete("theme");
        check(u.href === "data:text/plain,h%C3%A9llo %20#top");
        const mail = new URL("mailto:user@example.test?subject=Hello World");
        mail.searchParams.set("subject","Hello again");
        mail.pathname = "/not/a/path";
        mail.host = "other.test";
        mail.protocol = "https:";
        check(mail.href === "mailto:user@example.test?subject=Hello+again");
        check(new URL("#x",mail).href === mail.href + "#x" && !URL.canParse("/x",mail));
    """,
    "hierarchical_non_special_url": r"""
        const u = new URL("aaa:/b");
        check(u.href === "aaa:/b" && u.origin === "null" && u.protocol === "aaa:");
        check(u.host === "" && u.hostname === "" && u.pathname === "/b");
        check(URL.canParse("aaa:/b") && URL.canParse(undefined,"aaa:/b"));
        check(new URL(undefined,"aaa:/b").href === "aaa:/undefined");
        check(new URL("../c","aaa:/x/y").href === "aaa:/c");
        check(new URL("//host/c",u).href === "aaa://host/c");
        check(new URL("aaa:///b").href === "aaa:///b");
        check(new URL(String.raw`aaa:/b\\c`).href === String.raw`aaa:/b\\c`);
        u.host="other:99";
        check(u.href === "aaa://other:99/b" && u.origin === "null");
        u.pathname=String.raw`/b\\c`;
        check(u.href === String.raw`aaa://other:99/b\\c`);
        check(new URL("aaa://host:80/").href === "aaa://host:80/");
        const hostname = new URL("aaa:/b");
        hostname.hostname="other";
        check(hostname.href === "aaa://other/b");
        const emptyPath = new URL("aaa://host/x");
        emptyPath.pathname="";
        check(emptyPath.href === "aaa://host" && emptyPath.pathname === "");
        const guardedPath = new URL("aaa:/x");
        guardedPath.pathname="//b";
        check(guardedPath.href === "aaa:/.//b" && guardedPath.pathname === "//b");
        check(new URL("aaa:b").pathname === "b" && !URL.canParse("/x","aaa:b"));
    """,
    "invalid": r"""
        const p = new URLSearchParams("x=%E2%82%AC%ZZ%F0%9F&y=%FF%41%00&z=%ED%A0%80");
        check(p.get("x") === "€%ZZ\ufffd" && p.get("y") === "\ufffdA\0" && p.get("z") === "\ufffd\ufffd\ufffd");
        const r = new URLSearchParams({"\ud800":"a","\udfff":"b"});
        check(r.size === 1 && String(r) === "%EF%BF%BD=b");
        for (const bad of [() => new URLSearchParams([[1]]), () => new URLSearchParams([[1,2,3]]),
                           () => p.append("a"), () => p.get(), () => p.set("x",Symbol())]) {
            let threw = false;
            try { bad(); } catch (e) { threw = e instanceof TypeError; }
            check(threw);
        }
    """
}


class URLSearchParamsTests(unittest.TestCase):
    def test_opaque_urls_do_not_enable_fetch(self):
        html = """<p>waiting</p><script>
            const urls = [new URL("data:text/plain,local"), new URL("mailto:user@example.test"),
                          new URL("aaa:/local")];
            Promise.all(urls.map(url => fetch(url).then(()=>"sent", ()=>"blocked")))
                .then(results => document.querySelector("p").textContent=results.join(","));
        </script>"""
        reply = Reply(html,"https://example.test/","text/html","TLS","group","cipher")
        with patch("browser.fetch",return_value=reply) as network:
            session = Session(reply.address,"compatible",ENGINE)
            self.addCleanup(session.close)
            page = session.render()
            self.assertEqual(network.call_count,1)  # Only the initial document.
            self.assertIn("blocked,blocked,blocked",[r["data"] for r in page["runs"]])

    def test_document_scripts(self):
        for name, script in CASES.items():
            with self.subTest(case=name):
                html = ("<p>waiting</p><script>function check(ok){if(!ok)throw new Error('check')}"
                        + script + "document.querySelector('p').textContent='passed';</script>")
                reply = Reply(html,"https://example.test/","text/html","TLS","group","cipher")
                with patch("browser.fetch",return_value=reply):
                    session = Session(reply.address,"compatible",ENGINE)
                try:
                    page = session.render()
                    self.assertEqual(page["javascript"],"active")
                    self.assertEqual(page["scriptErrors"],0)
                    self.assertIn("passed",[r["data"] for r in page["runs"]])
                finally:
                    session.close()
