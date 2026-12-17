"""Render video previews through Crownboard with only the network replaced."""
import base64
from contextlib import closing
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from assets import IMAGES
from browser import Session
from media import LABEL
from transport import Reply, origin

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
BASE = "https://example.test/films/"
STILL = BASE+"cover.png"
CLIP = BASE+"movie.mp4"
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
VIDEO = '<video controls src="movie.mp4" poster="cover.png">Fallback</video>'


class VideoPosters(unittest.TestCase):
    def render(self, markup, policies=(), *, fail=False, repeat=1):
        document = Reply(markup,BASE,"text/html","","","",bool(policies),policies)
        def image(address, *args, **kwargs):
            if fail:
                raise OSError
            return Reply(base64.b64decode(PNG),address,"image/png","","","")
        with patch("browser.fetch",return_value=document) as navigate, \
                patch("assets.fetch",side_effect=image) as load, \
                patch("media.fetch") as download, \
                closing(Session(BASE,"compatible",ENGINE,block_js=True)) as session:
            pages = [session.render() for _ in range(repeat)]
            navigate.assert_called_once()
            download.assert_not_called()
            for request in load.call_args_list:
                self.assertEqual(request.kwargs["media_types"],IMAGES)
                self.assertEqual(request.kwargs["within"],origin(request.args[0]))
            return pages,load

    def play_control(self, page):
        control, = [r for r in page["runs"] if "videoURL" in r]
        self.assertEqual((control["kind"],control["data"],control["videoURL"]),("text",LABEL,CLIP))
        self.assertFalse(any("Fallback" in r["data"] for r in page["runs"]))
        return control

    def test_poster_and_control_replace_fallback_only_for_paint(self):
        markup = """<video controls poster="cover.png">
            <source type="video/mp4" src="movie.mp4">Fallback text
            <p><a href="/unused">Fallback link</a></p></video><p>After</p>"""
        pages,load = self.render(markup,("img-src 'self'",),repeat=2)
        load.assert_called_once()
        allowed = load.call_args.kwargs["url_policy"]
        self.assertTrue(allowed(STILL))
        self.assertFalse(allowed("https://other.test/cover.png"))
        for page in pages:
            control = self.play_control(page)
            poster, = [r for r in page["runs"] if r["kind"]=="image"]
            self.assertEqual((poster["node"],poster["image"]),(control["node"],"cover.png"))
            self.assertEqual(poster["visual"],"poster")
            self.assertEqual(page["images"],{"cover.png":PNG})
            self.assertFalse(any(r["href"] for r in page["runs"]))
            self.assertIn("After",[r["data"] for r in page["runs"]])

    def test_thumbnail_and_poster_share_one_image_request(self):
        markup = '<a href="movie.mp4"><img src="cover.png" alt="Thumbnail"></a>'+VIDEO
        (page,),load = self.render(markup)
        load.assert_called_once()
        control = self.play_control(page)
        thumbnail,poster = [r for r in page["runs"] if r["kind"]=="image"]
        self.assertEqual((thumbnail["href"],poster["href"]),(CLIP,""))
        self.assertEqual((thumbnail["image"],poster["image"]),("cover.png","cover.png"))
        self.assertEqual(poster["node"],control["node"])

    def test_reserved_surface_is_independent_of_poster_availability(self):
        sized = VIDEO.replace("<video",'<video width="640" height="360"')
        for html,fail in ((sized,False),(sized,True),(sized.replace('poster="cover.png"',''),False)):
            (page,),_ = self.render(html,fail=fail)
            control = self.play_control(page)
            self.assertEqual(control["data"],"Spela video")
            for r in page["runs"]:
                if r.get("visual")=="poster" or r is control:
                    self.assertEqual((r["mediaWidth"],r["mediaHeight"],r["mediaAspect"]),
                                     ("640px","360px","640/360"))

    def test_video_cascade_does_not_size_other_images(self):
        html = ('<style>video,img {width:75%;height:90px;aspect-ratio: 4 / 3}</style>'
                '<video width="640" height="360" style="height:auto" controls src="movie.mp4"></video>'
                '<img src="cover.png">')
        (page,),_ = self.render(html)
        control = self.play_control(page)
        self.assertEqual((control["mediaWidth"],control["mediaAspect"]),("75%","4/3"))
        self.assertNotIn("mediaHeight",control)
        image, = [r for r in page["runs"] if r["kind"]=="image"]
        self.assertNotIn("mediaAspect",image)
        self.assertNotIn("mediaHeight",image)

    def test_reset_restores_natural_video_size_with_or_without_a_poster(self):
        for keyword in ("initial","UnSeT"):
            reset = f"height:{keyword};aspect-ratio:{keyword}"
            base = "width:100%;height:90px;aspect-ratio:3/2;"
            for sheet,inline in ((base+reset,""),(base,reset)):
                html = "<style>video{"+sheet+"}</style>"+VIDEO.replace("<video",f'<video style="{inline}"')
                for fail in (True,False):
                    with self.subTest(keyword=keyword,inline=inline,fail=fail):
                        (page,),_=self.render(html,fail=fail)
                        control=self.play_control(page)
                        self.assertEqual(control["mediaWidth"],"100%")
                        self.assertNotIn("mediaHeight",control)
                        self.assertNotIn("mediaAspect",control)

    def test_reset_width_allows_the_natural_width(self):
        for keyword in ("initial","unset"):
            html = f"<style>video {{width:0px;width:{keyword}}}</style>" + VIDEO
            (page,),_ = self.render(html)
            self.assertNotIn("mediaWidth",self.play_control(page))

    def test_auto_and_ratio_reserve_video_before_poster_loads(self):
        for rule in ("auto 16 / 9", "16/9 AUTO", "auto\t16/9", "16 /9 auto"):
            for markup in (f"<style>video {{aspect-ratio:{rule}}}</style>" + VIDEO,
                           VIDEO.replace("<video", f'<video style="aspect-ratio:{rule}"')):
                with self.subTest(rule=rule,inline=markup.startswith("<video")):
                    (page,),_ = self.render(markup,fail=True)
                    self.assertEqual(self.play_control(page).get("mediaAspect"),"auto 16/9")
        for invalid in ("auto 1/2 auto","auto1/2","auto 1 / auto 2","1 auto / 2"):
            html = f"<style>video {{aspect-ratio:3/2; aspect-ratio:{invalid}}}</style>" + VIDEO
            (page,),_ = self.render(html)
            self.assertEqual(self.play_control(page)["mediaAspect"],"3/2")

    def test_video_height_and_ratio_fallback(self):
        html = ('<style>video {height:112px}</style>'
                '<video width="256" height="144" controls src="movie.mp4"></video>')
        (page,),_ = self.render(html)
        control = self.play_control(page)
        self.assertEqual((control["mediaHeight"],control["mediaAspect"]),("112px","256/144"))
        (page,),_ = self.render('<video height="9999999" width="bad" src="movie.mp4"></video>')
        control = self.play_control(page)
        self.assertTrue(control.keys().isdisjoint(("mediaWidth","mediaHeight","mediaAspect")))
        (page,),_ = self.render('<video width="0" height="0" src="movie.mp4"></video>')
        control = self.play_control(page)
        self.assertEqual((control["mediaWidth"],control["mediaHeight"]),("0px","0px"))

    def test_unavailable_poster_keeps_play_control(self):
        for markup,policies,fail in (
                (VIDEO.replace('poster="cover.png"',''),(),False),
                (VIDEO,("img-src 'none'",),False),
                (VIDEO,(),True)):
            with self.subTest(markup=markup,policies=policies,fail=fail):
                (page,),load = self.render(markup,policies,fail=fail)
                self.assertEqual(load.call_count,int(fail))
                self.assertEqual(page["images"],{})
                self.play_control(page)

    def test_poster_cannot_preload_the_clip(self):
        for poster in ("movie.mp4",CLIP+"#t=0","https://EXAMPLE.test:443/films/movie.mp4"):
            with self.subTest(poster=poster):
                (page,),load = self.render(VIDEO.replace("cover.png",poster))
                load.assert_not_called()
                self.assertEqual(page["images"],{})
                self.play_control(page)

    def test_upgraded_poster_uses_image_policy_and_skips_clip(self):
        policy = ("img-src 'self'; upgrade-insecure-requests",)
        for filename,expected in (("movie.mp4",0),("cover.png",1)):
            with self.subTest(filename=filename):
                url = "http://example.test/films/"+filename
                (page,),load = self.render(VIDEO.replace("cover.png",url),policy)
                self.assertEqual(load.call_count,expected)
                self.assertEqual(len(page["images"]),expected)
                self.play_control(page)

    def test_visible_poster_shares_the_image_budget_in_paint_order(self):
        html = VIDEO+"".join(f'<img src="{i}.png">' for i in range(20))
        document = Reply(html,BASE,"text/html","","","")
        def image(url,*args,**kwargs):
            return Reply(base64.b64decode(PNG),url,"image/png","","","")
        with patch("browser.fetch",return_value=document), patch("assets.fetch",side_effect=image) as load, \
                closing(Session(BASE,"compatible",ENGINE,block_js=True)) as session:
            page = session.render()
        self.assertEqual(load.call_count,20)
        self.assertIn("cover.png",page["images"])
        self.assertNotIn("19.png",page["images"])

    def test_inactive_video_has_no_poster_request_or_play_control(self):
        for wrapper in ("<template>{}</template>","<div inert>{}</div>","<div hidden>{}</div>"):
            with self.subTest(wrapper=wrapper):
                (page,),load = self.render(wrapper.format(VIDEO))
                load.assert_not_called()
                self.assertFalse(any("videoURL" in r for r in page["runs"]))

    def test_unsupported_or_blocked_video_preserves_fallback(self):
        for markup,policies in ((VIDEO.replace("movie.mp4","movie.webm"),()),
                                (VIDEO,("media-src 'none'",))):
            with self.subTest(markup=markup,policies=policies):
                (page,),load = self.render(markup,policies)
                load.assert_not_called()
                self.assertFalse(any("videoURL" in r for r in page["runs"]))
                self.assertIn("Fallback",[r["data"] for r in page["runs"]])

    def test_poster_before_player_attaches_a_source(self):
        card = '<video poster="cover.png" width="160"></video>'
        (page,again),load = self.render(card,repeat=2)
        load.assert_called_once()
        for result in (page,again):
            image, = [r for r in result["runs"] if r["kind"]=="image"]
            self.assertEqual((image["image"],image["mediaWidth"]),("cover.png","160px"))
            self.assertFalse(any("videoURL" in r for r in result["runs"]))

    def test_poster_only_obeys_visibility_and_image_policy(self):
        card = '<video poster="cover.png"></video>'
        for markup,policies in [(card,("img-src 'none'",)),(f"<div hidden>{card}</div>",()),
                               (f"<div inert>{card}</div>",()),(f"<template>{card}</template>",()),
                               (card.replace("cover.png","movie.mp4"),()),
                               (card.replace("</video>",'<source src="movie.webm"></video>'),())]:
            with self.subTest(markup=markup,policies=policies):
                (page,),load = self.render(markup,policies)
                load.assert_not_called()
                self.assertEqual(page["images"],{})
                self.assertFalse(any("videoURL" in r for r in page["runs"]))

        external = "https://other.test/x.png"
        (page,),load = self.render(card.replace("cover.png",external))
        load.assert_called_once()
        self.assertNotIn("jar",load.call_args.kwargs)
        self.assertEqual(load.call_args.kwargs["resource_origin"],("example.test",443))
        self.assertEqual(page["images"],{external:PNG})
