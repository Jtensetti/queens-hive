"""One-shot timers run only when the document host already checks for work."""
import json
import time
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from transport import Reply

SITE = "https://library.test/"

CHECKPOINT = """
    const log=[];
    function first() {
        log.push("first");
        Promise.resolve().then(()=>log.push("one")).then(()=>log.push("two")).then(()=>{
            log.push("three");
            cancel(last);
            document.title=log.join(",");
        });
    }
    queue(first);
    queue(()=>{log.push("second");document.title=log.join(",")});
    const last=queue(()=>{log.push("cancelled");document.title=log.join(",")});
"""


class Timeouts(unittest.TestCase):
    def page(self, script, *, response=None, connect="'self'"):
        policy = "script-src 'nonce-c2FmZQ==';connect-src "+connect
        source = f'<title>Before</title><button>Stop</button><script nonce="c2FmZQ==">{script}</script>'
        replies = [Reply(source,SITE,"text/html","","","",True,(policy,))]
        if response is not None:
            replies.append(response)
        with patch("browser.fetch",side_effect=replies) as network:
            session = Session(SITE,"compatible",ENGINE)
        self.addCleanup(session.close)
        self.assertEqual(network.call_count,len(replies))
        if response:
            self.assertEqual(network.call_args.args[0],response.address)
        self.assertEqual(session.status,"active")
        return session

    def test_ready_order_arguments_and_cancellation(self):
        page = self.page("""
            const log=[];
            const gone=setTimeout(()=>log.push("wrong"));
            clearTimeout(String(gone)); clearTimeout(gone);
            addEventListener("load",()=>log.push("load"));
            const handle=window.setTimeout(function(a,b){
                if (this===window) log.push(a+b);
                setTimeout(()=>document.title=log.join(","));
                Promise.resolve().then(()=>{log.push("promise");clearTimeout(skip)});
            },-1,"a","b");
            const skip=setTimeout(()=>log.push("wrong"),0);
            setTimeout(()=>log.push("next"),"0");
            if (Number.isInteger(handle) && handle>0 && handle!==gone) log.push("set");
        """).render()
        self.assertEqual(page["title"],"set,load,ab,promise,next")
        self.assertEqual(page["scriptErrors"],0)

    def test_microtasks_drain_between_callbacks_even_when_chained(self):
        for enqueue,clear in [("setTimeout","clearTimeout"),("requestAnimationFrame","cancelAnimationFrame")]:
            with self.subTest(enqueue=enqueue):
                page=self.page(f"const queue={enqueue},cancel={clear};"+CHECKPOINT).render()
                self.assertEqual(page["scriptErrors"],0)
                self.assertEqual(page["title"],"first,one,two,three,second")

    def test_all_permitted_callbacks_fit_in_one_bounded_checkpoint(self):
        session=self.page("""
            let count=0,ticks=0;
            function next(){
                if (++count<=128) requestAnimationFrame(next);
                document.title=count+"/"+ticks;
            }
            for(let i=0;i<32;i++)setTimeout(()=>ticks++);
            for(let i=0;i<128;i++)requestAnimationFrame(next);
        """)
        self.assertEqual(session.render()["title"],"256/32")

    def test_future_timers_wait_for_real_time_and_next_turn(self):
        session = self.page("""
            const start=Date.now(), now=Date.now;
            setTimeout(()=>document.title="too early",60000);
            setTimeout(()=>document.title=now()-start>=120 ? "due" : "too early",120);
            setTimeout(()=>document.title="now",0);
            Date.now=()=>start+120000;
        """)
        before = session.render()["title"]
        self.assertEqual(before,"now")
        time.sleep(0.15)
        self.assertEqual(session.render()["title"],"now")
        self.assertEqual(session.resize(520)["title"],"due")
        self.assertEqual(session.resize(560)["title"],"due")

    def test_repeating_chains_cannot_reset_frame_or_callback_budgets(self):
        session = self.page("""
            let count=0,frames=0,id;
            function draw(){ frames++; requestAnimationFrame(draw); show(); }
            function loop(){ count++; id=setTimeout(loop,0); show(); }
            function show(){ document.title=count+"/"+frames; }
            id=setTimeout(loop,0);
            requestAnimationFrame(draw);
            document.querySelector("button").onclick=()=>clearTimeout(id);
        """)
        page=session.render()
        self.assertEqual(page["title"],"32/2")
        self.assertEqual(session.resize(640)["title"],"64/4")
        button,=[r for r in page["runs"] if r["data"]=="Stop"]
        self.assertEqual(session.click(button["target"])["title"],"64/6")

    def test_strings_denied_exceptions_private_and_capacity_reused(self):
        page=self.page("""
            let count=0,ids=[];
            for(const callback of [null,1,"document.title='unsafe'",{}]) {
                try {setTimeout(callback)} catch(e){if(e instanceof TypeError)count++}
            }
            setTimeout(()=>{throw Error("private diagnostic")});
            for(let i=0;i<127;i++) ids.push(setTimeout(()=>{},60000));
            try {setTimeout(()=>{})} catch(e){if(e.name==="QuotaExceededError")count++}
            clearTimeout(ids[12]);
            setTimeout(()=>{
                try { Function("return 1")(); }
                catch(e){ if(e instanceof EvalError) document.title="locked "+count; }
            });
        """).render()
        self.assertEqual(page["title"],"locked 5")
        self.assertEqual(page["scriptErrors"],1)
        self.assertNotIn("private diagnostic",json.dumps(page))

    def test_frame_timer_and_fetch_share_host_checks(self):
        script="""
            requestAnimationFrame(()=>setTimeout(async()=>{
                try {
                    const reply=await fetch("/find");
                    const text=await reply.text();
                    setTimeout(()=>{document.title=text;});
                } catch(e) { document.title="Denied"; }
            },0));
        """
        reply=Reply("Books",SITE+"find","text/plain","","","")
        session=self.page(script,response=reply)
        self.assertEqual(session.fetch_count,1)
        self.assertEqual(session.render()["title"],"Books")
        for code,connect in ((script,"'none'"),(script.replace("/find","https://elsewhere.test/"),"'self'")):
            denied=self.page(code,connect=connect)
            self.assertEqual(denied.fetch_count,1)
            self.assertEqual(denied.render()["title"],"Denied")

    def test_fetch_checkpoint_does_not_refill_timer_budget(self):
        session=self.page("""
            let count=0;
            function tick(){
                if (++count===1) fetch("/find");
                document.title="tick "+count;
                setTimeout(tick);
            }
            setTimeout(tick);
        """,response=Reply("Books",SITE+"find","text/plain","","",""))
        self.assertEqual(session.render()["title"],"tick 32")
        self.assertEqual(session.fetch_count,1)
