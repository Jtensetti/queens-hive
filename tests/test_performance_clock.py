"""Document timing must not inherit page clocks or affect host budgets."""
import json
import time
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from script import Realm
from transport import Reply

SITE = "https://library.test/"
PROBE = """
const p = window.performance;
const t = p.now();
const checks = [
    p === performance, p instanceof Performance, p instanceof EventTarget,
    Object.prototype.toString.call(p) === "[object Performance]",
    Number.isFinite(t) && t >= 0, Number.isFinite(p.timeOrigin) && p.timeOrigin > 0,
    p.now() >= t, p.toJSON().timeOrigin === p.timeOrigin,
    !Object.getOwnPropertyDescriptor(Performance.prototype,"timeOrigin").set,
    p.now.length === 0, Performance.length === 0,
];
for (const run of [()=>new Performance(), ()=>p.now.call({}), ()=>p.toJSON.call({}),
                   ()=>Object.getOwnPropertyDescriptor(Performance.prototype,"timeOrigin").get.call({})]) {
    try { run(); checks.push(false); } catch (e) { checks.push(e instanceof TypeError); }
}
document.title=JSON.stringify(checks);
"""


class PerformanceClock(unittest.TestCase):
    def page(self, script, restricted=False, delay=0):
        source = f'<title>Start</title><script nonce="c2FmZQ==">{script}</script>'
        headers = ("script-src 'nonce-c2FmZQ=='",) if restricted else ()
        def fetch(*args, **kwargs):
            if delay:
                time.sleep(delay)
            return Reply(source,SITE,"text/html","","","",restricted,headers)
        with patch("browser.fetch",side_effect=fetch):
            page = Session(SITE,"strict",ENGINE)
        self.addCleanup(page.close)
        self.assertEqual(page.status,"active")
        self.assertEqual(page.realm.errors,0)
        return page

    def test_interface_in_both_profiles(self):
        for restricted in (True,False):
            with self.subTest(restricted=restricted):
                page = self.page(PROBE,restricted)
                self.assertEqual(json.loads(page.render()["title"]),[True]*15)

    def test_navigation_includes_initial_fetch_and_counts_waiting_time(self):
        start = time.time_ns()//1000000
        page = self.page("""
            const origin=performance.timeOrigin;
            const first=performance.now();
            document.title=JSON.stringify([origin,first]);
            window.addEventListener("resize",()=>{
                document.title=JSON.stringify([performance.timeOrigin,performance.now()]);
            });
        """,delay=0.035)
        origin, first = json.loads(page.render()["title"])
        self.assertTrue(start <= origin <= time.time_ns()//1000000)
        self.assertGreaterEqual(first,34)
        self.assertIsInstance(first,int)
        time.sleep(0.035)
        later, elapsed = json.loads(page.resize(520)["title"])
        self.assertEqual(later,origin)
        self.assertGreaterEqual(elapsed,first+34)

    def test_legacy_navigation_timing_has_bounded_real_phases(self):
        page = self.page("""
            const timing=performance.timing, initial=[
                timing instanceof PerformanceTiming,
                Object.prototype.toString.call(timing)==="[object PerformanceTiming]",
                timing.navigationStart===performance.timeOrigin,
                Number.isInteger(timing.responseStart) && timing.responseStart>=timing.navigationStart,
                Number.isInteger(timing.responseEnd) && timing.responseEnd>=timing.responseStart,
                timing.domLoading>=timing.responseEnd,
                timing.domInteractive===0 && timing.domComplete===0 && timing.loadEventEnd===0,
                PerformanceTiming.length===0
            ];
            // This is the general legacy access pattern used by early page
            // bootstrap code. It must not fail before the page can construct UI.
            const start=window.performance ? window.performance.timing.responseStart : null;
            setTimeout(()=>{
                const values=timing.toJSON();
                const ordered=values.domLoading<=values.domInteractive &&
                    values.domInteractive<=values.domContentLoadedEventStart &&
                    values.domContentLoadedEventStart<=values.domContentLoadedEventEnd &&
                    values.domContentLoadedEventEnd<=values.domComplete &&
                    values.domComplete<=values.loadEventStart &&
                    values.loadEventStart<=values.loadEventEnd;
                let illegal=0;
                for (const run of [()=>new PerformanceTiming(),()=>timing.toJSON.call({}),
                    ()=>Object.getOwnPropertyDescriptor(PerformanceTiming.prototype,"responseStart").get.call({})]) {
                    try { run(); } catch(e) { illegal+=e instanceof TypeError; }
                }
                document.title=JSON.stringify([...initial,start===timing.responseStart,ordered,illegal===3]);
            },0);
        """,delay=0.035)
        self.assertEqual(json.loads(page.render()["title"]),[True]*11)

    def test_first_script_counts_time_spent_transferring_the_tree(self):
        exchange = Realm.exchange
        def delayed_exchange(realm, value, kind):
            if isinstance(value, dict) and value.get("op") == "init":
                time.sleep(0.035)
            return exchange(realm, value, kind)
        with patch.object(Realm, "exchange", delayed_exchange):
            page = self.page("document.title=String(performance.now());")
        self.assertGreaterEqual(int(page.render()["title"]),34)

    def test_page_replacements_do_not_drive_timers_or_frame_timestamps(self):
        page = self.page("""
            const original=performance, before=original.now();
            const read=original.now.bind(original), epoch=original.timeOrigin;
            Date.now=()=>0;
            window.performance={now:()=>1e12};
            setTimeout(()=>document.title="too early",60000);
            original.now=()=>1e12;
            requestAnimationFrame(first=>requestAnimationFrame(second=>{
                document.title=JSON.stringify([
                    performance!==original, first>=before, second>first, read()>=second,
                    second<1e12, original.timeOrigin===epoch, !("__qhClock" in globalThis)
                ]);
            }));
        """,True)
        self.assertEqual(json.loads(page.render()["title"]),[True]*7)
