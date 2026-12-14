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
        for size in (1024*K+1, 200*K):
            data=padded(size)
            markup=module(data if size>1024*K else data+b"1")+module(CODE,"/last.js")
            def deliver(key,pool,target,*args):
                return stream(gzip.compress(data),"gzip") if target=="/module.js" else stream(CODE)
            plan,obs=self.plan(markup,deliver)
            self.assertEqual(plan,[("m",CODE.decode())])
            self.assertEqual(obs[1]["status"],200)

    def test_full_batch_reuses_earlier_shares_and_keeps_source_order(self):
        data=padded(250*K)
        markup="".join(module(CODE,f"/{i}.js") for i in range(23))+module(data)
        def deliver(key,pool,target,*args):
            return stream(data if target=="/module.js" else CODE,known=True)
        plan,obs=self.plan(markup,deliver)
        self.assertEqual(plan,[("m",CODE.decode())]*23+[("m",data.decode())])
        self.assertEqual([r["id"] for r in obs],list(range(1,25)))

    def test_reverse_completion_order_cannot_change_the_accepted_set(self):
        import time
        large=padded(250*K)
        markup="".join(module(large if i==11 else CODE,f"/{i}.js") for i in range(24))
        outcomes=[]
        for reverse in (False,True):
            def deliver(key,pool,target,*args):
                index=int(target[1:-3])
                time.sleep((index if reverse else 23-index)*0.0002)
                return stream(large if index==11 else CODE,known=True)
            plan,_=self.plan(markup,deliver)
            outcomes.append([len(source) for _,source in plan])
        self.assertEqual(outcomes[0],outcomes[1])
        self.assertEqual(len(outcomes[0]),24)
        self.assertEqual(outcomes[0][11],len(large.decode()))

    def test_earlier_large_candidate_wins_reused_credit_regardless_of_wakeup(self):
        import time
        from assets import _OrderedScriptBudget
        for delay_first,delay_second in ((0.01,0),(0,0.01)):
            budget=_OrderedScriptBudget(3,3*128*K,128*K,time.monotonic()+1)
            shares=[budget.share(i) for i in range(3)]
            outcomes={}
            def borrow(rank,delay):
                time.sleep(delay)
                try:
                    shares[rank].grow(128*K,1024*K,192*K)
                    outcomes[rank]="accepted"
                except ValueError:
                    outcomes[rank]="blocked"
                finally:
                    shares[rank].release(0)
                    shares[rank].accept()
            later=threading.Thread(target=borrow,args=(2,delay_second))
            earlier=threading.Thread(target=borrow,args=(1,delay_first))
            later.start()
            earlier.start()
            shares[0].release(64*K)
            shares[0].accept()
            earlier.join(1)
            later.join(1)
            self.assertFalse(earlier.is_alive() or later.is_alive())
            self.assertEqual(outcomes,{1:"accepted",2:"blocked"})

    def test_timeout_rejection_is_swept_when_earlier_ranks_finish(self):
        import time
        from assets import _OrderedScriptBudget
        budget=_OrderedScriptBudget(3,3*128*K,128*K,time.monotonic()-1)
        shares=[budget.share(i) for i in range(3)]
        with self.assertRaises(TimeoutError):
            shares[2].grow(128*K,1024*K,128*K+1)
        shares[2].reject()
        for share in shares[:2]:
            share.release(128*K)
            share.accept()
        self.assertEqual(budget.prefix,3)
        self.assertEqual(budget.spare,256*K)

    def test_late_758_kib_response_reuses_only_earlier_unused_reservations(self):
        bodies=[padded(90*K) for _ in range(18)]+[padded(758*K)]+[padded(20*K) for _ in range(5)]
        markup="".join(module(body,f"/{i}.js") for i,body in enumerate(bodies))
        def deliver(key,pool,target,*args):
            return stream(bodies[int(target[1:-3])],known=True)
        plan,obs=self.plan(markup,deliver)
        self.assertEqual([row.get("status") for row in obs],[200]*24)
        self.assertLessEqual(sum(len(source.encode()) for _,source in plan),1024*K)
        self.assertLess(sum(map(len,bodies)),3*1024*K)

    def test_waiting_growth_never_starves_a_later_small_script(self):
        release_first=threading.Event()
        first_done=threading.Event()
        later_started=[]
        large=padded(128*K+1)
        markup="".join(module(large if 1<=i<=5 else CODE,f"/{i}.js") for i in range(24))
        def deliver(key,pool,target,*args):
            rank=int(target[1:-3])
            if rank==0:
                try:
                    if not release_first.wait(0.5):
                        raise TimeoutError("later script was starved")
                    return stream(CODE,known=True)
                finally:
                    first_done.set()
            if rank==6:
                later_started.append(not first_done.is_set())
                release_first.set()
            return stream(large if 1<=rank<=5 else CODE,known=True)
        plan,obs=self.plan(markup,deliver)
        self.assertEqual(later_started,[True])
        self.assertEqual(obs[0].get("status"),200)
        self.assertEqual([row.get("status") for row in obs[6:]],[200]*18)
        self.assertIn(("m",CODE.decode()),plan)

    def test_large_scripts_do_not_expand_total_code_allowance(self):
        data=padded(320*K)
        plan,obs=self.plan("".join(module(data,f"/{i}.js") for i in range(4)),lambda *a:stream(data,known=True))
        self.assertEqual(len(plan),3)
        self.assertEqual([r["status"] for r in obs],[200]*4)

    def test_closure_uses_the_same_24_url_batch_and_not_command_slots(self):
        imports="".join(f'import "./d{i}.js";' for i in range(23)).encode()
        markup=(tag(sri(CODE),"/classic-0.js")+tag(sri(CODE),"/classic-1.js")+
                module(imports,"/root.js"))
        def deliver(key,pool,target,*args):
            return stream(imports if target=="/root.js" else CODE,known=True)
        plan,obs=self.plan(markup,deliver)
        self.assertEqual(len(obs),24)
        self.assertEqual([row["id"] for row in obs],list(range(1,25)))
        self.assertEqual(len(plan),3)
        self.assertEqual(plan.module_paths,{3:"/root.js"})
        self.assertEqual([path for path,_ in plan.module_sources],
                         ["/root.js"]+[f"/d{i}.js" for i in range(21)])

    def test_dependency_rounds_keep_one_absolute_deadline(self):
        root=b'import "./a.js";'
        deadlines=[]
        def deliver(key,pool,target,method,body,headers,deadline,fetch_api):
            deadlines.append(deadline)
            return stream(root if target=="/root.js" else CODE,known=True)
        plan,obs=self.plan(module(root,"/root.js"),deliver)
        self.assertEqual([path for path,_ in plan.module_sources],["/root.js","/a.js"])
        self.assertEqual(len(deadlines),2)
        self.assertEqual(deadlines[0],deadlines[1])
        self.assertLessEqual(deadlines[0]-__import__("time").monotonic(),4)

    def overflow(self, roots, slots, *, children=None, slow=None, extra=""):
        import time
        markup = "".join(module(body,path) for path,body in roots.items())+extra
        filler = 24-len(roots)-slots-int(bool(extra))
        markup += "".join(tag(sri(CODE),f"/f{i}.js") for i in range(filler))
        bodies = {**roots,**(children or {})}
        calls = []
        def deliver(key,pool,target,*args):
            calls.append(target)
            if target == slow:
                time.sleep(0.01)
            return stream(bodies.get(target,CODE),known=True)
        plan,obs = self.plan(markup,deliver)
        self.assertEqual(len(obs),24)
        self.assertEqual(len(set(calls)),len(calls))
        self.assertEqual(list(plan.module_paths.values()),list(roots))
        return [path for path,_ in plan.module_sources if path not in roots]

    def test_overflow_fits_shared_dependencies_regardless_of_response_order(self):
        roots = {"/wide.js":b'import "./x"; import "./y"; import "./shared";',
                 "/one.js":b'import "./shared";',
                 "/two.js":b'import "./z"; import "./shared";'}
        for slow in ("/wide.js","/two.js"):
            self.assertEqual(self.overflow(roots,2,slow=slow),["/shared","/z"])

    def test_overflow_exchanges_one_group_for_two_only_on_strict_improvement(self):
        roots = {"/wide.js":b'import "./x"; import "./y";',
                 "/small.js":b'import "./a";'}
        self.assertEqual(self.overflow(roots,2),["/x","/y"])
        roots["/other.js"] = b'import "./b";'
        self.assertEqual(self.overflow(roots,2),["/a","/b"])

    def test_overflow_avoids_wasting_borrowed_source_budget_on_equal_coverage(self):
        roots = {"/wide.js":b'import "./x"; import "./y";',
                 "/one.js":b'import "./a";', "/shared.js":b'import "./x";',
                 "/large.js":b'import "./b";'.ljust(200*1024,b" ")}
        for slow in ("/wide.js","/large.js"):
            self.assertEqual(self.overflow(roots,2,slow=slow),["/a","/b"])
        # Three complete roots take precedence over two, even with borrowed bytes.
        roots["/other.js"]=b'import "./y";'
        self.assertEqual(self.overflow(roots,2),["/x","/y"])

    def test_overflow_counts_shared_groups_and_uses_original_order_for_ties(self):
        roots = {"/one.js":b'import "./x"; import "./y";',
                 "/two.js":b'import "./x"; import "./y";',
                 "/three.js":b'import "./z";'}
        self.assertEqual(self.overflow(roots,2),["/x","/y"])
        self.assertEqual(self.overflow(roots,3),["/x","/y","/z"])
        roots = {"/a.js":b'import "./x"; import "./y";',
                 "/b.js":b'import "./second";',"/c.js":b'import "./third";'}
        self.assertEqual(self.overflow(roots,1),["/second"])

    def test_overflow_does_not_count_unsupported_or_rejected_edges_as_satisfied(self):
        for blocked,extra in [(b'import "bare";',""),
                              (b'import "./bad";',module(b"wrong","/bad"))]:
            roots = {"/a.js":blocked+b'import "./waste";',"/b.js":b'import "./usable";'}
            self.assertEqual(self.overflow(roots,1,extra=extra),["/usable"])

    def test_overflow_counts_transitive_requirements_per_root_in_a_cycle(self):
        roots = {"/one.js":b'import "./a"; import "./b";',"/two.js":b'import "./c";'}
        children = {"/a":b'import "./one.js"; import "./x";',"/b":b'import "./y";',
                    "/c":b'import "./z";'}
        self.assertEqual(self.overflow(roots,4,children=children),["/a","/b","/c","/z"])

    def test_bfs_order_shared_dependency_and_cycle_are_deduplicated(self):
        bodies={
            "/root.js":b'import "./a.js"; import "./b.js";',
            "/a.js":b'import "./shared.js";',
            "/b.js":b'import "./shared.js";',
            "/shared.js":b'import "./root.js";',
        }
        def deliver(key,pool,target,*args):
            return stream(bodies[target],known=True)
        plan,obs=self.plan(module(bodies["/root.js"],"/root.js"),deliver)
        self.assertEqual([path for path,_ in plan.module_sources],list(bodies))
        self.assertEqual(len(obs),4)
        self.assertEqual(len(plan),1)

    def test_dependency_bfs_order_does_not_depend_on_network_completion(self):
        import time
        root=b'import "./a.js"; import "./b.js";'
        bodies={"/root.js":root,"/a.js":b'import "./a-child.js";',
                "/b.js":b'import "./b-child.js";',"/a-child.js":CODE,"/b-child.js":CODE}
        outcomes=[]
        for reverse in (False,True):
            def deliver(key,pool,target,*args):
                if target in ("/a.js","/b.js"):
                    time.sleep(0.01 if (target=="/a.js")==reverse else 0)
                return stream(bodies[target],known=True)
            plan,_=self.plan(module(root,"/root.js"),deliver)
            outcomes.append([path for path,_ in plan.module_sources])
        self.assertEqual(outcomes,[list(bodies),list(bodies)])

    def test_dependency_registry_and_executed_sources_share_one_mib(self):
        root=b'import "./a.js"; import "./b.js";'
        large=padded(600*K)
        def deliver(key,pool,target,*args):
            return stream(root if target=="/root.js" else large,known=True)
        plan,obs=self.plan(module(root,"/root.js"),deliver)
        self.assertEqual([path for path,_ in plan.module_sources],["/root.js","/a.js"])
        self.assertLessEqual(sum(len(source.encode()) for _,source in plan)+
                             sum(len(source.encode()) for path,source in plan.module_sources
                                 if path not in plan.module_paths.values()),1024*K)
        self.assertEqual(len(obs),3)

    def test_dependency_growth_spends_the_original_three_mib_budget(self):
        root="".join(f'import "./d{i}.js";' for i in range(4)).encode()
        large=padded(800*K)
        def deliver(key,pool,target,*args):
            return stream(root if target=="/root.js" else large,known=True)
        plan,obs=self.plan(module(root,"/root.js"),deliver)
        self.assertEqual(len(obs),5)
        self.assertEqual([row.get("status") for row in obs],[200,200,200,200,None])
        self.assertEqual([path for path,_ in plan.module_sources],["/root.js","/d0.js"])

    def test_dependency_file_limit_rejects_oversize_without_blocking_next(self):
        root=b'import "./huge.js"; import "./small.js";'
        huge=padded(1024*K+1)
        def deliver(key,pool,target,*args):
            return stream(root if target=="/root.js" else huge if target=="/huge.js" else CODE,known=True)
        plan,obs=self.plan(module(root,"/root.js"),deliver)
        self.assertEqual([row.get("status") for row in obs],[200,None,200])
        self.assertEqual([path for path,_ in plan.module_sources],["/root.js","/small.js"])

    def test_module_parse_failure_does_not_start_a_dependency_round(self):
        broken=b'import {'
        plan,obs=self.plan(module(broken,"/root.js"),lambda *a:stream(broken,known=True))
        self.assertEqual(plan,[('m',broken.decode())])
        self.assertEqual(plan.module_sources,[("/root.js",broken.decode())])
        self.assertEqual(len(obs),1)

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

    def test_ordered_growth_and_decoding_cannot_cross_the_shared_deadline(self):
        import time
        import zlib
        from assets import _OrderedScriptBudget, _ScriptBudget, JS_MEDIA
        from transport import fetch, origin
        expired=_OrderedScriptBudget(1,384*K,128*K,time.monotonic()-1)
        with self.assertRaises(TimeoutError):
            expired.share(0).grow(128*K,384*K,128*K+1)

        encoded=gzip.compress(padded(180*K))
        real_decompressobj=zlib.decompressobj
        class SlowDecoder:
            def __init__(self,*args):
                self.inner=real_decompressobj(*args)
            def decompress(self,*args):
                time.sleep(0.03)
                return self.inner.decompress(*args)
            def __getattr__(self,name):
                return getattr(self.inner,name)
        with patch("transport._exchange",return_value=stream(encoded,"gzip",known=True)), \
                patch("transport.zlib.decompressobj",SlowDecoder),self.assertRaises(TimeoutError):
            fetch(SITE,"compatible",media_types=JS_MEDIA,within=origin(SITE),
                  deadline=time.monotonic()+0.01,max_bytes=128*K,_batch=object(),raw_body=True,
                  _budget=_ScriptBudget(256*K),_ceiling=384*K)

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
            self.assertEqual(result.resource_bytes,max(len(data),len(encoded)))
            self.assertEqual(budget.spare,384*K-max(len(data),len(encoded)))
        budget=_ScriptBudget(256*K)
        res=stream(padded(384*K),known=True)
        res[1].read1.side_effect=TimeoutError()
        with patch("transport._exchange",return_value=res),self.assertRaises(TimeoutError):
            fetch(SITE,"compatible",media_types=JS_MEDIA,within=origin(SITE),max_bytes=128*K,
                  _batch=object(),raw_body=True,_budget=budget,_ceiling=384*K)
        self.assertEqual(budget.spare,0)

    def test_shared_url_keeps_each_tags_encoded_and_decoded_ceiling(self):
        from assets import assets, JS_MEDIA
        data=padded(128*K)
        reply=Reply(data,SITE+"shared.js","text/javascript","","","",resource_bytes=128*K+1)
        with patch("assets.context",return_value=object()),patch("assets.fetch",return_value=reply):
            found=assets([(1,"/shared.js"),(2,"/shared.js")],SITE,SITE,"compatible",None,
                         media=JS_MEDIA,count=24,size=128*K,raw_keys=(1,2),
                         key_ceilings={1:128*K,2:1024*K})
        self.assertEqual(found,{2:data})

    def test_full_batch_never_accepts_beyond_encoded_or_decoded_budget(self):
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
        # Twelve transfers succeed, but the independent 1 MiB source limit
        # still admits only eight 128 KiB modules for execution.
        self.assertEqual(len(plan),8)
        self.assertEqual([r["id"] for r in obs if r.get("status")==200],list(range(1,25,2)))

    def test_unframed_oversize_probe_is_one_unaccepted_byte_per_response(self):
        data=padded(128*K+1)
        html="".join(module(data,f"/{i}.js") for i in range(24))
        read_bytes=0
        def deliver(*args):
            record=stream(data)
            read=record[1].read1.side_effect
            def counted(size):
                nonlocal read_bytes
                part=read(size)
                read_bytes += len(part)
                return part
            record[1].read1.side_effect=counted
            return record
        plan,obs=self.plan(html,deliver)
        self.assertEqual(plan,[])
        self.assertFalse(any("status" in row for row in obs))
        self.assertEqual(read_bytes,24*(128*K+1))

    def test_exact_unknown_length_batch_needs_no_payload_byte_for_eof(self):
        data=padded(128*K)
        html="".join(module(data,f"/{i}.js") for i in range(24))
        for encoding,body in (("identity",data),("gzip",gzip.compress(data))):
            with self.subTest(encoding=encoding):
                plan,obs=self.plan(html,lambda *a:stream(body,encoding))
                self.assertEqual(len(plan),8)
                self.assertEqual([row.get("status") for row in obs],[200]*24)
