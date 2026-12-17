"""Admission at the host boundary and through the packaged script process."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from csp import NoncePolicy, allows_embedding, split_policies
from document import Document
from script import scripts
from transport import Reply, origin

ENGINE=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
SITE="https://library.test/"
POLICY="script-src-elem 'strict-dynamic' 'nonce-Y29kZQ=='; connect-src 'self'; img-src 'self'; style-src 'self' 'unsafe-inline'; default-src 'self'"
TOKEN="Y29kZQ=="


def reply(html,*policies):
    return Reply(html,SITE,"text/html","","","",True,policies or (POLICY,))


class Nonces(unittest.TestCase):
    def test_frame_source_fallback_and_response_embedding_rules(self):
        tree=Document(SITE)
        def permits(policy,target=SITE+"frame"):
            parsed=NoncePolicy.from_headers([policy+"; style-src 'unsafe-inline'"],tree)
            return parsed is not None and parsed.permits_url("frame-src",SITE,target)
        self.assertTrue(permits("frame-src 'self'"))
        self.assertTrue(permits("child-src 'self'"))
        self.assertTrue(permits("default-src 'self'"))
        self.assertFalse(permits("frame-src 'none'; child-src 'self'"))
        self.assertFalse(permits("child-src 'none'; default-src 'self'"))
        self.assertFalse(permits("default-src 'none'"))
        self.assertFalse(permits("frame-src https://frames.test/",SITE+"frame"))
        self.assertTrue(permits("frame-src https://frames.test/","https://frames.test/page"))

        self.assertTrue(allows_embedding((),SITE+"frame",SITE))
        self.assertTrue(allows_embedding(("frame-ancestors 'self'",),SITE+"frame",SITE,
                                         ("SAMEORIGIN",)))
        self.assertFalse(allows_embedding(("frame-ancestors 'none'",),SITE+"frame",SITE))
        self.assertFalse(allows_embedding(("frame-ancestors https://other.test",),SITE+"frame",SITE))
        self.assertFalse(allows_embedding((),SITE+"frame",SITE,("DENY",)))
        self.assertFalse(allows_embedding((),"https://frames.test/page",SITE,("SAMEORIGIN",)))
        self.assertFalse(allows_embedding((),SITE+"frame",SITE,("ALLOW-FROM https://library.test",)))

    def test_upgrade_image_before_source_check_and_reuse_https_copy(self):
        logo=SITE+"assets/logo.svg?q=blue"
        html="""<img alt="first" src="http://library.test:80/assets/logo.svg?q=blue">
                <img alt="second" src="https://library.test/assets/logo.svg?q=blue">"""
        page=reply(html,"upgrade-insecure-requests; block-all-mixed-content",
                   "img-src https://library.test/assets/")
        svg=b'<svg viewBox="0 0 42 21"><path d="M1 2L2 2Z"/></svg>'
        with patch("browser.fetch",return_value=page), \
                patch("assets.fetch",return_value=Reply(svg,logo,"image/svg+xml","","","")) as send:
            session=Session(SITE,"strict",ENGINE)
            self.addCleanup(session.close)
            for _ in range(2):
                result=session.render()
                self.assertEqual(list(result["images"]),[logo])
                self.assertEqual([r["image"] for r in result["runs"] if r["kind"]=="image"],[logo,logo])
            send.assert_called_once()
            self.assertEqual(send.call_args.args[:2],(logo,"strict"))
            self.assertEqual(send.call_args.kwargs["within"],("library.test",443))
            policy=send.call_args.kwargs["url_policy"]
            self.assertTrue(policy(logo))
            self.assertFalse(policy(SITE+"other/logo.svg"))
            self.assertFalse(policy("http://library.test/assets/logo.svg"))

    def test_image_upgrade_never_relaxes_other_policies(self):
        directive="upgrade-insecure-requests"
        for src,policies in (
                ("http://library.test/a",("img-src 'self'",)),
                ("http://library.test/a",(directive,"img-src 'none'")),
                ("http://library.test/a",(directive+" bad-value",)),
                ("http://library.test/a",(directive,"img-src library.test/assets/")),
                ("http://user@library.test/a",(directive,)),
                ("https://library.test/a",("unknown-directive x; img-src 'none'",))):
            with self.subTest(src=src,policies=policies), \
                    patch("browser.fetch",return_value=reply(f'<img src="{src}" alt="logo">',*policies)), \
                    patch("assets.fetch",side_effect=AssertionError("unexpected image request")) as send:
                session=Session(SITE,"strict",ENGINE)
                self.addCleanup(session.close)
                self.assertEqual(session.render()["images"],{})
                send.assert_not_called()

    def test_upgraded_cross_origin_images_are_anonymous_and_origin_bound(self):
        directive="upgrade-insecure-requests"
        for src,target,policies in (
                ("http://other.test/a","https://other.test/a",(directive+"; img-src *",)),
                ("http://library.test:8080/a","https://library.test:8080/a",(directive,))):
            def image(address,*args,**kwargs):
                return Reply(b"image",address,"image/png","","","")
            with self.subTest(src=src), \
                    patch("browser.fetch",return_value=reply(f'<img src="{src}" alt="logo">',*policies)), \
                    patch("assets.fetch",side_effect=image) as send:
                session=Session(SITE,"strict",ENGINE)
                self.addCleanup(session.close)
                self.assertEqual(len(session.render()["images"]),1)
                send.assert_called_once()
                self.assertEqual(send.call_args.args[0],target)
                self.assertNotIn("jar",send.call_args.kwargs)
                self.assertEqual(send.call_args.kwargs["within"],origin(target))
                self.assertEqual(send.call_args.kwargs["resource_origin"],origin(SITE))

    def test_failed_upgrade_has_no_http_retry(self):
        page=reply('<img alt="logo" src="http://library.test/logo.png">',"upgrade-insecure-requests")
        with patch("browser.fetch",return_value=page), patch("assets.fetch",side_effect=OSError) as send:
            session=Session(SITE,"hybrid",ENGINE)
            self.addCleanup(session.close)
            self.assertEqual(session.render()["images"],{})
            send.assert_called_once()
            self.assertEqual(send.call_args.args[:2],(SITE+"logo.png","hybrid"))

    def test_select_before_fetch(self):
        tree=Document(SITE)
        tree.feed("""<script src="/other.js"></script>
            <script nonce="Y29kZQ==" src="/allowed.js"></script>
            <script nonce="Y29kZQ==" src="/duplicate.js" nonce="wrong"></script>
            <script nonce="Y29kZQ==" data-label="&lt;Script" src="/dangling.js"></script>
            <template><script nonce="Y29kZQ==" src="/inert.js"></script></template>
            <script nonce="Y29kZQ==" type="module">allowed()</script>""")
        tree.close()
        policy=NoncePolicy.from_headers([POLICY],tree)
        with patch("script.assets",return_value={}) as get:
            plan,handlers=scripts(tree,SITE,"strict",None,policy=policy)
            self.assertEqual([url for _,url in get.call_args.args[0]],["/allowed.js"])
            self.assertEqual(plan,[("m","allowed()")])
            self.assertFalse(handlers)

    def test_policy_intersection_and_precedence(self):
        def permits(*headers):
            policy=NoncePolicy.from_headers(split_policies(headers),Document(SITE))
            return policy is not None and policy.grants(TOKEN)
        self.assertTrue(permits(POLICY,"script-src 'nonce-Y29kZQ=='"))
        for denied in ("script-src 'nonce-y29kZQ=='","script-src 'self'","sandbox allow-scripts",
                       "require-trusted-types-for 'script'", "script-src-elem 'none'; script-src 'nonce-Y29kZQ=='",
                       "script-src 'nonce-Y29kZQ=='; script-src 'none'", "script-src 'nonce-Y29kZQ=='\nfoo"):
            with self.subTest(denied=denied):
                self.assertFalse(permits(POLICY,denied))
                self.assertFalse(permits(POLICY+", "+denied))
        self.assertFalse(permits(POLICY+"; style-src-attr 'none'"))

    def test_empty_script_directive_is_not_an_absent_directive(self):
        policy=NoncePolicy.from_headers(["img-src 'self'","script-src-elem; script-src 'self'"],Document(SITE))
        self.assertFalse(policy.grants(TOKEN))
        self.assertFalse(policy.permits_inline_data())
        self.assertFalse(policy.permits_script_url(SITE,SITE+"app.js"))

    def test_origin_and_nonce_are_independent_policy_alternatives(self):
        mixed="script-src 'nonce-Y29kZQ==' 'self'"
        policy=NoncePolicy.from_headers([mixed],Document(SITE))
        self.assertTrue(policy.grants(TOKEN))
        self.assertTrue(policy.permits_script_url(SITE,SITE+"app.js"))
        nonce_only=NoncePolicy.from_headers([mixed,"script-src 'nonce-Y29kZQ=='"],Document(SITE))
        self.assertTrue(nonce_only.grants(TOKEN))
        self.assertFalse(nonce_only.permits_script_url(SITE,SITE+"app.js"))
        strict=NoncePolicy.from_headers([mixed+" 'strict-dynamic'"],Document(SITE))
        self.assertTrue(strict.grants(TOKEN))
        self.assertFalse(strict.permits_script_url(SITE,SITE+"app.js"))

    def test_supported_meta_policy_intersects_without_blocking_header_source(self):
        tree=Document(SITE)
        tree.feed('<meta http-equiv="Content-Security-Policy" content="upgrade-insecure-requests">')
        tree.close()
        policy=NoncePolicy.from_headers([
            "script-src library.test 'nonce-Y29kZQ=='",
            "upgrade-insecure-requests"],tree)
        self.assertIsNotNone(policy)
        self.assertTrue(policy.permits_script_url(SITE,SITE+"app.js"))
        self.assertTrue(policy.grants(TOKEN))

        neutral=NoncePolicy.from_headers([
            "upgrade-insecure-requests; img-src 'self'; connect-src 'self'"],tree)
        self.assertIsNotNone(neutral)
        self.assertTrue(neutral.permits_script_url(SITE,SITE+"app.js"))
        self.assertFalse(neutral.permits_script_url(SITE,"https://cdn.test/app.js"))
        self.assertTrue(neutral.grants(None))

        inert=Document(SITE)
        inert.feed('<template><meta http-equiv="Content-Security-Policy" content="script-src none"></template>')
        inert.close()
        self.assertFalse(inert.csp)

        for invalid in ("upgrade-insecure-requests; unknown-directive x",
                        "upgrade-insecure-requests; upgrade-insecure-requests",
                        "upgrade-insecure-requests\u00a0"):
            with self.subTest(invalid=invalid):
                self.assertIsNone(NoncePolicy.from_headers([invalid],tree))

    def test_exact_https_host_port_and_path_sources(self):
        def permits(source,target,second=None):
            headers=["script-src "+source]
            if second is not None:
                headers.append("script-src "+second)
            policy=NoncePolicy.from_headers(headers,Document(SITE))
            return policy is not None and policy.permits_script_url(SITE,target)

        for source,target in (
                ("https://CDN.test/scripts/","https://cdn.test/scripts/app.js"),
                ("cdn.test/scripts/","https://cdn.test/scripts/nested/app.js?version=1#part"),
                ("https://cdn.test:8443/app.js","https://cdn.test:8443/app.js?q=1"),
                ("https://cdn.test/a%2Fb/","https://cdn.test/a%2fb/app.js"),
                ("'self'",SITE+"app.js"),
                ("https://cdn.test/app.js","https://cdn.test/app.js")):
            with self.subTest(source=source,target=target):
                self.assertTrue(permits(source,target))

        for source,target in (
                ("https://cdn.test/scripts/","https://cdn.test/scripts-evil/app.js"),
                ("https://cdn.test/app.js","https://cdn.test/app.js/child"),
                ("https://cdn.test/App.js","https://cdn.test/app.js"),
                ("https://cdn.test/a%2Fb/","https://cdn.test/a/b/app.js"),
                ("https://cdn.test:8443/app.js","https://cdn.test/app.js"),
                ("https://cdn.test:0/app.js","https://cdn.test/app.js"),
                ("https://cdn.test:/app.js","https://cdn.test/app.js"),
                ("https:/cdn.test/app.js","https://cdn.test/app.js"),
                ("https://*.test/scripts/","https://cdn.test/scripts/app.js"),
                ("https:","https://cdn.test/scripts/app.js"),
                ("https://127.0.0.1/app.js","https://127.0.0.1/app.js"),
                ("http://cdn.test/app.js","https://cdn.test/app.js")):
            with self.subTest(source=source,target=target):
                self.assertFalse(permits(source,target))
        for escaped in ("..",".","%2e%2e","%2E.",".%2e","%2e"):
            self.assertFalse(permits("https://cdn.test/scripts/",
                                     f"https://cdn.test/scripts/{escaped}/private.js"))
        self.assertFalse(permits("https://cdn.test/scripts/","https://cdn.test/scripts/app.js",
                                 "https://cdn.test/other/"))

    def test_script_source_precedence_and_default_fallback_keep_path_case(self):
        target="https://cdn.test/Exact/app.js"
        allowed=("default-src https://cdn.test/Exact/; style-src 'unsafe-inline'",
                 "script-src https://blocked.test; script-src-elem https://cdn.test/Exact/")
        for header in allowed:
            policy=NoncePolicy.from_headers([header],Document(SITE))
            self.assertTrue(policy.permits_script_url(SITE,target))
        policy=NoncePolicy.from_headers([
            "script-src https://cdn.test/Exact/",
            "default-src https://cdn.test/exact/; style-src 'unsafe-inline'"],Document(SITE))
        self.assertFalse(policy.permits_script_url(SITE,target))

    def test_connect_source_matches_each_exact_target_and_policy(self):
        def permits(first,target,second=None):
            headers=["script-src 'nonce-Y29kZQ=='; style-src 'unsafe-inline'; "+first]
            if second:
                headers.append("script-src 'nonce-Y29kZQ=='; style-src 'unsafe-inline'; "+second)
            policy=NoncePolicy.from_headers(headers,Document(SITE))
            return policy is not None and policy.permits_url("connect-src",SITE,target)

        api="https://api.catalog.test:8443/v3/search"
        self.assertTrue(permits("connect-src https://api.catalog.test:8443/v3/",api))
        self.assertTrue(permits("default-src https://api.catalog.test:8443/v3/",api))
        self.assertTrue(permits("connect-src https:",api))
        self.assertTrue(permits("connect-src *",api))
        self.assertTrue(permits("connect-src 'self'",SITE+"data"))
        for directive,target in (
                ("connect-src 'self'",api),
                ("connect-src https://api.catalog.test:8443/v3/","https://api.catalog.test:8443/v30/search"),
                ("connect-src https://api.catalog.test:8443/v3/","https://api.catalog.test/v3/search"),
                ("connect-src https://api.catalog.test:8443/v3/","https://api.catalog.test:8443/v3/%2e%2e/private"),
                ("connect-src 'none'",SITE+"data")):
            with self.subTest(directive=directive,target=target):
                self.assertFalse(permits(directive,target))
        self.assertFalse(permits("connect-src https://api.catalog.test:8443/v3/",api,
                                 "connect-src https://other.test/"))
        # An explicit connect-src overrides a permissive default-src.
        self.assertFalse(permits("default-src *; connect-src 'self'",api))

    def test_exact_host_sources_admit_only_matching_styles_and_images(self):
        policy=NoncePolicy.from_headers([
            "script-src 'nonce-Y29kZQ=='; style-src library.test 'unsafe-inline'; img-src images.test/assets/"
        ],Document(SITE))
        self.assertTrue(policy.permits_url("style-src-elem",SITE,SITE+"layout.css"))
        self.assertTrue(policy.permits_url("img-src",SITE,"https://images.test/assets/hero.png"))
        self.assertFalse(policy.permits_url("style-src-elem",SITE,"https://other.test/layout.css"))
        self.assertFalse(policy.permits_url("img-src",SITE,"https://images.test/private/hero.png"))

    def test_no_matching_script_or_disabled_profile(self):
        markup='<script nonce="Y29kZQ==" src="/bundle.js"></script>'
        for doc,disabled in ((reply(markup),True),
                (reply(markup,"script-src 'none'"),False),
                (reply('<meta http-equiv="Content-Security-Policy" content="script-src *">'+markup),False),
                (reply(markup,POLICY+"; sandbox allow-scripts"),False)):
            with patch("browser.fetch",return_value=doc), patch("script.assets") as load:
                session=Session(SITE,"strict",ENGINE,block_js=disabled)
                self.addCleanup(session.close)
                load.assert_not_called()
                self.assertIsNone(session.realm)
                with self.assertRaises(ValueError):
                    session.evaluate("1")

    def test_inline_module_handlers_and_user_script(self):
        html="""<p id="output" onclick="this.textContent='wrong'">ready</p>
            <script>document.getElementById("output").textContent="bad"</script>
            <script nonce="Y29kZQ==">
              const out=document.getElementById("output");
              out.click();
              out.setAttribute("onclick","this.textContent='wrong'");
              out.click();
              out.addEventListener("click",()=>out.textContent+="!");
              out.click();
            </script>
            <script type="module" nonce="Y29kZQ==">
              const p=document.getElementById("output");
              if(!document.querySelector("script[nonce]")) p.textContent+="ok";
            </script>"""
        with patch("browser.fetch",return_value=reply(html)):
            session=Session(SITE,"strict",ENGINE,custom={"site":SITE[:-1],"js":"throw Error()"})
        self.addCleanup(session.close)
        self.assertEqual(session.status,"active")
        with self.assertRaises(ValueError):
            session.evaluate("1")
        self.assertEqual(session.realm.errors,0)
        self.assertIn("ready!ok",[r["data"] for r in session.render()["runs"]])

    def test_connect_and_image_limits(self):
        html="""<p></p><script nonce="Y29kZQ==">
            Promise.all(["/data","https://other.invalid/private"].map(url=>fetch(url,
                {method:"POST",body:new URLSearchParams("q=one")}).then(()=>false,()=>true)))
                .then(r=>document.querySelector("p").textContent=r.join("/"));
            </script><img src="https://www.library.test/image.png">"""
        with patch("browser.fetch",return_value=reply(html,POLICY.replace("connect-src 'self'","connect-src 'none'"))) as network, \
                patch("browser.assets",return_value={}) as assets:
            s=Session(SITE,"strict",ENGINE)
            self.addCleanup(s.close)
            self.assertIn("true/true",[r["data"] for r in s.render()["runs"]])
            self.assertEqual(network.call_count,1)
            assets.assert_not_called()

    def test_fragment_rows_keep_the_existing_result_link_under_csp(self):
        html="""<a id="hit" href="/library"></a><a id="direct" href="/news"></a><section id="more"></section>
            <script nonce="Y29kZQ==">
                const hit=document.getElementById("hit");
                hit.addEventListener("click",()=>document.title="Vald");
                hit.innerHTML='<span class="hit"><mark>Bibliotek</mark></span>';
                document.getElementById("direct").innerHTML='<span>Nyheter</span>';
                document.getElementById("more").innerHTML=
                    '<div id="https://outside.test/" class="https://outside.test/card.css">Mer</div>';
            </script>"""
        with patch("browser.fetch",return_value=reply(html)) as network, patch("browser.assets") as assets:
            s=Session(SITE,"strict",ENGINE)
            self.addCleanup(s.close)
            page=s.render()
            self.assertEqual(page["scriptErrors"],0)
            hit=next(r for r in page["runs"] if r["data"]=="Bibliotek")
            direct=next(r for r in page["runs"] if r["data"]=="Nyheter")
            other=next(r for r in page["runs"] if r["data"]=="Mer")
            self.assertEqual(hit["href"],SITE+"library")
            # Use the same target as Canvas. Ordinary links navigate directly.
            self.assertEqual((direct["target"],direct["href"]),(-1,SITE+"news"))
            self.assertEqual((other["target"],other["href"]),(-1,""))
            self.assertGreaterEqual(hit["target"],0)
            selected=s.click(hit["target"])
            self.assertEqual((selected["title"],selected["follow"]),("Vald",SITE+"library"))
            self.assertEqual(network.call_count,1)
            assets.assert_not_called()

    def test_component_to_result_with_policy(self):
        html="""<header>Catalogue</header><catalog-search class="group" data-url="/find">
           <form><input type="search" name="s" value="bibliotek"></form>
           <section class="hidden group-[:state(loaded)]:block"><template><a><span></span></a></template></section>
           </catalog-search><script nonce="Y29kZQ==" src="/widget.js"></script>"""
        code="""customElements.define("catalog-search",class extends HTMLElement {
            constructor(){ super(); this.ui=this.attachInternals(); }
            async connectedCallback(){
                const query=new FormData(this.querySelector("form")).get("s");
                history.replaceState({},"","?"+new URLSearchParams({s:query}));
                const results=this.querySelector("section");
                results.scrollIntoView();
                const data=await fetch(this.dataset.url,{method:"POST",
                    body:new URLSearchParams({data:JSON.stringify({s:query})})});
                const item=await data.json();
                const f=this.querySelector("template").content.cloneNode(true);
                f.querySelector("a").href=item.href;
                f.querySelector("span").innerHTML=item.title;
                results.append(f);
                this.ui.states.add("loaded");
            }
        })"""
        def external(refs,*args,**kwargs):
            return {k:code for k,url in refs if url=="/widget.js"}
        hit=Reply('{"href":"/library","title":"<mark>Bibliotek</mark>"}',SITE+"find","application/json","","","")
        with patch("browser.fetch",side_effect=[reply(html),hit]) as network, patch("script.assets",side_effect=external):
            s=Session(SITE,"strict",ENGINE)
            self.addCleanup(s.close)
            page=s.render()
            self.assertEqual(page["javascript"],"active")
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual(network.call_args.kwargs["body"],b"data=%7B%22s%22%3A%22bibliotek%22%7D")
            self.assertIn(("Bibliotek",SITE+"library"),[(r["data"],r["href"]) for r in page["runs"]])
            self.assertIsInstance(page["scrollIndex"],int)
            section=next(i for i,(_,tag,_,_) in enumerate(s.tree.dom) if tag=="section")
            self.assertIn(section,s.tree.nodes[page["runs"][page["scrollIndex"]]["node"]]["path"])
            self.assertIsNone(s.render()["scrollIndex"])
