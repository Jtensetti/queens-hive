"""Static imports may link only sources already admitted to this document."""
from contextlib import closing
import unittest
from unittest.mock import patch
from test_page import ENGINE
from test_module_budget import module, stream, POLICY
from test_script_integrity import SITE, tag, sri, response
from browser import Session
from transport import Reply

HELPER = b'globalThis.counter=(globalThis.counter||0)+1; export const title="Library";'
APP = b'''import { title } from "../shared/label.js?v=3";
    const a=document.createElement("a"); a.href="/library";
    a.textContent=title+" "+counter; document.querySelector("main").appendChild(a);'''
PATH = "/shared/label.js?v=3"
ENTRY = "/dist/main.js"
PAGE = "<main></main>"


class PageModules(unittest.TestCase):
    def open(self, markup, bodies, policy=POLICY,site=SITE):
        requests = []
        def deliver(key,pool,target,method,*args):
            requests.append(target)
            body = bodies[target]
            if isinstance(body,tuple):
                return response(b"",status=302,location=body[0])
            return stream(body,known=True)
        headers=(policy,) if policy else ()
        document=markup if markup.startswith("<!doctype html>") else PAGE+markup
        doc=Reply(document,site,"text/html","","","",bool(headers),headers)
        with patch("browser.fetch",return_value=doc) as navigation,patch("assets.context",return_value=object()), \
                patch("transport._exchange",side_effect=deliver),closing(Session(site,"compatible",ENGINE)) as session:
            frame=session.render()
            navigation.assert_called_once()
            self.assertEqual(session.fetch_count,0)
            return frame,sorted(requests)

    def test_from_two_origins_and_both_tag_orders(self):
        for addr in [SITE,"https://town.test:8443/path/index.html"]:
            for policy in [None,POLICY]:
                for reverse in [False,True]:
                    tags=[module(APP,ENTRY),module(HELPER,PATH)]
                    if reverse:
                        tags.reverse()
                    frame,requests=self.open(''.join(tags),{ENTRY:APP,PATH:HELPER},policy,addr)
                    self.assertEqual(requests,sorted([ENTRY,PATH]))
                    self.assertEqual(frame["scriptErrors"],0)
                    self.assertEqual([(r["data"],r["href"]) for r in frame["runs"] if r["href"]],
                                     [("Library 1",addr.split("/path")[0].rstrip("/")+"/library")])

    def test_bad_hash_missing_module_and_changed_query_never_trigger_fetch(self):
        for extra,files in [("",{}),(module(HELPER+b"!",PATH),{PATH:HELPER}),
                            (module(HELPER,"/shared/label.js?v=4"),{"/shared/label.js?v=4":HELPER}),
                            (module(HELPER,"https://other.test/x.js"),{})]:
            frame,requests=self.open(module(APP,ENTRY)+extra,{ENTRY:APP,**files})
            self.assertEqual(requests,sorted([ENTRY,*files]))
            self.assertEqual(frame["scriptErrors"],1)
            self.assertFalse(any(row["href"] for row in frame["runs"]))

    def test_classic_and_redirected_resources_do_not_become_dependencies(self):
        for extra,files in [(tag(sri(b"void 0"),PATH),{PATH:b"void 0"}),
                            (module(HELPER,PATH),{PATH:("/other.js",),"/other.js":HELPER})]:
            frame,requests=self.open(module(APP,ENTRY)+extra,{ENTRY:APP,**files})
            self.assertEqual(requests,sorted([ENTRY,*files]))
            self.assertEqual(frame["scriptErrors"],1)
            self.assertFalse(any(r["href"] for r in frame["runs"]))

    def test_import_maps_do_not_silently_change_the_requested_target(self):
        mapping='<script type="importmap">{"imports":{"/shared/label.js?v=3":"/elsewhere.js"}}</script>'
        page,requests=self.open(mapping+module(APP,ENTRY)+module(HELPER,PATH),{ENTRY:APP,PATH:HELPER})
        self.assertEqual(requests,sorted([ENTRY,PATH]))
        self.assertFalse(any(r["href"] for r in page["runs"]))

    def test_nonce_must_admit_both_entries(self):
        policy="script-src 'nonce-Y29kZQ=='"
        def src(path,nonce):
            return f'<script type="module" src="{path}" nonce="{nonce}"></script>'
        for token,linked in [("Y29kZQ==",True),("c3RvcA==",False)]:
            page,requests=self.open(src(ENTRY,"Y29kZQ==")+src(PATH,token),{ENTRY:APP,PATH:HELPER},policy)
            self.assertEqual(requests,sorted([ENTRY,PATH]) if linked else [ENTRY])
            self.assertEqual(page["scriptErrors"],int(not linked))
            self.assertEqual(any(r["href"] for r in page["runs"]),linked)

    def test_explicit_self_module_without_integrity_can_supply_dependency(self):
        plain='<script type="module" src="'+PATH+'"></script>'
        page,requests=self.open(module(APP,ENTRY)+plain,{ENTRY:APP,PATH:HELPER})
        self.assertEqual(requests,sorted([ENTRY,PATH]))
        self.assertEqual(page["scriptErrors"],0)
        self.assertEqual([(r["data"],r["href"]) for r in page["runs"] if r["href"]],
                         [("Library 1",SITE+"library")])

    def test_path_collision_with_different_bodies_cannot_supply_an_import(self):
        from script import scripts
        from document import Document
        tree=Document(SITE)
        other=b'export const title="Different"'
        tree.feed(module(APP,ENTRY)+module(HELPER,PATH)+module(other,"https://library.test:443"+PATH))
        tree.close()
        def serve(key,pool,target,method,*args):
            if target==ENTRY:
                return stream(APP,known=True)
            return stream(other if key[3]==443 else HELPER,known=True)
        with patch("assets.context",return_value=object()),patch("transport._exchange",side_effect=serve):
            sources,_=scripts(tree,SITE,"compatible",None)
        self.assertEqual(len(sources),3)
        self.assertEqual(sources.module_paths,{1:ENTRY})

    def test_duplicate_module_runs_once_and_keeps_codegen_lock(self):
        code=b'''try {Function("return 1")();document.title="Unlocked"}catch{document.title+="!"}'''
        html='<title>Start</title>'+module(code,ENTRY)*2
        page,requests=self.open(html,{ENTRY:code})
        self.assertEqual(requests,[ENTRY])
        self.assertEqual(page["title"],"Start!")
