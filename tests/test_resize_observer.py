"""Box notifications in a live, network-free document."""
import json
import unittest

from test_geometry import SITE, page
from test_page import Document


HTML = """<!doctype html><html><head><title>[]</title>
<style>html,body{margin:0}#a{width:50%;height:20px;padding:3px 4px;border:2px solid}
#b{width:10px;height:7px}</style></head>
<body><div id="a"></div><div id="b"></div></body></html>"""
SETUP = """
const a=document.getElementById('a'),b=document.getElementById('b'),log=[];
function write(data) { log.push(data); document.title=JSON.stringify(log); }
"""
WATCH = SETUP + """
const obs=new ResizeObserver(function(rows,self){
    write([this===obs,self===obs,rows.map(e=>{
        const c=e.contentBoxSize[0],r=e.contentRect,f=e.borderBoxSize[0];
        return [e.target.id,r.x,r.y,r.width,r.height,c.inlineSize,c.blockSize,
                f.inlineSize,f.blockSize,Object.isFrozen(e.contentBoxSize),
                e instanceof ResizeObserverEntry,c instanceof ResizeObserverSize];
    })]);
});
obs.observe(a);
obs.observe(b,{box:'border-box'});
requestAnimationFrame(()=>write('frame'));
"""
STEPS = [
    ("", ["frame",[True,True,[
        ["a",4,3,400,20,400,20,412,30,True,True,True],
        ["b",0,0,10,7,10,7,10,7,True,True,True]]]]),
    ("a.style.padding='6px'; b.style.padding='3px'", [
        [True,True,[["b",3,3,10,7,10,7,16,13,True,True,True]]]]),
    ("a.style.width='140px'; a.style.width='120px'; obs.unobserve(b); b.remove()", [
        [True,True,[["a",6,6,120,20,120,20,136,36,True,True,True]]]]),
    ("a.style.display='none'", [
        [True,True,[["a",0,0,0,0,0,0,0,0,True,True,True]]]]),
    ("obs.disconnect(); a.style.display='block'", []),
]


def read(realm,errors=0):
    requests=realm.command({"op":"requests"})
    snap=realm.command({"op":"snapshot"})
    if snap["listenerErrors"]!=errors:
        raise AssertionError(f"Expected {errors} listener errors, got {snap['listenerErrors']}")
    title="".join(Document.from_snapshot(SITE,snap).titles)
    return json.loads(title),requests


class ResizeObserverTests(unittest.TestCase):
    def test_sizes_and_delivery(self):
        with page(HTML,WATCH,800) as realm:
            self.assertEqual(realm.errors,0)
            expected=[]
            for step,rows in STEPS:
                if step:
                    self.assertTrue(realm.command(step,"s"))
                expected.extend(rows)
                self.assertEqual(read(realm),(expected,[]))

    def test_viewport_and_callback_fetch_are_in_the_same_turn(self):
        with page(HTML,SETUP+"""
            const obs=new ResizeObserver(([e])=>{
                write(e.contentRect.width);
                if (log.length===2) Promise.resolve().then(()=>fetch('/narrow'));
            });
            obs.observe(a);obs.observe(a);
        """,800) as realm:
            self.assertEqual(read(realm),([400],[]))
            self.assertEqual(read(realm),([400],[]))
            realm.command({"op":"resize","width":480})
            sizes,requests=read(realm)
            self.assertEqual(sizes,[400,240])
            self.assertEqual([r["url"] for r in requests],[SITE+"narrow"])

    def test_reject_invalid_targets_options_and_receivers(self):
        with page(HTML,SETUP+"""
            const o=new ResizeObserver(()=>write("unexpected"));
            for (const f of [()=>new ResizeObserver(5),()=>o.observe(document),
                    ()=>o.unobserve(null),()=>o.observe(a,{box:'bad'}),
                    ()=>new ResizeObserverSize(),()=>new ResizeObserverEntry(),
                    ()=>o.observe.call({},a)]) {
                try { f(); } catch(e) { write(e.name); }
            }
        """,800) as realm:
            self.assertEqual(read(realm),(["TypeError"]*7,[]))

    def test_feedback_is_bounded_and_exceptions_do_not_suppress_other_observers(self):
        with page(HTML,SETUP+"""
            new ResizeObserver(()=>{ throw Error('intentional') }).observe(b);
            new ResizeObserver(([e])=>{
                write(e.contentRect.width);
                a.style.width=(e.contentRect.width+1)+'px';
            }).observe(a);
        """,800) as realm:
            self.assertEqual(read(realm,1),([400],[]))
            self.assertEqual(read(realm,1),([400,401],[]))

    def test_registration_limit_releases_capacity_after_disconnect(self):
        with page(HTML,SETUP+"""
            const obs=new ResizeObserver(()=>write("unexpected"));
            for(let i=0;i<512;i++) obs.observe(document.createElement("div"));
            try { obs.observe(a); } catch (e) { write(e.name); }
            obs.disconnect();
            new ResizeObserver(([row])=>write(row.devicePixelContentBoxSize[0].inlineSize))
                .observe(b,{box:"device-pixel-content-box"});
        """,800) as realm:
            self.assertEqual(read(realm),(["QuotaExceededError",10],[]))
