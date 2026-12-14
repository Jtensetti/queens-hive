"""Reproduce the recorded viewport and box measurements in isolated realms."""
from contextlib import closing
import json
import unittest

from test_page import Document, ENGINE, ROOT
from script import Realm


SITE = "https://library.test/"
FROZEN = json.loads((ROOT / "docs/results/geometry-3b804ee.json").read_text(encoding="utf-8"))
HTML = FROZEN["html"].replace("</style>", """
.item.short { height:26px }
.absent { display:none }
</style>""")
SETUP = """
    const box=document.getElementById("box");
    const a=document.getElementById("a"), b=document.getElementById("b");
    const bounds=el=>{
        const r=el.getBoundingClientRect();
        return [r.left,r.top,r.right,r.bottom];
    };
"""
# These cases each read a box before changing the same live document.
CHANGES = {
    "class": ("""
        const before=bounds(b);
        a.classList.add("short");
        const shorter=bounds(b);
        a.classList.remove("short");
        return [before,shorter,bounds(b)];
    """, [[18,56,418,100], [18,38,418,82], [18,56,418,100]]),
    "hidden parent": ("""
        const before=bounds(a);
        box.classList.add("absent");
        const hidden=[bounds(a),a.clientWidth,a.offsetHeight];
        box.classList.remove("absent");
        return [before,hidden,bounds(a)];
    """, [[18,12,418,56], [[0,0,0,0],0,0], [18,12,418,56]]),
    "old rectangle": ("""
        const old=a.getBoundingClientRect();
        a.style.width="120px";
        const current=bounds(a);
        return [[old.x,old.y,old.width,old.height],current,bounds(b)];
    """, [[18,12,400,44], [18,12,138,56], [18,56,418,100]]),
    "detach and reinsert": ("""
        const before=bounds(b);
        a.remove();
        const removed=[bounds(a),bounds(b)];
        box.appendChild(a);
        return [before,removed,bounds(a),bounds(b)];
    """, [[18,56,418,100], [[0,0,0,0],[18,12,418,56]], [18,56,418,100], [18,12,418,56]]),
    "scroll and restore": ("""
        const before=bounds(a);
        window.scrollTo(0,30);
        const scrolled=[bounds(a),bounds(b),a.offsetHeight];
        window.scrollTo(0,0);
        return [before,scrolled,bounds(a)];
    """, [[18,12,418,56], [[18,-18,418,26],[18,26,418,70],44], [18,12,418,56]]),
}
RESIZE = """
    const before=bounds(a);
    window.addEventListener("resize",()=>{
        document.title=JSON.stringify([before,bounds(a),a.clientWidth]);
    });
"""
RESIZED = [[18,12,418,56], [18,12,258,56], 236]


def page(html, source, width):
    tree = Document(SITE)
    tree.feed(html)
    tree.close()
    return closing(Realm(ENGINE, SITE, tree, [("s", source)], width, restricted=True))


def measure(code):
    return "document.title=JSON.stringify((()=>{" + SETUP + code + "})());"


class Geometry(unittest.TestCase):
    def title(self, realm):
        self.assertEqual(realm.errors, 0)
        self.assertEqual(realm.command({"op":"requests"}), [])
        snapshot = realm.command({"op":"snapshot"})
        self.assertEqual(snapshot["listenerErrors"], 0)
        return "".join(Document.from_snapshot(SITE, snapshot).titles)

    def test_recorded_chromium_rectangles(self):
        rows = FROZEN["rows"]
        self.assertEqual(len(rows), 27)
        self.assertEqual({(r["width"], r["case"]) for r in rows},
                         {(w, k) for w in (390, 1024, 1440) for k in FROZEN["script"]})
        for row in rows:
            name, width = row["case"], row["width"]
            with self.subTest(case=name, width=width):
                with page(FROZEN["html"], FROZEN["script"][name], width) as realm:
                    self.assertEqual(self.title(realm), row["chromium"])

    def test_repeated_measurement_in_one_document(self):
        for name, (code, expected) in CHANGES.items():
            with self.subTest(case=name), page(HTML, measure(code), 800) as realm:
                self.assertEqual(json.loads(self.title(realm)), expected)

    def test_resize_listener_reads_new_layout(self):
        with page(HTML, SETUP + RESIZE, 800) as realm:
            realm.command({"op":"resize", "width":480})
            self.assertEqual(json.loads(self.title(realm)), RESIZED)

    def test_measurement_alone_does_not_change_snapshot(self):
        with page(HTML, SETUP, 800) as realm:
            self.assertIsNotNone(realm.snapshot_if_changed())
            self.assertIs(realm.command("bounds(a); bounds(b); a.clientWidth; b.offsetHeight;", "s"), True)
            self.assertIsNone(realm.snapshot_if_changed())
