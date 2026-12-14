"""A bounded iframe response becomes one isolated depth-1 child context."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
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

        current_process = session.child_frame.realm.process
        self.assertIs(session.realm.command("document.getElementById('child').remove()","s"),True)
        session.update()
        self.assertIsNone(session.child_frame)
        self.assertIsNotNone(current_process.poll())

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
