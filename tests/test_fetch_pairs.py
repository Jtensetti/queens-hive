"""Document Fetch limits must hold when a script queues two calls at once."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"host"))
from browser import Session
from transport import Reply

SITE = "https://archive.test/"
LIMIT = 256 * 1024


def queued(index, **changes):
    return dict(id=index,url=SITE+str(index),method="GET",body=None,credentials="same-origin",
                mode="cors",headers=[]) | changes


class FetchPairs(unittest.TestCase):
    def settle(self, groups, handler, *, received=0, uploaded=0, policy=None):
        s = Session.__new__(Session)
        s.address, s.mode, s.cafile = SITE, "strict", "roots.pem"
        s.jar, s.nonce_policy, s.blocked = object(),policy,False
        s.fetch_count, s.fetch_bytes, s.fetch_upload_bytes = 0,received,uploaded
        s.fetch_observations = []
        batches = iter([*groups,[]])
        log = []
        def command(item):
            if item["op"]=="requestBatch":
                return {"requests":next(batches),"frames":[]}
            log.append(item)
        s.realm = Mock(command=command)
        initial = object()
        with patch("browser.fetch",side_effect=handler) as send:
            s.settle_fetches(initial)
        self.assertEqual(len(log),sum(map(len,groups)))
        return s,log,send,initial

    def test_only_one_idle_socket_owner_and_one_deadline_for_all_groups(self):
        def receive(url,mode,cafile,**kwargs):
            self.assertEqual((mode,cafile),("strict","roots.pem"))
            self.assertEqual(kwargs["within"],("archive.test",443))
            self.assertTrue(kwargs["fetch_api"])
            return Reply("ok",url,"text/plain","","","")
        s,log,send,initial=self.settle([[queued(1),queued(2)],[queued(3,credentials="omit")]],receive)
        options={c.args[0]:c.kwargs for c in send.call_args_list}
        self.assertEqual(len({o["deadline"] for o in options.values()}),1)
        self.assertIs(options[SITE+"1"]["_initial"],initial)
        self.assertIsNone(options[SITE+"2"]["_initial"])
        self.assertIsNone(options[SITE+"3"]["_initial"])
        self.assertIsNone(options[SITE+"3"]["jar"])
        self.assertEqual([r["id"] for r in log],[1,2,3])
        self.assertEqual([o.get("pair") for o in s.fetch_observations],[1,1,None])
        self.assertEqual(s.fetch_bytes,6)

    def test_last_bytes_force_serial_checks_before_network(self):
        def receive(url,*args,**kwargs):
            return Reply("å",url,"text/plain","","","")
        s,log,send,_=self.settle([[queued(1),queued(2)]],receive,received=4*LIMIT-2)
        self.assertEqual(send.call_count,1)
        self.assertEqual(send.call_args.kwargs["max_bytes"],2)
        self.assertEqual(s.fetch_bytes,4*LIMIT)
        self.assertEqual([r["error"] for r in log],[False,True])
        self.assertTrue(all("pair" not in o for o in s.fetch_observations))

    def test_parallel_replies_do_not_exceed_document_or_item_limits(self):
        def receive(url,*args,**kwargs):
            self.assertEqual(kwargs["max_bytes"],LIMIT)
            return Reply("å"*(LIMIT//2 + int(url.endswith("/1"))),url,"text/plain","","","")
        s,log,send,_=self.settle([[queued(1),queued(2),queued(3),queued(4)]],receive,received=2*LIMIT)
        self.assertEqual(send.call_count,3)
        self.assertEqual(s.fetch_bytes,4*LIMIT)
        self.assertEqual([r["error"] for r in log],[True,False,False,True])
        self.assertEqual([o.get("pair") for o in s.fetch_observations],[1,1,None,None])

    def test_binary_body_uses_the_last_document_bytes_once(self):
        def receive(url,*args,**kwargs):
            return Reply(b"\xff\xfe",url,"application/octet-stream","","","")
        for remaining in (1,2):
            with self.subTest(remaining=remaining):
                s,log,send,_=self.settle([[queued(1),queued(2)]],receive,received=4*LIMIT-remaining)
                self.assertEqual(log[0]["error"],remaining==1)
                self.assertTrue(log[1]["error"])
                if remaining==2:
                    self.assertIsNone(log[0]["body"])
                    self.assertEqual(log[0]["body64"],"//4=")
                    self.assertEqual(send.call_count,1)
                    self.assertEqual(s.fetch_bytes,4*LIMIT)

    def test_no_upload_overcommit_no_replay_after_failure(self):
        pair=[queued(i,method="POST",body="q=ok",
                     headers=[["content-type","application/x-www-form-urlencoded;charset=UTF-8"]]) for i in (1,2)]
        def interrupt(*args,**kwargs):
            raise TimeoutError("Private server details")
        s,log,send,_=self.settle([pair],interrupt,uploaded=LIMIT-4)
        self.assertEqual(send.call_count,1)
        self.assertEqual(s.fetch_upload_bytes,LIMIT)
        self.assertTrue(all(row["error"] for row in log))
        self.assertEqual([o["error"] for o in s.fetch_observations],["TimeoutError","ValueError"])
        s,log,send,_=self.settle([pair],interrupt)
        self.assertEqual(send.call_count,2)
        self.assertEqual(s.fetch_upload_bytes,8)
        self.assertTrue(all(r["error"] for r in log))
        self.assertNotIn("Private",repr(s.fetch_observations)+repr(log))
        self.assertTrue(all(c.kwargs["_initial"] is None for c in send.call_args_list))

    def test_bodyless_post_never_uses_the_initial_get_connection(self):
        def receive(url,*args,**kwargs):
            self.assertIsNone(kwargs["_initial"])
            self.assertEqual(kwargs["request_method"],"POST")
            return Reply("ok",url,"text/plain","","","")
        s,log,send,_=self.settle([[queued(1,method="POST")]],receive)
        self.assertFalse(log[0]["error"])
        self.assertEqual(send.call_count,1)

    def test_origin_policy_and_renderer_validation_apply_to_both_slots(self):
        def receive(url,*args,**kwargs):
            return Reply("ok",url,"text/plain","","","")
        valid=queued(1)
        for bad in (queued(2,url="https://other.test/",mode="same-origin"),queued(2,headers={"X":"other"})):
            for pair in ([valid,bad],[bad,valid]):
                with self.subTest(pair=pair):
                    s,log,send,_=self.settle([pair],receive)
                    self.assertEqual(send.call_count,1)
                    self.assertEqual(send.call_args.args[0],SITE+"1")
                    self.assertEqual({row["id"]:row["error"] for row in log},{1:False,2:True})
                    self.assertTrue(all("pair" not in o for o in s.fetch_observations))
        policy=Mock()
        policy.permits_url.return_value=False
        s,log,send,_=self.settle([[valid,queued(2)]],receive,policy=policy)
        send.assert_not_called()
        self.assertEqual(policy.permits_url.call_count,2)
        self.assertTrue(all(row["error"] for row in log))
