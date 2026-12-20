"""A bounded iframe response becomes one isolated depth-1 child context."""
import os
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session, _FRAME_PAINT_WIRE, _prime_renderer_input
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
SITE = "https://library.test:8080/index.html"
FRAME = "https://library.test:8080/frame"


class FrameContexts(unittest.TestCase):
    def assert_js(self,realm,expression):
        result = realm.command(
            "if (!("+expression+")) throw new Error('test assertion failed')","s")
        self.assertIs(result,True,result)

    def open(self,parent_source,children):
        parent = Reply(parent_source,SITE,"text/html","","","")
        queue = [parent,*children]
        calls = []

        def send(url,*args,**kwargs):
            calls.append((url,kwargs))
            result = queue[len(calls)-1]
            policy = kwargs.get("response_policy")
            if policy is not None and not policy(
                    result.address,result.policies,result.frame_options):
                raise PermissionError("blocked from response headers")
            return result

        with patch("browser.fetch",side_effect=send):
            session = Session(SITE,"strict",ENGINE)
        self.addCleanup(session.close)
        return session,calls

    def test_parent_input_priming_does_not_block_on_a_stalled_renderer(self):
        process = subprocess.Popen(
            [sys.executable,"-c","import time;time.sleep(60)"],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        started = monotonic()
        try:
            remaining = _prime_renderer_input(process,"x"*(2*1024*1024),started+.05)
            self.assertIsNotNone(remaining)
            self.assertGreater(len(remaining),0)
            self.assertLess(monotonic()-started,.5)
        finally:
            process.kill()
            process.communicate()

    def test_stalled_parent_renderer_is_killed_within_the_shared_deadline(self):
        child = Reply("<p>bounded child</p>",FRAME,"text/html","","","")
        session,_ = self.open('<iframe src="/frame"></iframe><p>parent</p><script>0</script>',[child])
        original_popen = subprocess.Popen
        parent = []

        def stalled_parent(args,*rest,**kwargs):
            if not parent:
                process = original_popen(
                    [sys.executable,"-c","import time;time.sleep(60)"],*rest,**kwargs)
                parent.append(process)
                return process
            return original_popen(args,*rest,**kwargs)

        with patch("browser._LAYOUT_SECONDS",.05), \
             patch("browser.subprocess.Popen",side_effect=stalled_parent):
            with self.assertRaises(subprocess.TimeoutExpired):
                session.render()

        self.assertIsNotNone(parent[0].poll())
        self.assertIsNone(session.child_frame.paint_surface)

    def test_child_gets_own_realm_and_parent_load_fires_once(self):
        parent = """<body data-loaded="0"><iframe id="child" src="/frame"></iframe>
            <script>
              globalThis.parentSecret='parent'; globalThis.loadCount=0;
              document.getElementById('child').addEventListener('load',()=>{
                loadCount++; document.body.setAttribute('data-loaded',String(loadCount));
              });
            </script></body>"""
        child = Reply("""<body><p id="value">before</p><script>
              globalThis.childSecret='child';
              globalThis.parentIsOpaque=parent!==self && top===parent &&
                  parent.document===undefined && frameElement===null;
              document.getElementById('value').textContent='after';
            </script></body>""",FRAME,"text/html","","","")
        session,calls = self.open(parent,[child])

        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        context = session.child_frame
        self.assertIsNotNone(context)
        self.assertIsNot(context.realm,session.realm)
        self.assertEqual(context.status,"active")
        self.assert_js(context.realm,
            "childSecret==='child' && parentIsOpaque && document.getElementById('value').textContent==='after'")
        self.assert_js(context.realm,
            "typeof localStorage==='undefined' && typeof sessionStorage==='undefined'")
        self.assert_js(session.realm,
            "parentSecret==='parent' && typeof childSecret==='undefined' && "
            "parent===self && top===self && frameElement===null && loadCount===1 && "
            "document.getElementById('child').contentDocument===null && "
            "document.getElementById('child').contentWindow===null")
        body = next(attrs for _,tag,attrs,_ in session.tree.dom if tag=="body")
        self.assertEqual(body["data-loaded"],"1")
        self.assertEqual(session.frame_loads[0]["child_status"],"active")
        self.assertTrue(session.frame_loads[0]["realm"])
        self.assertTrue(session.frame_loads[0]["load"])

        self.assertIs(session.realm.command(
            {"op":"frameLoaded","node":context.node,"generation":context.generation}),False)
        self.assertIs(session.realm.command(
            {"op":"frameLoaded","node":context.node,"generation":context.generation+1}),False)

        session.update()
        self.assert_js(session.realm,"loadCount===1")

    def test_frame_load_precedes_parent_window_load(self):
        parent = """<iframe id="child" src="/frame"></iframe><script>
            globalThis.order=[];
            document.addEventListener('DOMContentLoaded',()=>order.push('dom:'+document.readyState));
            document.getElementById('child').addEventListener('load',()=>order.push('frame:'+document.readyState));
            window.addEventListener('load',()=>order.push('window:'+document.readyState));
        </script>"""
        child = Reply("<p>child</p>",FRAME,"text/html","","","")
        session,_ = self.open(parent,[child])

        self.assert_js(session.realm,
            "order.join('|')==='dom:interactive|frame:interactive|window:complete'")
        self.assertIs(session.realm.command({"op":"ready"}),True)
        self.assert_js(session.realm,
            "order.join('|')==='dom:interactive|frame:interactive|window:complete'")

    def test_dom_ready_frame_and_load_handler_navigation_finish_before_window_load(self):
        parent = """<script>
            globalThis.order=[];
            document.addEventListener('DOMContentLoaded',()=>{
              order.push('dom');
              const child=document.createElement('iframe'); child.id='child'; child.src='/frame';
              child.addEventListener('load',()=>{
                const count=order.filter(x=>x.startsWith('frame')).length+1;
                order.push('frame'+count);
                if (count===1) child.src='/second';
                else if (count===2) child.src='/third';
              });
              document.body.appendChild(child);
            });
            window.addEventListener('load',()=>order.push('window'));
        </script>"""
        first = Reply("<p>first</p>",FRAME,"text/html","","","")
        second = Reply("<p>second</p>","https://library.test:8080/second","text/html","","","")
        third = Reply("<p>third</p>","https://library.test:8080/third","text/html","","","")
        session,calls = self.open(parent,[first,second,third])

        self.assertEqual([url for url,_ in calls],
                         [SITE,FRAME,"https://library.test:8080/second","https://library.test:8080/third"])
        self.assert_js(session.realm,"order.join('|')==='dom|frame1|frame2|frame3|window'")
        self.assertEqual(session.child_frame.address,"https://library.test:8080/third")

    def test_frame_created_by_parent_load_does_not_delay_that_event(self):
        parent = """<iframe id="first" src="/frame"></iframe><script>
            globalThis.order=[];
            const child=document.getElementById('first');
            child.addEventListener('load',()=>order.push(
              'frame'+(order.filter(x=>x.startsWith('frame')).length+1)));
            window.addEventListener('load',()=>{
              order.push('window');
              child.src='/late';
            });
        </script>"""
        first = Reply("<p>first</p>",FRAME,"text/html","","","")
        late = Reply("<p>late</p>","https://library.test:8080/late","text/html","","","")
        session,calls = self.open(parent,[first,late])

        self.assertEqual([url for url,_ in calls],[SITE,FRAME,"https://library.test:8080/late"])
        self.assert_js(session.realm,"order.join('|')==='frame1|window|frame2'")

    def test_child_csp_blocks_its_script_without_blocking_static_document(self):
        child = Reply("<body><p>before</p><script>document.querySelector('p').textContent='after'</script></body>",
                      FRAME,"text/html","","", "", True,
                      ("script-src 'none'; frame-ancestors 'self'",))
        session,calls = self.open('<iframe src="/frame"></iframe>',[child])

        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertIsNone(session.realm)
        self.assertIsNotNone(session.child_frame)
        self.assertIsNone(session.child_frame.realm)
        text = next(kids for _,tag,_,kids in session.child_frame.tree.dom if tag=="p")
        self.assertEqual(text,["before"])
        self.assertTrue(session.frame_loads[0]["document"])
        self.assertFalse(session.frame_loads[0]["realm"])
        surface, = session.render()["frames"].values()
        self.assertIn("before","".join(r["data"] for r in surface["runs"]))

    def test_transient_parent_meta_csp_blocks_a_later_frame_request(self):
        parent = """<script>
            const policy=document.createElement('meta');
            policy.setAttribute('http-equiv','Content-Security-Policy');
            policy.setAttribute('content',"frame-src 'none'");
            document.head.appendChild(policy);
            policy.remove();
            const child=document.createElement('iframe');
            child.src='/frame'; document.body.appendChild(child);
        </script>"""
        child = Reply("<p>must not load</p>",FRAME,"text/html","","","")
        session,calls = self.open(parent,[child])

        self.assertEqual([url for url,_ in calls],[SITE])
        self.assertIsNone(session.child_frame)
        self.assertEqual(session.frame_loads[-1]["error"],"PermissionError")

    def test_frame_policy_is_independent_of_an_unrelated_style_restriction(self):
        parent = """<script>
            const policy=document.createElement('meta');
            policy.setAttribute('http-equiv','Content-Security-Policy');
            policy.setAttribute('content',"frame-src 'self'; style-src 'self'");
            document.head.appendChild(policy);
            policy.remove();
            const child=document.createElement('iframe');
            child.src='/frame'; document.body.appendChild(child);
        </script>"""
        child = Reply("<p>allowed child</p>",FRAME,"text/html","","","")
        session,calls = self.open(parent,[child])

        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertIsNotNone(session.child_frame)
        self.assertIn("allowed child","".join(
            run["data"] for surface in session.render()["frames"].values()
            for run in surface["runs"]))

    def test_child_csp_cannot_bypass_inline_style_policy_during_paint(self):
        child = Reply('<style>p{color:red}</style><p style="color:blue">plain</p>',
                      FRAME,"text/html","","", "", True,
                      ("script-src 'none'; style-src 'none'; frame-ancestors 'self'",))
        session,_ = self.open('<iframe src="/frame"></iframe>',[child])
        self.assertEqual(session.child_frame.status,"static")
        self.assertFalse(session.child_frame.element_styles)
        self.assertFalse(session.child_frame.attribute_styles)
        surface, = session.render()["frames"].values()
        text = next(r for r in surface["runs"] if r["kind"]=="text" and r["data"]=="plain")
        self.assertNotIn(text["color"].lower(),("blue","red"))

    def test_child_paint_is_separate_clipped_and_inert(self):
        parent = """<p>PARENT_BEFORE</p><iframe id="child" width="80" height="40" src="/frame">PARENT_FALLBACK</iframe>
            <p>PARENT_AFTER</p><script>globalThis.parentRan=true</script>"""
        child = Reply("""<p id="value">CHILD_BEFORE</p><a href="/next">CHILD_LINK</a>
            <input type="password" value="secret" placeholder="Password">
            <button onclick="globalThis.clicked=true">CHILD_BUTTON</button>
            <img src="/secret.png" width="18" height="18" alt="CHILD_IMAGE">
            <script>document.getElementById('value').textContent='CHILD_AFTER'</script>""",
            FRAME,"text/html","","","")
        session,calls = self.open(parent,[child])
        page = session.render()

        self.assertEqual(len(page["frames"]),1)
        key,surface = next(iter(page["frames"].items()))
        self.assertEqual((surface["width"],surface["height"]),(80,40))
        self.assertEqual(key,f"{session.child_frame.node}:{session.child_frame.generation}")
        frame_run = next(r for r in page["runs"] if r["kind"]=="frame")
        self.assertEqual(frame_run["frame"],key)
        before = next(i for i,r in enumerate(page["runs"]) if "PARENT_BEFORE" in r["data"])
        frame = page["runs"].index(frame_run)
        after = next(i for i,r in enumerate(page["runs"]) if "PARENT_AFTER" in r["data"])
        self.assertLess(before,frame)
        self.assertLess(frame,after)
        self.assertNotIn("PARENT_FALLBACK","".join(r["data"] for r in page["runs"]))

        child_text = "".join(r["data"] for r in surface["runs"])
        self.assertIn("CHILD_AFTER",child_text)
        self.assertNotIn("CHILD_BEFORE",child_text)
        self.assertIn("CHILD_LINK",child_text)
        self.assertTrue(all(r["target"]==-1 and r["href"]=="" for r in surface["runs"]))
        self.assertFalse(any("linkBox" in r for r in surface["runs"]))
        self.assertNotIn("secret",json.dumps(surface))
        child_image, = [r for r in surface["runs"] if r["kind"]=="image"]
        self.assertEqual((child_image["data"],child_image["image"],child_image.get("inlineImage"),
                          child_image["target"],child_image["href"]),
                         ("CHILD_IMAGE","",True,-1,""))
        self.assertNotIn("linkBox",child_image)
        self.assertEqual(surface["images"],{})
        self.assertEqual(len(calls),2)
        self.assertFalse(session.links)
        self.assertFalse(session.fields)
        self.assertFalse(page["controls"])

    def test_child_inline_marker_counts_against_unchanged_paint_wire_budget(self):
        child = Reply('<img width="18" src="/logo.png" alt="Y">',FRAME,"text/html","","","")
        session,_ = self.open('<iframe src="/frame"></iframe>',[child])
        plain = {"node":0,"kind":"image","linkBox":"","image":"0","data":"Y"}
        marked = dict(plain,linkBox="inline-image")
        compact = lambda row: json.dumps([row],separators=(",",":"))
        self.assertEqual(len(compact(marked).encode())-len(compact(plain).encode()),12)

        marked["pad"] = ""
        base = compact(marked)
        marked["pad"] = "x" * (_FRAME_PAINT_WIRE-len(base.encode()))
        exact = compact(marked)
        self.assertEqual(len(exact.encode()),_FRAME_PAINT_WIRE)
        completed = subprocess.CompletedProcess([ENGINE],0,exact,"")
        with patch("browser.subprocess.run",return_value=completed):
            surface = session._frame_paint(store=False)
        run, = surface["runs"]
        self.assertEqual((run["kind"],run["image"],run.get("inlineImage"),run["target"],run["href"]),
                         ("image","",True,-1,""))
        self.assertNotIn("linkBox",run)

        oversized = subprocess.CompletedProcess([ENGINE],0,exact+" ","")
        with patch("browser.subprocess.run",return_value=oversized), \
             self.assertRaisesRegex(ValueError,"wire budget"):
            session._frame_paint(store=False)

    def test_cold_parent_and_child_layout_start_concurrently(self):
        child = Reply("<p>parallel child</p>",FRAME,"text/html","","","")
        session,_ = self.open('<iframe src="/frame"></iframe><p>parent</p><script>0</script>',[child])
        parents = []
        original_popen = subprocess.Popen
        original_run = subprocess.run

        def delayed_parent(args,*rest,**kwargs):
            command = [sys.executable,"-c",
                       "import os,sys,time;time.sleep(.15);os.execv(sys.argv[1],sys.argv[1:])",
                       *map(str,args)]
            process = original_popen(command,*rest,**kwargs)
            parents.append(process)
            return process

        def child_while_parent_lives(*args,**kwargs):
            self.assertEqual(len(parents),1)
            self.assertIsNone(parents[0].poll())
            return original_run(*args,**kwargs)

        with patch("browser.subprocess.Popen",side_effect=delayed_parent) as parent_render, \
             patch("browser.subprocess.run",side_effect=child_while_parent_lives) as child_render:
            page = session.render()

        # subprocess.run starts the child renderer through Popen as well. The
        # direct parent Popen is nevertheless already live when that happens.
        self.assertEqual(parent_render.call_count,2)
        self.assertEqual(child_render.call_count,1)
        self.assertIsNotNone(parents[0].poll())
        surface, = page["frames"].values()
        self.assertIn("parallel child","".join(run["data"] for run in surface["runs"]))

        # Both caches are hot on the next frame, so neither renderer restarts.
        with patch("browser.subprocess.Popen",wraps=subprocess.Popen) as parent_render, \
             patch("browser.subprocess.run",wraps=subprocess.run) as child_render:
            repeated = session.render()
        self.assertEqual(parent_render.call_count,0)
        self.assertEqual(child_render.call_count,0)
        self.assertEqual(repeated["frames"],page["frames"])

    def test_hidden_frame_ignores_speculative_paint_failure(self):
        child = Reply("<p>hidden child</p><script>0</script>",FRAME,"text/html","","","")
        session,_ = self.open(
            '<style>iframe{display:none}</style><iframe id="f" src="/frame"></iframe><script>0</script>',[child])
        context = session.child_frame
        process = context.realm.process

        with patch.object(session,"_frame_paint",side_effect=ValueError("speculative")) as paint:
            page = session.render()

        self.assertEqual(paint.call_count,1)
        self.assertEqual(page["frames"],{})
        self.assertIs(session.child_frame,context)
        self.assertIsNone(context.paint_surface)
        self.assertIsNone(process.poll())
        self.assertNotIn("paint_error",session.frame_loads[-1])

        with patch.object(session,"_frame_paint",side_effect=AssertionError("must stay memoized")) as paint:
            repeated = session.render()
        self.assertEqual(paint.call_count,0)
        self.assertEqual(repeated["frames"],{})

        self.assertIs(session.realm.command(
            "document.getElementById('f').style.setProperty('display','block')","s"),True)
        session.update()
        revealed = session.render()
        self.assertEqual(len(revealed["frames"]),1)
        self.assertIs(session.child_frame,context)
        self.assertIn("hidden child","".join(
            run["data"] for surface in revealed["frames"].values() for run in surface["runs"]))
        self.assertIsNone(process.poll())

    def test_static_hidden_frame_does_not_repeat_speculative_layout(self):
        child = Reply("<p>static hidden</p><script>0</script>",FRAME,"text/html","","","")
        session,_ = self.open(
            '<style>iframe{display:none}</style><iframe src="/frame"></iframe>',[child])
        context = session.child_frame

        with patch("browser.subprocess.Popen",wraps=subprocess.Popen) as parent_render, \
             patch("browser.subprocess.run",wraps=subprocess.run) as child_render:
            first = session.render()
            first_parent,first_child = parent_render.call_count,child_render.call_count
            second = session.render()
            second_parent = parent_render.call_count-first_parent
            second_child = child_render.call_count-first_child

        self.assertEqual((first_parent,first_child),(2,1))
        self.assertEqual((second_parent,second_child),(1,1))
        self.assertEqual(first["frames"],{})
        self.assertEqual(second["frames"],{})
        self.assertIs(session.child_frame,context)
        self.assertIsNone(context.paint_surface)

    def test_parent_layout_failure_never_commits_speculative_child_surface(self):
        child = Reply("<p>atomic child</p><script>0</script>",FRAME,"text/html","","","")
        session,_ = self.open('<iframe src="/frame"></iframe><script>0</script>',[child])
        context = session.child_frame
        process = context.realm.process
        original_popen = subprocess.Popen
        calls = 0

        def fail_parent(args,*rest,**kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                args = [sys.executable,"-c",
                        "import sys;sys.stderr.write('bad parent');sys.exit(1)"]
            return original_popen(args,*rest,**kwargs)

        with patch("browser.subprocess.Popen",side_effect=fail_parent):
            with self.assertRaisesRegex(ValueError,"bad parent"):
                session.render()

        self.assertIs(session.child_frame,context)
        self.assertIsNone(context.paint_surface)
        self.assertIsNone(process.poll())
        self.assertNotIn("paint_error",session.frame_loads[-1])
        recovered = session.render()
        self.assertEqual(len(recovered["frames"]),1)
        self.assertIn("atomic child","".join(
            run["data"] for surface in recovered["frames"].values() for run in surface["runs"]))

    def test_frame_paint_resizes_without_refetching_document(self):
        child = Reply("<p>resized</p>",FRAME,"text/html","","","")
        session,calls = self.open(
            '<iframe id="child" width="80" height="40" src="/frame"></iframe><script>0</script>',[child])
        first, = session.render()["frames"].values()
        self.assertEqual((first["width"],first["height"]),(80,40))

        self.assertIs(session.realm.command(
            "const f=document.getElementById('child');"
            "f.setAttribute('width','120');f.setAttribute('height','60')","s"),True)
        session.update()
        second, = session.render()["frames"].values()
        self.assertEqual((second["width"],second["height"]),(120,60))
        self.assertEqual(len(calls),2)

    def test_frame_resize_failure_drops_stale_surface_and_child_process(self):
        child = Reply("<p>resized</p><script>globalThis.ready=true</script>",
                      FRAME,"text/html","","","")
        session,_ = self.open(
            '<iframe id="child" width="80" height="40" src="/frame"></iframe><script>0</script>',[child])
        session.render()
        context = session.child_frame
        process = context.realm.process
        self.assertIs(session.realm.command(
            "document.getElementById('child').setAttribute('width','120')","s"),True)

        with patch.object(context.realm,"snapshot_if_changed",side_effect=ValueError("bad snapshot")):
            session.update()

        self.assertIsNone(session.child_frame)
        self.assertIsNotNone(process.poll())
        self.assertEqual(session.render()["frames"],{})
        self.assertEqual(session.frame_loads[-1]["resize_error"],"ValueError")

    def test_frame_paint_dimensions_are_bounded(self):
        child = Reply("<p>bounded</p>",FRAME,"text/html","","","")
        session,_ = self.open('<iframe width="99999" height="0" src="/frame"></iframe>',[child])
        surface, = session.render()["frames"].values()
        self.assertEqual((surface["width"],surface["height"]),(8192,1))

    def test_frame_paint_failure_closes_child_and_exposes_no_partial_surface(self):
        child = Reply("<p>child</p><script>globalThis.ready=true</script>",
                      FRAME,"text/html","","","")
        session,_ = self.open('<iframe src="/frame"></iframe><script>0</script>',[child])
        process = session.child_frame.realm.process
        with patch.object(session,"_frame_paint",side_effect=ValueError("paint failed")):
            page = session.render()

        self.assertEqual(page["frames"],{})
        self.assertFalse(any(r["kind"]=="frame" for r in page["runs"]))
        self.assertIsNone(session.child_frame)
        self.assertIsNotNone(process.poll())
        self.assertEqual(session.frame_loads[-1]["paint_error"],"ValueError")

    def test_child_external_script_stays_inside_shared_frame_budget(self):
        child = Reply("""<script src="/outside.js"></script>
            <script>globalThis.inlineRan=true</script>""",FRAME,"text/html","","","")
        session,calls = self.open('<iframe src="/frame"></iframe>',[child])

        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertIsNotNone(session.child_frame.realm)
        self.assert_js(session.child_frame.realm,"inlineRan===true")
        self.assertEqual(session.child_frame.script_loads,[])

    def test_cross_origin_sandbox_and_capacity_fail_closed(self):
        other = Reply("<p>other</p>","https://other.test/frame","text/html","","","")
        cross,calls = self.open('<iframe src="/frame"></iframe>',[other])
        self.assertEqual(len(calls),2)
        self.assertIsNone(cross.child_frame)
        self.assertEqual(cross.frame_loads[0]["activation"],"cross-origin")
        self.assertEqual(cross.render()["frames"],{})

        same = Reply("<p>same</p>",FRAME,"text/html","","","")
        sandbox,_ = self.open('<iframe sandbox="allow-scripts" src="/frame"></iframe>',[same])
        self.assertIsNone(sandbox.child_frame)
        self.assertEqual(sandbox.frame_loads[0]["activation"],"sandbox")

        first = Reply("<p>first</p>",FRAME,"text/html","","","")
        second = Reply("<p>second</p>","https://library.test:8080/second","text/html","","","")
        limited,calls = self.open(
            '<iframe src="/frame"></iframe><iframe src="/second"></iframe>',[first,second])
        self.assertEqual(len(calls),3)
        self.assertEqual(limited.child_frame.address,FRAME)
        self.assertEqual(limited.frame_loads[1]["activation"],"capacity")

    def test_generation_replaces_and_disconnect_closes_child_process(self):
        parent = '<iframe id="child" src="/frame"></iframe><script>globalThis.ready=true</script>'
        first = Reply("<script>globalThis.version='first'</script>",FRAME,"text/html","","","")
        session,_ = self.open(parent,[first])
        old = session.child_frame
        old_process = old.realm.process
        old_key, = session.render()["frames"]

        second_url = "https://library.test:8080/second"
        second = Reply("<script>globalThis.version='second'</script>",second_url,"text/html","","","")
        self.assertIs(session.realm.command(
            "document.getElementById('child').src='/second'","s"),True)
        with patch("browser.fetch",return_value=second) as send:
            session.update()
        send.assert_called_once()
        self.assertIsNot(session.child_frame,old)
        self.assertIsNotNone(old_process.poll())
        self.assert_js(session.child_frame.realm,"version==='second'")
        new_key, = session.render()["frames"]
        self.assertNotEqual(old_key,new_key)

        current_process = session.child_frame.realm.process
        self.assertIs(session.realm.command("document.getElementById('child').remove()","s"),True)
        session.update()
        self.assertIsNone(session.child_frame)
        self.assertIsNotNone(current_process.poll())
        self.assertEqual(session.render()["frames"],{})

    def test_load_handler_navigation_drops_stale_child_before_next_turn(self):
        parent = """<iframe id="child" src="/frame"></iframe><script>
            globalThis.loads=0;
            const child=document.getElementById('child');
            child.addEventListener('load',()=>{ if (++loads===1) child.src='/second'; });
        </script>"""
        first = Reply("<script>globalThis.version='first'</script>",FRAME,"text/html","","","")
        second_url = "https://library.test:8080/second"
        second = Reply("<script>globalThis.version='second'</script>",second_url,"text/html","","","")
        session,calls = self.open(parent,[first,second])

        self.assertEqual([url for url,_ in calls],[SITE,FRAME,second_url])
        self.assertIsNotNone(session.child_frame)
        self.assertEqual(session.child_frame.address,second_url)
        self.assert_js(session.child_frame.realm,"version==='second'")
        self.assert_js(session.realm,"loads===2")
        self.assertTrue(session.frame_loads[0]["load"])
        self.assertTrue(session.frame_loads[1]["load"])

    def test_nested_frame_is_not_requested_or_instantiated(self):
        child = Reply("""<iframe src="/nested"></iframe>
            <script>globalThis.childRan=true</script>""",FRAME,"text/html","","","")
        session,calls = self.open(
            '<iframe src="/frame"></iframe><script>globalThis.parentRan=true</script>',[child])
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assert_js(session.child_frame.realm,"childRan===true")
        nested, = session.child_frame.realm.command({"op":"frameRequests"})
        self.assertEqual(nested["url"],"https://library.test:8080/nested")
        self.assertEqual(len(session.frame_loads),1)


if __name__ == "__main__":
    unittest.main()
