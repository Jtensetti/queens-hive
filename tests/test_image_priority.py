from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from transport import Reply, ResponseRejected


ROOT = "https://library.test/"
FILL = "".join(f'<img src="{n}.png">' for n in range(20))


class ImagePriority(unittest.TestCase):
    def load(self, html, width=1024, policies=(), denied=None, payload=b"sample"):
        def image(url,*args,**kwargs):
            if url == denied:
                raise ResponseRejected("status","Refused",status=403)
            return Reply(payload,url,"image/png","","","")
        doc = Reply(html,ROOT,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                closing(Session(ROOT,"compatible",ENGINE,width=width)) as s:
            page = s.render(preview=lambda _:None)
            self.assertEqual(page["scriptErrors"],0)
            return page,[c.args[0] for c in load.call_args_list]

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
