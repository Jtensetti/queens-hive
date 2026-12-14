"""Host-side frame navigation keeps network and embedding policy separate."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
SITE = "https://library.test:8080/books/index.html"
FRAME = "https://library.test:8080/frame?value=1"
SCRIPT = """<body><script nonce="c2FmZQ==">
    const frame=document.createElement("iframe");
    frame.src="/frame?value=1#entry";
    document.body.appendChild(frame);
</script></body>"""


class FrameNavigation(unittest.TestCase):
    def open(self, parent_policies=(), child_policies=("frame-ancestors 'self'",),
             frame_options=("SAMEORIGIN",)):
        parent=Reply(SCRIPT,SITE,"text/html","","","",bool(parent_policies),parent_policies)
        child=Reply("<p>Child</p>",FRAME,"text/html","","","",bool(child_policies),
                    child_policies,frame_options=frame_options)
        calls=[]
        def send(url,*args,**kwargs):
            calls.append((url,kwargs))
            result = parent if len(calls)==1 else child
            policy = kwargs.get("response_policy")
            if policy is not None and not policy(
                    result.address,result.policies,result.frame_options):
                raise PermissionError("blocked from response headers")
            return result
        with patch("browser.fetch",side_effect=send):
            session=Session(SITE,"strict",ENGINE)
        self.addCleanup(session.close)
        return session,calls

    def test_same_origin_document_is_requested_once_without_credentials(self):
        session,calls=self.open()
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertIsNone(calls[1][1]["jar"])
        self.assertTrue(calls[1][1]["navigation"])
        self.assertEqual(len(session.frame_loads),1)
        self.assertEqual(session.frame_loads[0]["status"],200)
        self.assertTrue(session.frame_loads[0]["admitted"])
        session.render()
        self.assertEqual(len(calls),2)

    def test_host_snapshot_authorizes_valid_whatwg_serialization_variants(self):
        variants = ("/a b","https://EXAMPLE.com:443/x",
                    "https://r\N{LATIN SMALL LETTER A WITH DIAERESIS}ksm\N{LATIN SMALL LETTER O WITH DIAERESIS}rg\N{LATIN SMALL LETTER A WITH DIAERESIS}s.test/x")
        for raw in variants:
            with self.subTest(raw=raw):
                source=(f'<body><iframe src="{raw}"></iframe>'
                        '<script>globalThis.ready=true</script></body>')
                target=urljoin(SITE,raw)
                parent=Reply(source,SITE,"text/html","","","")
                child=Reply("<p>Child</p>",target,"text/html","","","")
                calls=[]
                def send(url,*args,**kwargs):
                    calls.append(url)
                    return parent if len(calls)==1 else child
                with patch("browser.fetch",side_effect=send):
                    session=Session(SITE,"strict",ENGINE)
                self.addCleanup(session.close)
                self.assertEqual(calls,[SITE,target])
                self.assertTrue(session.frame_loads[0]["admitted"])

    def test_parent_policy_blocks_before_network(self):
        policy="script-src 'nonce-c2FmZQ=='; frame-src 'none'"
        session,calls=self.open((policy,))
        self.assertEqual([url for url,_ in calls],[SITE])
        self.assertEqual(session.frame_loads[0]["error"],"PermissionError")
        self.assertFalse(session.frame_loads[0]["admitted"])

    def test_dynamic_meta_policy_blocks_before_network(self):
        source="""<body><script>
            const policy=document.createElement('meta');
            policy.setAttribute('http-equiv','Content-Security-Policy');
            policy.setAttribute('content',\"frame-src 'none'\");
            document.head.appendChild(policy);
            const frame=document.createElement('iframe');
            frame.src='/frame?value=1'; document.body.appendChild(frame);
        </script></body>"""
        parent=Reply(source,SITE,"text/html","","","")
        with patch("browser.fetch",return_value=parent) as send:
            session=Session(SITE,"strict",ENGINE)
        self.addCleanup(session.close)
        send.assert_called_once()
        self.assertEqual(session.frame_loads[0]["error"],"PermissionError")
        self.assertFalse(session.frame_loads[0]["admitted"])

        # Removing a meta CSP does not remove a policy that already became
        # active. A second generation must stay blocked before transport.
        self.assertIs(session.realm.command("""
            document.querySelector('meta').remove();
            document.querySelector('iframe').src='/frame?value=2';
        ""","s"),True)
        with patch("browser.fetch") as retry:
            session.update()
        retry.assert_not_called()
        self.assertEqual(session.frame_loads[1]["error"],"PermissionError")
        self.assertFalse(session.frame_loads[1]["admitted"])

    def test_dynamic_meta_policy_persists_without_same_turn_frame(self):
        source="""<body><script>
            const policy=document.createElement('meta');
            policy.setAttribute('http-equiv','Content-Security-Policy');
            policy.setAttribute('content',"frame-src 'none'");
            document.head.appendChild(policy);
        </script></body>"""
        parent=Reply(source,SITE,"text/html","","","")
        with patch("browser.fetch",return_value=parent) as send:
            session=Session(SITE,"strict",ENGINE)
        self.addCleanup(session.close)
        send.assert_called_once()
        self.assertIn("frame-src 'none'",session._frame_policies)

        self.assertIs(session.realm.command("""
            document.querySelector('meta').remove();
            const frame=document.createElement('iframe');
            frame.src='/frame?value=2'; document.body.appendChild(frame);
        ""","s"),True)
        with patch("browser.fetch") as retry:
            session.update()
        retry.assert_not_called()
        self.assertEqual(session.frame_loads[0]["error"],"PermissionError")
        self.assertFalse(session.frame_loads[0]["admitted"])

    def test_load_handler_policy_is_retained_and_policy_cap_fails_closed(self):
        source="""<body><iframe id="child" src="/frame?value=1"></iframe><script>
            document.getElementById('child').addEventListener('load',()=>{
              const policy=document.createElement('meta');
              policy.setAttribute('http-equiv','Content-Security-Policy');
              policy.setAttribute('content',"frame-src 'none'");
              document.head.appendChild(policy);
            });
        </script></body>"""
        parent=Reply(source,SITE,"text/html","","","")
        child=Reply("<p>child</p>",FRAME,"text/html","","","")
        with patch("browser.fetch",side_effect=[parent,child]) as send:
            session=Session(SITE,"strict",ENGINE)
        self.addCleanup(session.close)
        self.assertEqual(send.call_count,2)
        self.assertIn("frame-src 'none'",session._frame_policies)

        self.assertIs(session.realm.command("""
            document.querySelector('meta').remove();
            document.getElementById('child').src='/frame?value=2';
        ""","s"),True)
        with patch("browser.fetch") as retry:
            session.update()
        retry.assert_not_called()
        self.assertEqual(session.frame_loads[-1]["error"],"PermissionError")
        node=next(ref for ref,tag,_,_ in session.tree.dom if tag=="iframe")

        session._frame_policy_blocked=False
        session._frame_policies=[]
        session._frame_policy_bytes=0
        policies=["frame-src 'self'; report-to p"+str(i) for i in range(33)]
        session._observe_frame_policies(session.tree,policies)
        self.assertTrue(session._frame_policy_blocked)
        with patch("browser.fetch") as retry:
            session.settle_frames([{"node":node,"generation":99,
                                    "url":FRAME}])
        retry.assert_not_called()
        self.assertEqual(session.frame_loads[-1]["error"],"PermissionError")

    def test_redirect_policy_and_response_restrictions_remain_host_side(self):
        policy="script-src 'nonce-c2FmZQ=='; frame-src 'self'"
        session,calls=self.open((policy,),("frame-ancestors 'none'",),())
        self.assertFalse(session.frame_loads[0]["admitted"])
        redirect_policy=calls[1][1]["url_policy"]
        self.assertTrue(redirect_policy(FRAME))
        self.assertFalse(redirect_policy("https://other.test/frame"))

        denied,calls=self.open((),(),("DENY",))
        self.assertEqual(len(calls),2)
        self.assertFalse(denied.frame_loads[0]["admitted"])

    def test_static_parent_requests_its_frame_without_creating_a_realm(self):
        parent=Reply('<iframe src="/frame?value=1#entry"></iframe>',SITE,"text/html","","","")
        child=Reply("<p>Child</p>",FRAME,"text/html","","","")
        calls=[]
        def send(url,*args,**kwargs):
            calls.append((url,kwargs))
            return parent if len(calls)==1 else child
        with patch("browser.fetch",side_effect=send):
            session=Session(SITE,"strict",ENGINE)
        self.addCleanup(session.close)
        self.assertIsNone(session.realm)
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertEqual(session.frame_loads[0]["status"],200)
        self.assertTrue(session.frame_loads[0]["admitted"])

    def test_empty_queue_does_not_start_deadline_and_malformed_static_src_is_bounded(self):
        parent=Reply("<p>No frames yet</p>",SITE,"text/html","","","")
        with patch("browser.fetch",return_value=parent):
            empty=Session(SITE,"strict",ENGINE)
        self.addCleanup(empty.close)
        self.assertIsNone(empty._frame_deadline)
        empty.settle_frames([])
        self.assertIsNone(empty._frame_deadline)

        malformed=Reply("<iframe src='//['></iframe>",SITE,"text/html","","","")
        with patch("browser.fetch",return_value=malformed):
            rejected=Session(SITE,"strict",ENGINE)
        self.addCleanup(rejected.close)
        self.assertEqual(len(rejected.frame_loads),1)
        self.assertEqual(rejected.frame_loads[0]["error"],"ValueError")
        self.assertFalse(rejected.frame_loads[0]["admitted"])

        oversized=Reply('<iframe src="/'+('a'*8193)+'"></iframe>',SITE,
                        "text/html","","","")
        with patch("browser.fetch",return_value=oversized):
            bounded=Session(SITE,"strict",ENGINE)
        self.addCleanup(bounded.close)
        self.assertEqual(len(bounded.frame_loads),1)
        self.assertEqual(bounded.frame_loads[0]["error"],"ValueError")
        self.assertFalse(bounded.frame_loads[0]["admitted"])

    def test_blocked_mutations_have_a_document_lifetime_cap(self):
        policy="script-src 'nonce-c2FmZQ=='; frame-src 'none'"
        session,calls=self.open((policy,))
        for value in range(40):
            self.assertTrue(session.realm.command(
                f"document.querySelector('iframe').src='/blocked-{value}'","s"))
            session.update()
        self.assertEqual([url for url,_ in calls],[SITE])
        self.assertEqual(len(session._frame_seen),16)
        self.assertEqual(len(session.frame_loads),16)
        self.assertEqual(session._frame_request_count,16)

    def test_failed_reads_and_later_updates_share_byte_and_time_budgets(self):
        session,_=self.open()
        session._frame_bytes=1024*1024-7
        self.assertTrue(session.realm.command(
            "document.querySelector('iframe').src='/fails'","s"))
        with patch("browser.fetch",side_effect=ValueError("private failure")) as send:
            session.update()
        send.assert_called_once()
        self.assertEqual(session._frame_bytes,1024*1024)

        self.assertTrue(session.realm.command(
            "document.querySelector('iframe').src='/over-budget'","s"))
        with patch("browser.fetch") as send:
            session.update()
        send.assert_not_called()
        self.assertEqual(session.frame_loads[-1]["error"],"TimeoutError")

        timed,_=self.open()
        timed._frame_deadline=0
        self.assertTrue(timed.realm.command(
            "document.querySelector('iframe').src='/too-late'","s"))
        with patch("browser.fetch") as send:
            timed.update()
        send.assert_not_called()
        self.assertEqual(timed.frame_loads[-1]["error"],"TimeoutError")


if __name__ == "__main__":
    unittest.main()
