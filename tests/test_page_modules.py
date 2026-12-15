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
            if target not in bodies:
                return response(b"",status=404)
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

    def test_unlisted_nested_static_closure_is_registered_before_root_runs(self):
        root=b'import { title } from "./a.js"; document.title=title;'
        middle=b'export { title } from "../shared/title.js";'
        leaf='export const title="Öppet";'.encode()
        frame,requests=self.open(module(root,ENTRY),{
            ENTRY:root,"/dist/a.js":middle,"/shared/title.js":leaf})
        self.assertEqual(requests,sorted([ENTRY,"/dist/a.js","/shared/title.js"]))
        self.assertEqual(frame["scriptErrors"],0)
        self.assertEqual(frame["title"],"Öppet")

    def test_skipping_a_large_script_preserves_space_for_a_static_dependency(self):
        root = b'import { title } from "./a.js"; document.title=title;'
        leaf = b'export const title="Loaded";'
        big = b'/*too large*/'.ljust(100)
        small = b'document.title="Wrong";'
        markup = module(root,ENTRY)+'<script src="/big.js"></script><script src="/tiny.js"></script>'
        with patch("script.MAX_SCRIPT_BYTES",len(root)+len(leaf)):
            frame,requests = self.open(markup,{
                ENTRY:root,"/dist/a.js":leaf,"/big.js":big,"/tiny.js":small})
        self.assertCountEqual(requests,[ENTRY,"/dist/a.js","/big.js","/tiny.js"])
        self.assertEqual(frame["scriptErrors"],0)
        self.assertEqual(frame["title"],"Loaded")

    def test_diamond_dependency_is_downloaded_and_evaluated_once(self):
        root=(b'import { a } from "./a.js"; import { b } from "./b.js"; '
              b'document.title=a+b+globalThis.sharedRuns;')
        a=b'import { shared } from "./shared.js"; export const a=shared+"A";'
        b=b'import { shared } from "./shared.js"; export const b=shared+"B";'
        shared=b'globalThis.sharedRuns=(globalThis.sharedRuns||0)+1; export const shared="S";'
        frame,requests=self.open(module(root,ENTRY),{
            ENTRY:root,"/dist/a.js":a,"/dist/b.js":b,"/dist/shared.js":shared})
        self.assertEqual(requests,sorted([ENTRY,"/dist/a.js","/dist/b.js","/dist/shared.js"]))
        self.assertEqual(frame["scriptErrors"],0)
        self.assertEqual(frame["title"],"SASB1")

    def test_static_cycle_is_fetched_and_evaluated_once(self):
        root=(b'import "./a.js"; globalThis.rootRuns=(globalThis.rootRuns||0)+1; '
              b'document.title=rootRuns+"/"+aRuns;')
        dependency=b'import "./main.js"; globalThis.aRuns=(globalThis.aRuns||0)+1;'
        frame,requests=self.open(module(root,ENTRY),{ENTRY:root,"/dist/a.js":dependency})
        self.assertEqual(requests,sorted([ENTRY,"/dist/a.js"]))
        self.assertEqual(frame["scriptErrors"],0)
        self.assertEqual(frame["title"],"1/1")

    def test_missing_dependency_is_attempted_but_unrelated_entries_do_not_supply_it(self):
        cases = [("",{},[ENTRY,PATH]),
                 (module(HELPER+b"!",PATH),{PATH:HELPER},[ENTRY,PATH]),
                 (module(HELPER,"/shared/label.js?v=4"),{"/shared/label.js?v=4":HELPER},
                  [ENTRY,PATH,"/shared/label.js?v=4"]),
                 (module(HELPER,"https://other.test/x.js"),{},[ENTRY,PATH])]
        for extra,files,expected in cases:
            frame,requests=self.open(module(APP,ENTRY)+extra,{ENTRY:APP,**files})
            self.assertEqual(requests,sorted(expected))
            self.assertEqual(frame["scriptErrors"],1)
            self.assertFalse(any(row["href"] for row in frame["runs"]))

    def test_classic_and_redirected_resources_do_not_become_dependencies(self):
        for extra,files in [(tag(sri(b"void 0"),PATH),{PATH:b"void 0"}),
                            (module(HELPER,PATH),{PATH:("/other.js",),"/other.js":HELPER})]:
            frame,requests=self.open(module(APP,ENTRY)+extra,{ENTRY:APP,**files})
            self.assertEqual(requests,sorted([ENTRY,*files]))
            self.assertEqual(frame["scriptErrors"],1)
            self.assertFalse(any(r["href"] for r in frame["runs"]))

    def test_discovered_dependency_never_follows_a_redirect(self):
        frame,requests=self.open(module(APP,ENTRY),{ENTRY:APP,PATH:("/other.js",),"/other.js":HELPER})
        self.assertEqual(requests,sorted([ENTRY,PATH]))
        self.assertEqual(frame["scriptErrors"],1)

    def test_import_maps_do_not_silently_change_the_requested_target(self):
        mapping='<script type="importmap">{"imports":{"/shared/label.js?v=3":"/elsewhere.js"}}</script>'
        page,requests=self.open(mapping+module(APP,ENTRY)+module(HELPER,PATH),{ENTRY:APP,PATH:HELPER})
        self.assertEqual(requests,sorted([ENTRY,PATH]))
        self.assertFalse(any(r["href"] for r in page["runs"]))

    def test_import_map_disables_unlisted_closure(self):
        mapping='<script type="importmap">{"imports":{}}</script>'
        page,requests=self.open(mapping+module(APP,ENTRY),{ENTRY:APP,PATH:HELPER})
        self.assertEqual(requests,[ENTRY])
        self.assertEqual(page["scriptErrors"],1)

    def test_nonce_must_admit_both_entries(self):
        policy="script-src 'nonce-Y29kZQ=='"
        def src(path,nonce):
            return f'<script type="module" src="{path}" nonce="{nonce}"></script>'
        for token,linked in [("Y29kZQ==",True),("c3RvcA==",False)]:
            page,requests=self.open(src(ENTRY,"Y29kZQ==")+src(PATH,token),{ENTRY:APP,PATH:HELPER},policy)
            self.assertEqual(requests,sorted([ENTRY,PATH]) if linked else [ENTRY])
            self.assertEqual(page["scriptErrors"],int(not linked))
            self.assertEqual(any(r["href"] for r in page["runs"]),linked)

    def test_nonce_only_root_does_not_grant_an_unlisted_dependency(self):
        policy="script-src 'nonce-Y29kZQ=='"
        root=f'<script type="module" src="{ENTRY}" nonce="Y29kZQ=="></script>'
        page,requests=self.open(root,{ENTRY:APP,PATH:HELPER},policy)
        self.assertEqual(requests,[ENTRY])
        self.assertEqual(page["scriptErrors"],1)

    def test_path_scoped_policy_does_not_expand_to_a_dependency(self):
        policy="script-src https://library.test/dist/"
        page,requests=self.open(module(APP,ENTRY),{ENTRY:APP,PATH:HELPER},policy)
        self.assertEqual(requests,[ENTRY])
        self.assertEqual(page["scriptErrors"],1)
        self.assertFalse(any(row["href"] for row in page["runs"]))

    def test_bad_root_integrity_is_rejected_before_dependency_scan(self):
        page,requests=self.open(module(APP,ENTRY),{ENTRY:APP+b"!",PATH:HELPER})
        self.assertEqual(requests,[ENTRY])
        self.assertFalse(any(r["href"] for r in page["runs"]))

    def test_explicit_self_module_without_integrity_can_supply_dependency(self):
        plain='<script type="module" src="'+PATH+'"></script>'
        page,requests=self.open(module(APP,ENTRY)+plain,{ENTRY:APP,PATH:HELPER})
        self.assertEqual(requests,sorted([ENTRY,PATH]))
        self.assertEqual(page["scriptErrors"],0)
        self.assertEqual([(r["data"],r["href"]) for r in page["runs"] if r["href"]],
                         [("Library 1",SITE+"library")])

    def test_dependency_url_admission_is_strict_and_canonical(self):
        from script import _module_dependency
        invalid=("package","/absolute.js","//other.test/x.js","https://other.test/x.js",
                 "..//@user@other.test/x.js","./a%2ejs","./a\\b.js","./a.js#x",
                 "../../escape.js","./a.js?","./a/../x.js","./a/./x.js",".//x.js",
                 "./ok.js\n","./ok.js\r","./ok.js\t")
        parent=SITE+"dist/main.js"
        self.assertTrue(all(_module_dependency(parent,value,SITE) is None for value in invalid))
        self.assertEqual(_module_dependency(parent,"./a.js",SITE),
                         (SITE+"dist/a.js","/dist/a.js"))
        self.assertEqual(_module_dependency(parent,"../shared/a.js?v=3",SITE),
                         (SITE+"shared/a.js?v=3","/shared/a.js?v=3"))

    def test_session_engine_selects_scanner_over_environment(self):
        from pathlib import Path
        from script import _scanner_path
        with patch.dict("os.environ",{"HIVE_ENGINE":"/tmp/untrusted/hive-page"}):
            self.assertEqual(_scanner_path("/opt/QueensHive/hive-page"),
                             Path("/opt/QueensHive/crownboard-js"))

    def test_invalid_scanner_unicode_fails_closed(self):
        from subprocess import CompletedProcess
        from time import monotonic
        from script import _scan_imports
        stale=CompletedProcess([],0,b'["\\ud800"]\n',b"")
        with patch("script.subprocess.run",return_value=stale):
            self.assertIsNone(_scan_imports('import "./a.js"',monotonic()+1,"/engine"))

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

    def test_late_module_alias_does_not_invalidate_an_admitted_import(self):
        from script import scripts
        from document import Document
        other=b'export const title="Different"'
        tree=Document(SITE)
        tree.feed(module(APP,ENTRY)+module(HELPER,PATH)+'<script>'+('x'*100)+'</script>'+
                  module(other,"https://library.test:443"+PATH)+'<script>ok</script>')
        tree.close()
        def serve(key,pool,target,method,*args):
            if target==ENTRY:
                return stream(APP,known=True)
            return stream(other if key[3]==443 else HELPER,known=True)
        with patch("assets.context",return_value=object()),patch("transport._exchange",side_effect=serve), \
                patch("script.MAX_SCRIPT_BYTES",len(APP)+len(HELPER)+len(other)+2):
            sources,_=scripts(tree,SITE,"compatible",None)
        # The immediate classic now has its own phase budget, while crossing
        # the former combined boundary still freezes the admitted module path
        # against a later conflicting alias.
        self.assertEqual(sources.module_paths,{3:ENTRY,4:PATH})
        self.assertEqual(sources[:2],[("s","x"*100),("s","ok")])
        self.assertEqual(len(sources),4)

    def test_command_limit_dropped_defer_does_not_spend_module_registry_budget(self):
        root=b'import { title } from "./dep.js"; document.title=title;'
        dependency=b'export const title="Loaded";'
        dropped=b'void 0;'.ljust(20,b" ")
        immediate=b'void 0;'
        markup=(module(root,ENTRY)+tag(sri(dropped),"/dropped.js",'defer')+
                tag(sri(immediate),"/immediate.js"))
        with patch("script.MAX_SCRIPT_COMMANDS",2), \
                patch("script.MAX_SCRIPT_BYTES",len(root)+len(dependency)):
            frame,requests=self.open(markup,{ENTRY:root,"/dist/dep.js":dependency,
                                             "/dropped.js":dropped,"/immediate.js":immediate})
        self.assertCountEqual(requests,[ENTRY,"/dist/dep.js","/dropped.js","/immediate.js"])
        self.assertEqual(frame["scriptErrors"],0)
        self.assertEqual(frame["title"],"Loaded")
