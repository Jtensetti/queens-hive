"""Completed fMP4 proposals from the page process are untrusted."""
from base64 import b64encode
from struct import pack
import unittest
from unittest.mock import patch

from test_media import BASE, ENGINE
from browser import Session
from media import completed_source
from transport import Reply


def box(kind, data):
    return pack(">I4s",len(data)+8,kind)+data


def clip():
    # Structural fixture only. The decoder owns the actual sample payload.
    dref = box(b"dref",pack(">II",0,1)+box(b"url ",pack(">I",1)))
    stsd = box(b"stsd",pack(">II",0,1)+box(b"avc1",pack(">Q",1)))
    track = box(b"trak",box(b"mdia",box(b"minf",box(b"dinf",dref)+box(b"stbl",stsd))))
    return (box(b"ftyp",b"iso5\0\0\0\1")+box(b"moov",track)+
            box(b"moof",b"traf")+box(b"mdat",b"sample"))


BLOB = "blob:https://example.test/qh-mse-1"


def proposal(data=clip()):
    return dict(node=9,videoURL=BLOB,data=b64encode(data).decode("ascii"))


class CompletedSource(unittest.TestCase):
    def test_only_local_complete_fragments(self):
        movie = clip()
        more = box(b"moof",b"traf")+box(b"mdat",b"more")
        for data in (movie,movie+more,movie+more+box(b"mfra",b"end")):
            self.assertEqual(completed_source(BASE,proposal(data)),proposal(data))
        for data in (movie[:-1],movie+b"x",movie+more[:12],movie+more[12:],
                     movie+box(b"mfra",b"end")+more,movie.replace(b"url ",b"urn "),
                     movie.replace(b"url \0\0\0\1",b"url \0\0\0\0"),
                     movie.replace(b"avc1",b"mp4a"),movie.replace(b"avc1",b"encv"),
                     movie.replace(b"moov",b"xxxx"),movie.replace(b"dref",b"free")):
            with self.subTest(data=data):
                self.assertIsNone(completed_source(BASE,proposal(data)))

    def test_bound_origin_shape_and_limits(self):
        for suffix in ("0","01","65","1#x","?1","1.mp4","1/2"):
            self.assertIsNone(completed_source(BASE,dict(proposal(),videoURL=BLOB[:-1]+suffix)))
        self.assertIsNone(completed_source("https://example.test:444/",proposal()))
        for change in (dict(node=True),dict(node=-1),dict(other=3),dict(data="!!"),dict(data=2),
                       dict(videoURL="blob:https://example.test.evil/qh-mse-1")):
            self.assertIsNone(completed_source(BASE,dict(proposal(),**change)))
        movie = clip()
        tail = b"x"*(512*1024-len(movie)-8)
        self.assertIsNotNone(completed_source(BASE,proposal(movie+box(b"mfra",tail))))
        self.assertIsNone(completed_source(BASE,proposal(movie+box(b"mfra",tail+b"x"))))

    def test_only_matching_painted_video_in_unrestricted_snapshot(self):
        reply = Reply("<script>document.title='Video'</script>",BASE,"text/html","","","")
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as film, patch("assets.fetch") as asset:
            session = Session(BASE,"compatible",ENGINE)
            self.addCleanup(session.close)
            snapshot = session.realm.command({"op":"snapshot"})
            def render(attrs, source=proposal(), tag="video", preview=None):
                row = [9,tag,attrs,[],False,None]
                page = dict(snapshot,tree=[row],mediaSource=source)
                with patch.object(session.realm,"snapshot_if_changed",return_value=page):
                    session._refresh_document()
                return session.render(preview)
            attrs = dict(src=BLOB,controls="")
            for changes in (dict(source=None),dict(source=dict(proposal(),node=10)),
                            dict(tag="audio"),dict(tag="audio",attrs=dict(src=BLOB)),
                            dict(attrs=dict(attrs,hidden="")),dict(attrs=dict(src=BLOB,hidden="")),
                            dict(attrs=dict(attrs,inert="")),dict(attrs=dict(src=BLOB,inert="")),
                            dict(attrs=dict(attrs,src=BLOB+"2"))):
                frame = render(**(dict(attrs=attrs)|changes))
                self.assertNotIn("mediaSource",frame)
                self.assertFalse(any("videoURL" in r or "audioURL" in r for r in frame["runs"]))
            for playable in (attrs,dict(src=BLOB)):
                frame = render(playable)
                self.assertEqual(frame["mediaSource"],proposal())
                self.assertEqual([(r["node"],r["videoURL"]) for r in frame["runs"] if "videoURL" in r],
                                 [(9,BLOB)])
            previews = []
            def images(requests,*args,preview=None,**kwargs):
                self.assertEqual(requests,[(BASE+"still.png",BASE+"still.png")])
                preview({})
                return {}
            with patch("browser.assets",side_effect=images):
                final = render(dict(attrs,poster="still.png"),preview=previews.append)
            self.assertEqual(final["mediaSource"],proposal())
            preview, = previews
            self.assertTrue(preview["provisional"])
            self.assertNotIn("mediaSource",preview)
            self.assertNotIn("mediaSource",render(attrs,source=None))
            snapshot["metaCSPActivations"] = dict(overflow=False,policies=["default-src 'none'"])
            self.assertNotIn("mediaSource",render(attrs))
            film.assert_not_called()
            asset.assert_not_called()
