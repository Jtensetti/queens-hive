"""User Timing in the isolated page, including named spans and bounded storage."""
import json
import unittest

import test_performance_clock

# The same probe also runs unmodified in a fresh reference browser document.
PROBE = """
const p=performance, detail={data:[7]};
const first=p.mark("load",{startTime:3,detail});
const finish=p.mark("finish",{startTime:15});
p.mark("load",{startTime:7});
const span=p.measure("load","load","finish");
const tick=p.measure("tick",{start:1.5,duration:2,detail});
const back=p.measure("back",{end:"finish",duration:5});
const detached=new PerformanceMark("detached",{startTime:42});
detail.data[0]=99;
const entries=p.getEntries().filter(e=>e.entryType==="mark" || e.entryType==="measure");
const checks=[
    PerformanceEntry.length===0 && PerformanceMark.length===1 && PerformanceMeasure.length===0,
    first instanceof PerformanceMark && first instanceof PerformanceEntry,
    span instanceof PerformanceMeasure && span instanceof PerformanceEntry,
    first.toJSON().entryType==="mark" && first.duration===0 && first.name==="load",
    span.toJSON().startTime===7 && span.duration===8 && span.entryType==="measure",
    tick.startTime===1.5 && tick.duration===2 && back.startTime===10 && back.duration===5,
    first.detail.data[0]===7 && tick.detail.data[0]===7 && finish.detail===null,
    detached.startTime===42 && !p.getEntriesByName("detached").length,
    entries.map(e=>e.startTime).join(",")==="1.5,3,7,7,10,15",
    p.getEntriesByType("mark").map(e=>e.startTime).join(",")==="3,7,15",
    p.getEntriesByName("load").length===3 && p.getEntriesByName("load","measure")[0]===span,
    p.measure("from-origin",{end:"finish"}).duration===15,
    p.measure("reverse",{start:9,end:7}).duration===-2
];
p.clearMarks("load");
checks.push(entries.length===6, p.getEntriesByName("load").length===1,
    p.getEntriesByType("mark").length===1);
p.clearMeasures("tick");
checks.push(!p.getEntriesByName("tick").length,p.getEntriesByType("measure").length===4);
p.clearMeasures();
checks.push(!p.getEntriesByType("measure").length && p.getEntriesByType("mark").length===1);
p.clearMarks();
for (const [run,error] of [
    [()=>p.measure("x","load"),"SyntaxError"],
    [()=>p.measure("x",{end:"finish"}),"SyntaxError"],
    [()=>p.mark("navigationStart"),"SyntaxError"],
    [()=>p.mark("x",{startTime:-1}),"TypeError"],
    [()=>p.mark("x",{startTime:NaN}),"TypeError"],
    [()=>p.mark("x",{detail:()=>1}),"DataCloneError"],
    [()=>p.measure("x",{start:1,end:2,duration:3}),"TypeError"],
    [()=>p.measure("x",{duration:3}),"TypeError"],
    [()=>p.measure("x",{start:1},"finish"),"TypeError"],
    [()=>p.getEntries.call({}),"TypeError"],
    [()=>Object.getOwnPropertyDescriptor(PerformanceMark.prototype,"detail").get.call(span),"TypeError"],
    [()=>Object.getOwnPropertyDescriptor(PerformanceMeasure.prototype,"detail").get.call(first),"TypeError"],
    [()=>new PerformanceEntry(),"TypeError"],
    [()=>new PerformanceMeasure(),"TypeError"]
]) {
    try { run(); checks.push(false); } catch(e) { checks.push(e.name===error); }
}
checks.push(!p.getEntriesByType("mark").length && !p.getEntriesByType("measure").length);
document.title=JSON.stringify(checks);
"""


class UserTiming(unittest.TestCase):
    page = test_performance_clock.PerformanceClock.page

    def test_marks_measures_queries_and_errors(self):
        for restricted in (False, True):
            with self.subTest(restricted=restricted):
                page = self.page(PROBE,restricted)
                self.assertEqual(json.loads(page.render()["title"]),[True]*34)

    def test_automatic_timestamps_use_private_clock(self):
        page = self.page("""
            const p=performance, read=p.now.bind(p), before=read();
            p.now=()=>1e12;
            Date.now=()=>0;
            const mark=p.mark("a"), start=mark.startTime;
            Object.defineProperty(mark,"startTime",{value:1e12});
            requestAnimationFrame(frame=>{
                const span=p.measure("span","a"), end=span.startTime+span.duration;
                document.title=JSON.stringify([start>=before,start<=frame,span.startTime===start,
                    end>=frame,end<=read(),end<1e12,p.measure("all").startTime===0]);
            });
        """,True)
        self.assertEqual(json.loads(page.render()["title"]),[True]*7)

    def test_quota_failure_is_atomic_and_clearing_releases_space(self):
        page = self.page("""
            const p=performance, checks=[], label="a".repeat(8192);
            for (let i=0; i<128; ++i) p.mark(label);
            try { p.mark("extra"); } catch(e) { checks.push(e.name==="QuotaExceededError"); }
            checks.push(p.getEntriesByName(label).length===128,!p.getEntriesByName("extra").length);
            p.clearMarks(label);
            const detail={};
            detail.self=detail;
            const mark=p.mark("again",{detail});
            checks.push(mark.detail.self===mark.detail,mark.detail!==detail,p.getEntries().length===1);
            document.title=JSON.stringify(checks);
        """)
        self.assertEqual(json.loads(page.render()["title"]),[True]*6)
