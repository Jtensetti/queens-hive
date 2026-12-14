"""One group of verified responses, fixed deadline and bounded memory."""
from contextlib import closing
import gzip
import io
import threading
import unittest
from unittest.mock import patch
from test_page import Document, ENGINE
from test_script_integrity import SITE, CODE, tag, sri, response
from browser import Session
from csp import NoncePolicy
from script import scripts
from transport import Reply

K = 1024
POLICY = "script-src 'self'; connect-src 'none'"


def module(data, path="/module.js"):
    return tag(sri(data),path,'type="module"')


def padded(n):
    return CODE.ljust(n,b" ")


def stream(body, encoding="identity", *, known=False):
    record = response(body,encoding)
    res = record[1]
    chunks=io.BytesIO(body)
    def read(n):
        part=chunks.read(n)
        if known:
            res.length-=len(part)
        return part
    if known:
        res.length=len(body)
    res.read1.side_effect=read
    return record


class ModuleBudget(unittest.TestCase):
    def plan(self, markup, deliver):
        tree=Document(SITE)
        tree.feed(markup)
        tree.close()
        policy=NoncePolicy.from_headers([POLICY],tree)
        observed=[]
        with patch("assets.context",return_value=object()),patch("transport._exchange",side_effect=deliver):
            sources,_=scripts(tree,SITE,"compatible",None,policy=policy,observations=observed)
        return sources,observed

    def test_large_verified_result_module_runs_without_inline_or_network(self):
        data=padded(251424)
        markup="<p>Stängt</p>"+module(data)+'<script>document.title="Wrong"</script>'
        page=Reply(markup,SITE,"text/html","","","",True,(POLICY,))
        with patch("browser.fetch",return_value=page) as navigate,patch("assets.context",return_value=object()), \
                patch("transport._exchange",return_value=stream(data,known=True)), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            frame=session.render()
            self.assertEqual(frame["javascript"],"active")
            self.assertEqual(frame["scriptErrors"],0)
            self.assertEqual([r["data"] for r in frame["runs"] if r["kind"]=="text"],["Öppet"])
            self.assertNotEqual(frame["title"],"Wrong")
            self.assertEqual(session.fetch_count,0)
            navigate.assert_called_once()

    def test_unknown_length_compression_hash_and_classic_sharing_url(self):
        data=padded(251424)
        markup=module(data)+tag(sri(data),"/module.js")+module(data+b"!")
        for encoding,body in [("identity",data),("gzip",gzip.compress(data))]:
            with self.subTest(encoding=encoding):
                plan,obs=self.plan(markup,lambda *a:stream(body,encoding))
                self.assertEqual(plan,[("m",data.decode())])
                self.assertEqual(len(obs),1)
                self.assertEqual(obs[0]["status"],200)
        for raw in (data+b"-",gzip.compress(data)[:-2]):
            self.assertEqual(self.plan(module(data),lambda *a:stream(raw,"gzip" if raw.startswith(b"\x1f") else "identity"))[0],[])

    def test_oversized_module_and_bad_sri_do_not_stop_later_source(self):
        for size in (384*K+1, 200*K):
            data=padded(size)
            markup=module(data if size>384*K else data+b"1")+module(CODE,"/last.js")
            def deliver(key,pool,target,*args):
                return stream(gzip.compress(data),"gzip") if target=="/module.js" else stream(CODE)
            plan,obs=self.plan(markup,deliver)
            self.assertEqual(plan,[("m",CODE.decode())])
            self.assertEqual(obs[1]["status"],200)

    def test_full_batch_reclaims_small_scripts_and_keeps_source_order(self):
        data=padded(250*K)
        markup="".join(module(CODE,f"/{i}.js") for i in range(23))+module(data)
        def deliver(key,pool,target,*args):
            return stream(data if target=="/module.js" else CODE,known=True)
        plan,obs=self.plan(markup,deliver)
        self.assertEqual(plan,[("m",CODE.decode())]*23+[("m",data.decode())])
        self.assertEqual([r["id"] for r in obs],list(range(1,25)))

    def test_large_scripts_do_not_expand_total_code_allowance(self):
        data=padded(320*K)
        plan,obs=self.plan("".join(module(data,f"/{i}.js") for i in range(4)),lambda *a:stream(data,known=True))
        self.assertEqual(len(plan),3)
        self.assertEqual([r["status"] for r in obs],[200]*4)

    def test_only_one_parallel_consumer_can_spend_the_remaining_share(self):
        from assets import _ScriptBudget
        from concurrent.futures import ThreadPoolExecutor
        budget=_ScriptBudget(256*K)
        barrier=threading.Barrier(6)
        def borrow():
            barrier.wait(timeout=2)
            try:
                return budget.grow(128*K,384*K,384*K)
            except ValueError:
                return 0
        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs=[pool.submit(borrow) for _ in range(6)]
            self.assertEqual(sorted(job.result() for job in jobs),[0]*5+[384*K])
        self.assertEqual(budget.spare,0)

    def test_encoded_and_decoded_costs_and_partial_failures(self):
        import os
        from assets import _ScriptBudget, JS_MEDIA
        from transport import fetch, origin
        for data in [os.urandom(180*K),padded(384*K)]:
            encoded=gzip.compress(data)
            budget=_ScriptBudget(256*K)
            with patch("transport._exchange",return_value=stream(encoded,"gzip",known=True)):
                result=fetch(SITE,"compatible",media_types=JS_MEDIA,within=origin(SITE),
                             max_bytes=128*K,_batch=object(),raw_body=True,_budget=budget,_ceiling=384*K)
            self.assertEqual(result.body,data)
            self.assertEqual(budget.spare,384*K-max(len(data),len(encoded)))
        budget=_ScriptBudget(256*K)
        res=stream(padded(384*K),known=True)
        res[1].read1.side_effect=TimeoutError()
        with patch("transport._exchange",return_value=res),self.assertRaises(TimeoutError):
            fetch(SITE,"compatible",media_types=JS_MEDIA,within=origin(SITE),max_bytes=128*K,
                  _batch=object(),raw_body=True,_budget=budget,_ceiling=384*K)
        self.assertEqual(budget.spare,0)

    def test_full_batch_never_exceeds_encoded_or_decoded_budget(self):
        # Reserve all 24 shares. Half the body streams ask for more. No
        # response can give back a byte. A failed transfer never pays twice.
        big=padded(128*K+1)
        small=padded(128*K)
        html="".join(module(big if i%2 else small,f"/{i}.js") for i in range(24))
        def deliver(key,pool,target,*args):
            if int(target[1:-3])%2:
                return stream(gzip.compress(big),"gzip")
            return stream(small,known=True)
        plan,obs=self.plan(html,deliver)
        self.assertEqual(len(plan),8)
        self.assertEqual([r["id"] for r in obs if r.get("status")==200],list(range(1,25,2)))
