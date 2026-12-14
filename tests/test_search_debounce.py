"""Short one-shot timers started by an explicit search edit."""
from contextlib import closing
import unittest
from unittest.mock import Mock, patch

from test_page import ENGINE
from browser import Session
from transport import Reply

SITE = "https://library.test/"


class DebouncedSearch(unittest.TestCase):
    def commit(self, script, *replies, connect="'self'"):
        policy = "script-src 'nonce-c2FmZQ==';connect-src " + connect
        markup = """<title>Initial</title><input type=search><main></main>
            <script nonce="c2FmZQ==">
            const field=document.querySelector("input");
            """ + script + "</script>"
        document = Reply(markup, SITE, "text/html", "", "", "", True, (policy,))
        with patch("browser.fetch", side_effect=[document, *replies]) as network, \
                closing(Session(SITE, "compatible", ENGINE)) as session:
            target, = session.render()["controls"]
            result = session.commit_search(int(target), "books")
            self.assertEqual(result["javascript"], "active")
            self.assertEqual(result["scriptErrors"], 0)
            self.assertEqual([call.args[0] for call in network.call_args_list],
                             [SITE] + [reply.address for reply in replies])
            return result, network

    def test_change_replaces_pending_input_and_fetches_once_when_due(self):
        page, _ = self.commit("""
            const now=Date.now;
            let id;
            function queue(e){
                clearTimeout(id);
                const start=now(), q=field.value;
                id=setTimeout(async()=>{
                    if(now()-start < 200) throw Error("early");
                    const link=document.createElement("a");
                    link.textContent=await (await fetch("/"+e.type+"?q="+q)).text();
                    link.href="/book";
                    document.querySelector("main").replaceChildren(link);
                    history.replaceState({},"","?q="+q);
                },200);
            }
            field.addEventListener("input",queue);
            field.addEventListener("change",queue);
        """, Reply("Books", SITE+"change?q=books", "text/plain", "", "", ""))
        self.assertEqual(page["address"], SITE+"?q=books")
        self.assertTrue(any(r["data"]=="Books" and r["href"]==SITE+"book" for r in page["runs"]))

    def test_delayed_fetch_respects_document_policy(self):
        page, _ = self.commit("""
            field.addEventListener("input",()=>setTimeout(()=>{
                fetch("/find").then(()=>document.title="sent",()=>document.title="blocked");
            },30));
        """, connect="'none'")
        self.assertEqual(page["title"], "blocked")

    def test_short_timers_do_not_count_a_partial_millisecond_as_elapsed(self):
        source = """<title>none</title><input type=search><script>
            const field=document.querySelector("input"), now=Date.now;
            field.addEventListener("change",()=>{
                const start=now(), q=field.value;
                setTimeout(()=>document.title=q+" "+(now()-start),8);
            });
        </script>"""
        reply = Reply(source,SITE,"text/html","","","")
        with patch("browser.fetch",return_value=reply), closing(Session(SITE,"compatible",ENGINE)) as session:
            target, = session.render()["controls"]
            for index in range(12):
                query = f"books{index}"
                row = session.commit_search(int(target),query)
                term,elapsed = row["title"].split()
                self.assertEqual(term,query)
                self.assertGreaterEqual(int(elapsed),8)

    def test_idle_canceled_long_and_preexisting_timers_do_not_delay_search(self):
        with patch("browser.sleep") as pause:
            page, _ = self.commit("""
                setTimeout(()=>{},250);
                field.addEventListener("input",()=>{
                    clearTimeout(setTimeout(()=>{},100));
                    setTimeout(()=>document.title="late",60000);
                    document.title="done";
                });
            """)
            pause.assert_not_called()
        self.assertEqual(page["title"], "done")

    def test_timer_and_network_limits_are_shared_with_the_original_turn(self):
        page, network = self.commit("""
            let count=0;
            function tick(){
                document.title="tick "+(++count);
                setTimeout(tick);
            }
            field.addEventListener("input",()=>{
                for(let i=0;i<5;i++) setTimeout(()=>{});
                fetch("/first");
                setTimeout(()=>{fetch("/second"); tick()},40);
            });
        """, Reply("1", SITE+"first", "text/plain", "", "", ""),
             Reply("2", SITE+"second", "text/plain", "", "", ""))
        first, second = network.call_args_list[1:]
        self.assertEqual(first.kwargs["deadline"], second.kwargs["deadline"])
        self.assertEqual(page["title"], "tick 27")

    def test_host_bounds_repeated_or_malformed_timer_hints(self):
        for hint, waits, count in [(0, [], 4), (180, [.18], 2), (True, [], 1),
                                  (-1, [], 1), (12.5, [], 1), (10**100, [], 1)]:
            with self.subTest(hint=hint):
                session = Session.__new__(Session)
                session.realm = Mock()
                session.realm.command.side_effect = iter(
                    [{"requests":[],"frames":[]},hint]*5)
                slept = []
                with patch("browser.monotonic", side_effect=lambda: sum(slept)), \
                        patch("browser.sleep", side_effect=slept.append):
                    session.settle_fetches(wait_search=True)
                self.assertEqual(slept, waits)
                hints = [c for c in session.realm.command.call_args_list if c.args[0]["op"]=="searchDelay"]
                self.assertEqual(len(hints), count)
