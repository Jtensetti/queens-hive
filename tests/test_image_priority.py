from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from transport import Reply, ResponseRejected


ROOT = "https://library.test/"
FILL = "".join(f'<img src="{n}.png">' for n in range(20))


class ImagePriority(unittest.TestCase):
    def load(self, html, width=1024, policies=(), denied=None, payload=b"sample", focus=None):
        def image(url,*args,**kwargs):
            if url == denied:
                raise ResponseRejected("status","Refused",status=403)
            return Reply(payload,url,"image/png","","","")
        doc = Reply(html,ROOT,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                closing(Session(ROOT,"compatible",ENGINE,width=width)) as s:
            page = s.render(preview=lambda _:None, image_focus=focus)
            self.assertEqual(page["scriptErrors"],0)
            return page,[c.args[0] for c in load.call_args_list]

    def test_fragment_views_share_slots_but_keep_their_own_paint_keys_and_links(self):
        refs = [f"poster.png#view{i}" for i in range(20)] + [f"card.png?n={i}" for i in range(19)]
        cards = "".join(f'<a href="/detail/{i}"><img src="{ref}"></a>' for i,ref in enumerate(refs))
        page, urls = self.load(cards)
        self.assertCountEqual(urls,[ROOT+"poster.png",*(ROOT+ref for ref in refs[20:])])
        self.assertEqual([r["image"] for r in page["runs"]], refs)
        self.assertEqual([r["href"] for r in page["runs"]], [ROOT+f"detail/{i}" for i in range(39)])

    def test_fragment_aliases_cannot_inherit_approval_or_retry_a_denial(self):
        html = ('<img src="pic.png#ok"><img src="pic.png#bad\\view">'
                '<img src="https://blocked.test/pic.png#ok"><img src="pic.png%23ok">')
        page, urls = self.load(html,policies=("img-src 'self'",))
        self.assertCountEqual(urls,[ROOT+"pic.png",ROOT+"pic.png%23ok"])
        self.assertEqual([r["image"] for r in page["runs"]],["pic.png#ok","","","pic.png%23ok"])
        page, urls = self.load('<img src="pic.png"><img src="pic.png#bad\\view">')
        self.assertEqual([r["image"] for r in page["runs"]],["pic.png",""])
        page, urls = self.load('<img src="pic.png#a"><img src="pic.png#b">',denied=ROOT+"pic.png")
        self.assertEqual(urls,[ROOT+"pic.png"])
        self.assertFalse(page["images"])

    def test_return_to_scrolled_cards_reassigns_slots_without_moving_targets(self):
        sources = [*range(20),0,1,*range(20,65)]
        cards = "".join(f'<a href="/watch/{i}"><img src="{n}.png"></a>' for i,n in enumerate(sources))
        for width in (390,1024,1440):
            with self.subTest(width=width):
                initial,first = self.load(cards,width)
                focus = list(range(61,67))
                restored,again = self.load(cards,width,focus=focus)
                for page,urls in [(initial,first),(restored,again)]:
                    self.assertEqual(len(urls),20)
                    self.assertEqual(len(set(urls)),20)
                    self.assertEqual(sum(bool(r["image"]) for r in page["runs"]),22)
                    self.assertEqual([r["href"] for r in page["runs"]],[ROOT+f"watch/{i}" for i in range(67)])
                self.assertFalse(any(initial["runs"][i]["image"] for i in focus))
                self.assertEqual([restored["runs"][i]["image"] for i in focus],[f"{i-2}.png" for i in focus])
                self.assertEqual(set(again),{ROOT+f"{i}.png" for i in [*range(14),*range(59,65)]})

    def test_returned_thumbnail_keeps_its_frame_slot_across_resizes(self):
        html = "".join(f'<a href="/watch/{i}"><img src="{i}.png"></a>' for i in range(7))
        doc = Reply(html,ROOT,"text/html","","","")
        data = b"x"*(2*1024*1024)
        def image(url,*args,**kwargs):
            return Reply(data,url,"image/png","","","")
        with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                closing(Session(ROOT,"compatible",ENGINE,width=390)) as s:
            for width in (390,1024,1440,390):
                page = s.render(image_focus=[6]) if not load.called else s.resize(width)
                with self.subTest(width=width):
                    self.assertEqual(len(page["images"]),5)
                    self.assertEqual(page["runs"][-1]["image"],"6.png")
                    self.assertEqual([r["href"] for r in page["runs"]],[ROOT+f"watch/{i}" for i in range(7)])
                    self.assertEqual(load.call_count,7)

    def test_returned_thumbnail_survives_title_insertion_but_not_retargeting(self):
        cards = "".join(f'<a href="/watch/{i}"><img src="{i}.png"></a>' for i in range(7))
        html = cards + """<button>Update</button><script>
            let first=true;
            document.querySelector("button").onclick=()=>{
                if (first) document.title="Updated";
                else document.querySelectorAll("a")[6].href="/other";
                first=false;
            };
        </script>"""
        doc = Reply(html,ROOT,"text/html","","","")
        def image(url,*args,**kwargs):
            return Reply(b"x"*(2*1024*1024),url,"image/png","","","")
        with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                closing(Session(ROOT,"compatible",ENGINE,width=390)) as s:
            slot, = [i for i,r in enumerate(s.render()["runs"]) if r["href"]==ROOT+"watch/6"]
            initial = s.render(image_focus=[slot])
            target, = [r["target"] for r in initial["runs"] if r["data"]=="Update"]
            self.assertEqual(initial["runs"][slot]["image"],"6.png")
            changed = s.click(target,pointer=True)
            self.assertEqual(changed["title"],"Updated")
            self.assertEqual(changed["runs"][slot]["image"],"6.png")
            replaced = s.click(target,pointer=True)
            self.assertEqual(replaced["runs"][slot]["href"],ROOT+"other")
            self.assertFalse(replaced["runs"][slot]["image"])
            self.assertEqual(load.call_count,7)

    def test_first_visible_card_wins_under_frame_pressure(self):
        html = "".join(f'<a href="/watch/{i}"><img src="{i}.png"></a>' for i in range(7))
        page,urls = self.load(html,payload=b"x"*(2*1024*1024),focus=[6,5,4,3,2,1])
        self.assertEqual(len(urls),7)
        self.assertEqual(list(page["images"]),[f"{i}.png" for i in (6,5,4,3,2)])
        self.assertEqual([r["href"] for r in page["runs"]],[ROOT+f"watch/{i}" for i in range(7)])

    def test_viewport_hint_cannot_be_forged_or_override_policy(self):
        html = FILL + '<a href="/x"><img src="later.png" fetchpriority="@view"></a>'
        for invalid in (None, "20", [False,20], [-1,20], [20,20], [20,21], list(range(21))):
            self.assertNotIn(ROOT+"later.png",self.load(html,focus=invalid)[1])
        html += '<a href="/y"><img src="https://blocked.test/x.png"></a>'
        page,urls = self.load(html,policies=("img-src 'self'",),focus=[20,21],denied=ROOT+"later.png")
        self.assertEqual(len(urls),20)
        self.assertIn(ROOT+"later.png",urls)
        self.assertNotIn("https://blocked.test/x.png",urls)
        self.assertFalse(page["runs"][20]["image"])

    def test_srcset_only_card_does_not_lose_to_later_images(self):
        card = ('<a href="/watch"><img srcset="n.png 480w, w.png 1440w" sizes="100vw"></a>')
        for width,name in [(390,"n.png"),(760,"w.png"),(1024,"w.png"),(1440,"w.png")]:
            with self.subTest(width=width):
                page,urls = self.load(card+FILL,width)
                self.assertEqual(len(urls),20)
                self.assertIn(ROOT+name,urls)
                self.assertNotIn(ROOT+"19.png",urls)
                thumb = next(r for r in page["runs"] if r["kind"]=="image")
                self.assertEqual((thumb["href"],thumb["image"]),(ROOT+"watch",name))

    def test_reflection_and_priority_change_admission_not_paint(self):
        markup = (FILL + '<a href="/watch"><img id="lead" src="lead.png"></a><script>'
                  'const img=document.getElementById("lead");'
                  'if(img.fetchPriority!=="auto")throw 1;'
                  'img.fetchPriority=" low "; if(img.fetchPriority!=="auto")throw 2;'
                  'img.fetchPriority="HIGH";'
                  'if(img.getAttribute("fetchpriority")!=="HIGH" || img.fetchPriority!=="high")throw 3;'
                  '</script>')
        page,urls = self.load(markup)
        self.assertEqual(len(urls),20)
        self.assertIn(ROOT+"lead.png",urls)
        self.assertNotIn(ROOT+"19.png",urls)
        runs=[r for r in page["runs"] if r["kind"]=="image"]
        self.assertEqual((runs[0]["image"],runs[-1]["image"]),("0.png","lead.png"))

    def test_low_duplicate_and_unknown_hint(self):
        markup = ('<img fetchpriority="LoW" src="low.png"><img fetchpriority="high " src="first.png">'
                  + FILL + '<img fetchpriority="high" src="18.png">')
        page,urls = self.load(markup)
        self.assertEqual(len(set(urls)),20)
        self.assertEqual(len(urls),20)
        self.assertIn("first.png",page["images"])
        self.assertIn("18.png",page["images"])
        self.assertNotIn("low.png",page["images"])
        self.assertNotIn("19.png",page["images"])

    def test_high_never_overrides_csp_visibility_or_refusal(self):
        markup = ('<img hidden fetchpriority="high" src="hidden.png"><img fetchpriority="high" '
                  'src="https://blocked.test/pass.png">'+FILL+
                  '<a href="/watch"><img fetchpriority="high" src="fallback.png" srcset="chosen.png 1x"></a>')
        page,urls = self.load(markup,policies=("img-src 'self'",),denied=ROOT+"chosen.png")
        self.assertEqual(len(urls),20)
        self.assertEqual(set(urls),{ROOT+str(n)+".png" for n in range(19)}|{ROOT+"chosen.png"})
        self.assertFalse(any(r["image"] for r in page["runs"] if r["href"]==ROOT+"watch"))


    def test_priority_also_survives_frame_byte_limit(self):
        markup = "".join(f'<img src="{n}.png">' for n in range(5))
        markup += '<img fetchpriority="high" src="watch.png">'
        page,urls = self.load(markup,payload=b"a"*(2*1024*1024))
        self.assertEqual(len(urls),6)
        self.assertEqual(set(page["images"]),{"watch.png","0.png","1.png","2.png","3.png"})

    def test_helper_cannot_add_requests_or_change_the_fallback_order(self):
        from media import image_order
        from document import Document
        from types import SimpleNamespace
        tree = Document(ROOT)
        tree.feed('<img src="first"><img src="last" fetchpriority="high">')
        tree.close()
        runs = [dict(node=int(k),image=k) for k in tree.images]
        for output in (b"[0,0]",b"[-1,0]",b"[true,0]",b"[0]",b"null",b"bad"):
            with patch("media.subprocess.run",return_value=SimpleNamespace(stdout=output)) as call:
                ordered = image_order(tree,runs,tree.images,ENGINE)
            self.assertEqual(list(ordered.values()),["first","last"])
            self.assertNotIn(b"first",call.call_args.kwargs["input"])

    def test_resize_reuses_only_verified_indices_for_the_same_hints_and_document(self):
        from media import image_order
        from document import Document
        import subprocess
        def document():
            tree = Document(ROOT)
            tree.feed('<img src="first"><img src="last" fetchpriority="high">')
            tree.close()
            return tree
        tree = document()
        runs = [dict(node=int(k),image=k) for k in tree.images]
        def order(doc, refs):
            return list(image_order(doc,runs,refs,ENGINE).values())
        with patch("media.subprocess.run",wraps=subprocess.run) as call:
            self.assertEqual(order(tree,tree.images),["last","first"])
            resized = dict(zip(tree.images,["new-first","new-last"]))
            self.assertEqual(order(tree,resized),["new-last","new-first"])
            self.assertEqual(call.call_count,1)
            other = document()
            self.assertEqual(order(other,other.images),["last","first"])
            tree.dom[runs[-1]["node"]][2]["fetchpriority"] = "low"
            self.assertEqual(order(tree,resized),["new-first","new-last"])
            self.assertEqual(call.call_count,3)

    def test_resize_selects_new_bytes_without_restarting_priority_helper(self):
        import subprocess
        card = '<a href="/watch"><img fetchpriority="high" srcset="n.png 480w, w.png 1440w" sizes="100vw"></a>'
        doc = Reply(card+'<img src="after.png">',ROOT,"text/html","","","")
        def image(url,*args,**kwargs):
            return Reply(url.encode(),url,"image/png","","","")
        with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                patch("media.subprocess.run",wraps=subprocess.run) as call, \
                closing(Session(ROOT,"compatible",ENGINE,width=390,block_js=True)) as session:
            for page,name in zip([session.render(),session.resize(1440),session.resize(390)],["n.png","w.png","n.png"]):
                thumb = next(r for r in page["runs"] if r["kind"]=="image")
                self.assertEqual((thumb["href"],thumb["image"]),(ROOT+"watch",name))
                self.assertEqual(set(page["images"]),{name,"after.png"})
            self.assertEqual(load.call_count,3)
            self.assertEqual(sum(str(c.args[0][0]).endswith("hive-commands") for c in call.call_args_list),1)

    def test_full_cache_keeps_only_an_available_variant_of_the_active_source(self):
        srcset = 'srcset="n.png 480w, w.png 1440w" sizes="100vw"'
        cases = [
            (f'<img {srcset}>',390,1440,"n.png","n.png"),
            ('<img srcset="n.png#one 480w, w.png#two 1440w" sizes="100vw">',390,1440,"n.png#one","n.png#one"),
            (f'<img {srcset}>',1440,390,"w.png","w.png"),
            (f'<picture><source {srcset}><img src="fallback.png"></picture>',390,1440,"n.png","n.png"),
            ('<picture><source media="(max-width: 500px)" srcset="n.png 480w">'
             '<img srcset="w.png 1440w" src="fallback.png"></picture>',390,1440,"n.png",""),
        ]
        for markup,first,second,old,expected in cases:
            with self.subTest(markup=markup,width=first):
                html = '<a href="/watch">'+markup+'</a>'+FILL
                doc = Reply(html,ROOT,"text/html","","","")
                def image(url,*args,**kwargs):
                    return Reply(url.encode(),url,"image/png","","","")
                with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                        closing(Session(ROOT,"compatible",ENGINE,width=first,block_js=True)) as session:
                    for page,name in [(session.render(),old),(session.resize(second),expected),(session.resize(first),old)]:
                        thumb = next(r for r in page["runs"] if r["kind"]=="image")
                        self.assertEqual((thumb["href"],thumb["image"]),(ROOT+"watch",name))
                    self.assertEqual(load.call_count,20)

    def test_denied_resolution_does_not_retry_or_reuse_an_old_variant(self):
        doc = Reply('<img src="fallback.png" srcset="n.png 480w, w.png 1440w" sizes="100vw">',
                    ROOT,"text/html","","","")
        def image(url,*args,**kwargs):
            if url == ROOT+"w.png":
                raise ResponseRejected("status","Refused",status=403)
            return Reply(url.encode(),url,"image/png","","","")
        with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                closing(Session(ROOT,"compatible",ENGINE,width=390,block_js=True)) as session:
            self.assertEqual(set(session.render()["images"]),{"n.png"})
            self.assertEqual(session.resize(1440)["images"],{})
            self.assertEqual([c.args[0] for c in load.call_args_list],[ROOT+"n.png",ROOT+"w.png"])
