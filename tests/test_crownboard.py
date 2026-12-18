import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from browser import Session, _response_content_type
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))


def run_with(page, text):
    return next(r for r in page["runs"] if r["kind"] == "text" and r["data"].strip() == text)


class Crownboard(unittest.TestCase):
    def open(self, html, csp=False):
        reply = Reply(html, "https://example.test/", "text/html", "TLS", "group", "cipher", csp)
        with patch("browser.fetch", return_value=reply):
            session = Session(reply.address, "strict", ENGINE)
        self.addCleanup(session.close)
        return session

    def test_responsive_window(self):
        s=self.open("""<p>ready</p><script>
            const q=matchMedia('screen and (min-width: 48rem)');
            q.addEventListener('change',e=>document.querySelector('p').textContent=String(e.matches));
            window.addEventListener('resize',()=>document.querySelector('p').textContent+=' '+innerWidth+' '+document.documentElement.clientWidth);
        </script>""")
        run_with(s.resize(390),"false 390 390")
        run_with(s.resize(1080),"true 1080 1080")

    def test_responsive_escaped_class_agrees_with_script_and_paint(self):
        s=self.open(r"""<style>
            .off{display:none}
            @media screen and (min-width:78em)and (max-width:99.9375em) {
                .action\@wide{display:flex}
            }
        </style><div class="off action@wide">Search</div><p></p><script>
            const item=document.querySelector(".action\\@wide");
            const q=matchMedia("screen and (min-width:78em)and (max-width:99.9375em)");
            const invalid=matchMedia("(min-width:1px)and(max-width:9999px)");
            const show=()=>document.querySelector("p").textContent=
                [q.matches,invalid.matches,getComputedStyle(item).display].join("/");
            show(); window.addEventListener("resize",show);
        </script>""")
        for width,visible in ((1280,True),(1247,False),(1248,True),(1599,True),(1600,False)):
            with self.subTest(width=width):
                page=s.render() if width==1280 else s.resize(width)
                self.assertEqual(page["scriptErrors"],0)
                run_with(page,"true/false/flex" if visible else "false/false/none")
                self.assertEqual(any(r["data"]=="Search" for r in page["runs"]),visible)

    def test_connected_id_index_and_fragment(self):
        s = self.open("""<main><i id=x>A</i><i id=x>B</i></main><p></p><script>
            const main=document.querySelector('main'), [a,b]=main.children;
            const checks=[document.getElementById('x')===a, document.getElementById('')===null];
            main.insertBefore(b,a); checks.push(document.getElementById('x')===b);
            b.id='away'; checks.push(document.getElementById('x')===a);
            const f=document.createDocumentFragment(); f.append(a,b);
            checks.push(document.getElementById('x')===null, f.getElementById('x')===a, !a.isConnected);
            main.appendChild(f); checks.push(!f.firstChild, document.getElementById('away')===b);
            const c=document.createElement('span'); c.id='x'; main.replaceChild(c,a);
            checks.push(document.getElementById('x')===c, !a.isConnected, b.isConnected);
            c.removeAttribute('id'); checks.push(document.getElementById('x')===null);
            const other=new Document(), copy=other.createElement('i'); copy.id='away'; other.appendChild(copy);
            checks.push(other.getElementById('away')===copy, document.getElementById('away')===b, copy.ownerDocument===other);
            const foreign=other.createDocumentFragment(); foreign.append(b); other.append(foreign);
            checks.push(document.getElementById('away')===null, b.ownerDocument===other);
            main.append(copy); checks.push(copy.ownerDocument===document, document.getElementById('away')===copy, other.querySelector('#away')===b);
            document.querySelector('p').textContent=String(checks.every(Boolean));</script>""")
        run_with(s.render(),"true")

    def test_response_reader_lock_release_and_clone(self):
        page=self.open("""<p></p><script>(async()=>{
            const r=new Response("Å🐝"), original=r.body, clone=r.clone();
            const body=r.body, reader=body.getReader(), checks=[
                original.locked, body===r.body, body.locked, !r.bodyUsed, !clone.body.locked
            ];
            for(const test of [()=>body.getReader(),()=>r.clone(),()=>r.text(),()=>body.cancel()]){
                try { await test(); checks.push(false) } catch(e) { checks.push(e instanceof TypeError) }
            }
            reader.releaseLock();
            checks.push(!body.locked,!r.bodyUsed,await reader.read().then(()=>false,e=>e instanceof TypeError));
            const other=body.getReader(), pending=other.read();
            checks.push(r.bodyUsed);
            const {done,value}=await pending;
            checks.push(!done,value instanceof Uint8Array,new TextDecoder().decode(value)==="Å🐝");
            value.fill(0);
            await other.closed;
            checks.push((await other.read()).done,await clone.text()==="Å🐝",clone.body.locked);
            other.releaseLock();
            checks.push((await body.getReader().read()).done);
            document.querySelector("p").textContent=checks.every(Boolean)?"passed":JSON.stringify(checks);
        })()</script>""").render()
        run_with(page,"passed")

    def test_response_reader_cancel_empty_and_null(self):
        page=self.open("""<p></p><script>(async()=>{
            const none=new Response(), empty=new Response(""), r=new Response("secret");
            const checks=[none.body===null,await none.text()==="", (await none.bytes()).length===0,!none.bodyUsed];
            const a=empty.body.getReader(), b=r.body.getReader();
            checks.push((await a.read()).done,empty.bodyUsed);
            await b.cancel();
            checks.push(r.bodyUsed,(await b.read()).done);
            b.releaseLock();
            checks.push(await r.arrayBuffer().then(()=>false,e=>e instanceof TypeError));
            const c=new Response("unused");
            await c.body.cancel();
            checks.push(c.bodyUsed,(await c.body.getReader().read()).done);
            document.querySelector("p").textContent=checks.every(Boolean)?"passed":JSON.stringify(checks);
        })()</script>""").render()
        run_with(page,"passed")

    def test_response_body_async_iterator(self):
        page=self.open("""<p></p><script>(async()=>{
            const r=new Response(Uint8Array.of(1,2,3)), body=r.body;
            const iterator=body[Symbol.asyncIterator](), checks=[
                iterator[Symbol.asyncIterator]()===iterator,body.locked,!r.bodyUsed
            ];
            const first=await iterator.next();
            checks.push(!first.done,first.value.toHex()==="010203",r.bodyUsed,body.locked);
            checks.push((await iterator.next()).done,!body.locked,(await iterator.next()).done);
            const early=new Response("secret"), earlyBody=early.body;
            for await (const chunk of earlyBody) {
                checks.push(new TextDecoder().decode(chunk)==="secret");
                break;
            }
            checks.push(early.bodyUsed,!earlyBody.locked);
            const kept=new Response("stay"), keepBody=kept.body;
            const keep=keepBody.values({preventCancel:true});
            checks.push((await keep.return("done")).value==="done",!kept.bodyUsed,!keepBody.locked,
                await kept.text()==="stay");
            document.querySelector("p").textContent=checks.every(Boolean)?"passed":JSON.stringify(checks);
        })()</script>""").render()
        run_with(page,"passed")

    def test_fetch_promise_status_and_origin(self):
        html = """<p>Loading</p><script>
          async function show() {
            const response=await fetch(new Request('./data',{credentials:'omit'}));
            const data=await response.json();
            let consumed=false; try { await response.text() } catch (_) { consumed=true }
            const error=await fetch('/missing');
            const blocked=await fetch('https://other.invalid/private',{mode:'same-origin'}).then(()=>false,()=>true);
            document.querySelector('p').textContent=[data.name,response.ok,response.bodyUsed,consumed,error.status,error.ok,blocked].join('/');
          } show()</script>"""
        origin = "https://example.test"
        seen = []
        def resource(url,mode,cafile=None,**options):
            if url == origin+"/":
                return Reply(html,url,"text/html","","","")
            self.assertEqual(options["within"],("example.test",443))
            self.assertEqual(mode,"strict")
            self.assertTrue(options["fetch_api"])
            self.assertIsNone(options["jar"])
            seen.append(url)
            if url == origin+"/data":
                return Reply('{"name":"Hive"}',url,"application/json","","","")
            return Reply("missing",url,"text/plain","","","",status=404)
        with patch("browser.fetch",side_effect=resource):
            s=Session(origin+"/","strict",ENGINE)
            self.addCleanup(s.close)
            run_with(s.render(),"Hive/true/true/true/404/false/true")
        self.assertEqual(seen,[origin+"/data",origin+"/missing"])

    def test_fetch_and_xhr_expose_only_canonical_content_type(self):
        html = r'''<p>Loading</p><script>
          (async()=>{
            const checks=[], response=await fetch('/data');
            checks.push(response.headers===response.headers,
              response.headers.get('CONTENT-Type')==='application/json',
              response.headers.has('content-type'),
              response.headers.get('set-cookie')===null,
              !response.headers.has('x-private'));
            const request=new XMLHttpRequest();
            checks.push(request.getResponseHeader('content-type')===null,
              request.getAllResponseHeaders()==='');
            request.onreadystatechange=()=>{
              if(request.readyState===2) checks.push(
                request.getResponseHeader('CONTENT-TYPE')==='application/json',
                request.getResponseHeader('set-cookie')===null,
                request.getAllResponseHeaders()==='content-type: application/json\r\n');
            };
            request.onload=()=>document.querySelector('p').textContent=String(checks.every(Boolean));
            request.open('GET','/xhr'); request.send();
          })()</script>'''
        origin="https://example.test"
        seen=[]
        def resource(url,mode,cafile=None,**options):
            if url==origin+"/":
                return Reply(html,url,"text/html","","","")
            seen.append(url)
            return Reply('{"ok":true}',url,"application/json","","","")
        with patch("browser.fetch",side_effect=resource):
            session=Session(origin+"/","strict",ENGINE)
            self.addCleanup(session.close)
            run_with(session.render(),"true")
        self.assertEqual(seen,[origin+"/data",origin+"/xhr"])

    def test_response_content_type_is_bounded_before_the_realm_wire(self):
        for value in (None, {}, "", "application/json; charset=utf-8", "text/\r\nprivate",
                      "text/å", "text/"+"x"*123):
            self.assertEqual(_response_content_type(value),"")
        self.assertEqual(_response_content_type("Application/Vnd.API+JSON"),
                         "application/vnd.api+json")

    def test_profile_disables_scripts_before_fetch(self):
        reply = Reply('<script src="/app.js"></script><p>A</p>', "https://example.test/",
                      "text/html", "TLS", "group", "cipher", False)
        with patch("browser.fetch", return_value=reply), patch("browser.scripts") as scripts:
            session = Session(reply.address, "strict", ENGINE, block_js=True,
                              custom={"site":"https://example.test", "js":"throw 1"})
            self.addCleanup(session.close)
            self.assertEqual(session.render()["javascript"], "blocked-profile")
            scripts.assert_not_called()
            self.assertIsNone(session.realm)
            with self.assertRaises(ValueError):
                session.evaluate("1")

    def test_percent_tracks(self):
        page = self.open('<main style="display:grid;grid-template-columns:repeat(2, 25% 1fr)">'
                         '<p>A</p><p>B</p><p>C</p><p>D</p></main>').render()
        tracks = [run_with(page, k)["tracks"][-1] for k in "ABCD"]
        self.assertEqual([(t["beforePercent"], t["percent"], t["totalPercent"]) for t in tracks],
                         [(0,25,50), (25,0,50), (25,25,50), (50,0,50)])

    def test_mixed_grid_track_offsets(self):
        s=self.open("""<style>main{display:grid;grid-template-columns:120px minmax(0, 2fr) 1fr;grid-gap:10px}</style>
            <main><p>A</p><p>B</p><p>C</p><p>D</p></main>""")
        page=s.render()
        a,b,c,d=[run_with(page,k)["tracks"][-1] for k in "ABCD"]
        self.assertEqual((a["pixels"],b["beforePixels"],c["beforePixels"],c["totalPixels"]),(120,120,120,120))
        self.assertEqual((b["offset"],b["weight"],c["offset"],c["units"],c["gap"],d["row"]),(0,2,2,3,"10px",1))

    def test_repeated_minmax_and_gap_alias_cascade(self):
        page=self.open("""<style>.wide { grid-gap:12px } main { gap:3px; display:grid;
            grid-template-columns:repeat(2, minmax(0, 1fr) 40px) }</style>
            <main class=wide><b>A</b><b>B</b><b>C</b><b>D</b></main>""").render()
        tracks=[run_with(page,x)["tracks"][-1] for x in "ABCD"]
        self.assertEqual([(t["weight"],t["pixels"]) for t in tracks],[(1,0),(0,40)]*2)
        self.assertEqual([t["gap"] for t in tracks],["12px"]*4)

    def test_unchanged_click_reuses_layout(self):
        import subprocess
        s = self.open("""<button id=b>Press</button><p>start</p><script>
            let clicks=0; document.getElementById('b').onclick=()=>{
              if (++clicks===2) document.querySelector('p').textContent='changed'
            }</script>""")
        with patch("browser.subprocess.run",wraps=subprocess.run) as engine:
            page=s.render()
            target=run_with(page,"Press")["target"]
            self.assertEqual(engine.call_count,1)
            run_with(s.click(target),"start")
            self.assertEqual(engine.call_count,1)
            run_with(s.click(target),"changed")
            self.assertEqual(engine.call_count,2)

    def test_chain_can_backtrack_over_a_closer_ancestor(self):
        page=self.open("""<style>main > .outer .leaf { color: red } main > .leaf { color: blue }</style>
            <main><div class=outer><section><div class=outer><b class=leaf>A</b></div></section></div></main>
            <aside><div class=outer><b class=leaf>B</b></div></aside>""").render()
        self.assertEqual(run_with(page,"A")["color"],"red")
        self.assertNotEqual(run_with(page,"B")["color"],"red")

    def test_dom_selectors_are_scoped_and_follow_mutation(self):
        p=self.open("""<main><section class=one><div><span class=one><b data-code="A B">hit</b></span></div></section></main>
            <p></p><script>const root=document.querySelector('main'), b=root.querySelector('b');
            const hits=root.querySelectorAll(':scope > section.one [data-code~="b" i], #missing');
            const checks=[hits.length===1 && hits[0]===b, b.matches('main > .one b:first-child'),
              b.closest('[data-code]')===b, root.querySelector('main > .one b')===b];
            b.removeAttribute('data-code'); checks.push(root.querySelector('[data-code]')===null);
            let invalid=false; try { document.createElement('i').querySelector('a >') } catch(e) { invalid=true }
            document.querySelector('p').textContent=String(checks.every(Boolean) && invalid);</script>""").render()
        run_with(p,"true")

    def test_dom_events_and_stable_nodes(self):
        session = self.open('''<main><a href="/elsewhere"><em>Change</em></a><p>waiting</p></main>
            <script>const main=document.querySelector("main"); let count=0;
            document.addEventListener("DOMContentLoaded",()=>{document.title="Ready"});
            main.addEventListener("click", e=>{
                e.preventDefault(); const p=document.querySelector("p"); p.textContent="Count "+(++count);
                p.style.color="red"; p.classList.add("seen");
            });</script><noscript>disabled</noscript>''')
        page = session.render()
        self.assertEqual((page["title"], page["javascript"],page["scriptErrors"]), ("Ready","active",0))
        self.assertNotIn("disabled", [r["data"] for r in page["runs"]])
        target = run_with(page, "Change")["target"]
        for n in (1, 2):
            page = session.click(target)
            self.assertNotIn("follow", page)
            self.assertEqual(run_with(page, f"Count {n}")["color"], "red")
            self.assertEqual(run_with(page, "Change")["target"], target)

    def test_link_default_and_detached_node(self):
        session = self.open('<a href="/next" onclick="this.className=\'read\'">Next</a>'
                            '<button onclick="this.remove()">Remove</button>')
        page = session.render()
        self.assertEqual(session.click(run_with(page, "Next")["target"])["follow"], "https://example.test/next")
        node = run_with(page, "Remove")["target"]
        after = session.click(node)
        self.assertNotIn("Remove", [r["data"] for r in after["runs"]])
        self.assertNotIn("follow",session.click(node))

    def test_body_load_and_link_retarget(self):
        session = self.open("""<body onload="document.title='Loaded'"><a href="/old"
            onclick="this.href='/current'"><em>Open</em></a></body>""")
        page = session.render()
        self.assertEqual(page["title"],"Loaded")
        self.assertEqual(session.click(run_with(page,"Open")["target"])["follow"],"https://example.test/current")

    def test_edit_create_and_remove(self):
        session = self.open('''<input value="seed"><button id="add">Add</button><ul></ul>
        <script>const field=document.querySelector("input");
        field.addEventListener("input",()=>document.title=field.value);
        document.getElementById("add").onclick=()=>{
            const li=document.createElement("li"); li.append(field.value);
            const btn=document.createElement("button"); btn.textContent="Delete"; li.appendChild(btn);
            btn.onclick=()=>li.remove(); document.querySelector("ul").append(li);
            field.value=""; field.focus();
        };</script>''')
        page = session.render()
        control = next(r for r in page["runs"] if r["kind"] == "input")
        self.assertEqual(control["data"],"seed")
        added = session.click(run_with(page, "Add")["target"], {str(control["target"]):"Bivax"})
        self.assertEqual(added["title"],"Bivax")
        run_with(added, "Bivax")
        self.assertEqual(next(r for r in added["runs"] if r["kind"]=="input")["data"],"")
        deleted = session.click(run_with(added,"Delete")["target"])
        self.assertNotIn("Bivax",[r["data"] for r in deleted["runs"]])
        self.assertEqual(deleted["scriptErrors"],0)

    def test_grid_nested_flex_and_cascade(self):
        session = self.open('''<style>.grid{display:grid;grid-template-columns:repeat(2, 1fr);gap:8px 12px}
        main.grid > .row {display:flex;gap:4px} .row strong{flex-grow:2;color:red} strong{color:blue}
        .hide{display:none}</style><main class="grid"><section class="hide">invisible</section>
        <section class="row"><i>A</i><strong>B</strong></section>
        <p>C</p><p>D</p></main>''')
        page = session.render()
        a,b,c,d = [run_with(page,k) for k in "ABCD"]
        tracks = b["tracks"]
        self.assertEqual(len(tracks),2)
        self.assertEqual((tracks[0]["column"],tracks[0]["cols"],tracks[0]["gap"],tracks[0]["rowgap"]), (0,2,"12px","8px"))
        self.assertEqual((a["tracks"][1]["weight"],tracks[1]["weight"],tracks[1]["units"]),(1,2,3))
        self.assertEqual((c["tracks"][0]["column"],d["tracks"][0]["row"],b["color"]),(1,1,"red"))
        self.assertNotIn("invisible",[r["data"] for r in page["runs"]])

    def test_visibility_hides_branch_and_later_state_reopens_it(self):
        session = self.open('''<style>.drawer{display:flex;visibility:hidden}
        .drawer.is-open{visibility:visible}</style>
        <aside class="drawer"><button>Closed menu</button></aside>
        <aside class="drawer" style="visibility:nope"><button>Invalid override</button></aside>
        <aside class="drawer is-open"><button>Open menu</button></aside>''')
        page = session.render()
        labels = [r["data"] for r in page["runs"]]
        self.assertNotIn("Closed menu",labels)
        self.assertNotIn("Invalid override",labels)
        self.assertIn("Open menu",labels)

    def test_deferred_external_script_and_origin_filter(self):
        def fetch_script(url, mode, cafile, **options):
            self.assertEqual((url, options["within"]),("https://example.test/after.js", ("example.test",443)))
            return Reply("window.order += 'D'",url,"text/javascript","TLS","group","cipher")
        html = """<script src="/after.js" defer></script><script src="https://other.invalid/site.js"></script>
        <script defer>window.order='I'</script><script type="module">window.order += 'M'</script>
        <p></p><script>window.order += 'C';document.addEventListener('DOMContentLoaded',()=>{
        document.querySelector('p').textContent=order});</script>"""
        with patch("assets.fetch", side_effect=fetch_script) as calls:
            page = self.open(html).render()
        self.assertEqual(calls.call_count,1)
        run_with(page,"ICDM")
        self.assertEqual(page["scriptErrors"],0)

    def test_permissions_and_unsupported_scripts(self):
        snippet = '<p>fallback</p><script>document.querySelector("p").textContent="ran"</script>'
        for html,header in [(snippet,True),('<meta http-equiv="Content-Security-Policy" content="default-src none">'+snippet,False)]:
            p = self.open(html,header).render()
            self.assertEqual(p["javascript"],"blocked-csp")
            run_with(p,"fallback")
        session = self.open('''<p id="out"></p><script type="application/json">throw 1</script>
            <script integrity="dummy">throw 2</script><script type="module">import "./unavailable.js"</script>
            <script>document.getElementById("out").textContent=[typeof fetch,typeof require,typeof std].join("/");</script>''')
        p = session.render()
        run_with(p,"function/undefined/undefined")
        self.assertEqual(p["scriptErrors"],1)

    def test_unresponsive_script_and_listener_errors(self):
        p = self.open('<p>Still readable</p><script>while(true){}</script>').render()
        self.assertEqual((p["javascript"],p["interactive"]),("stopped",False))
        run_with(p,"Still readable")
        s = self.open('<button onclick="throw new Error()">Click</button>')
        self.assertEqual(s.click(run_with(s.render(),"Click")["target"])["scriptErrors"],1)

    def test_realm_is_per_document(self):
        source='<p></p><script>window.count=(window.count || 0)+1;document.querySelector("p").textContent=String(count)</script>'
        for session in [self.open(source),self.open(source)]:
            run_with(session.render(),"1")
