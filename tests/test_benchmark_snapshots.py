"""Use the final progressive frame for the native capture and its counters."""
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from script import MAX_SCRIPT_BYTES
from transport import Reply
from visual import benchmark_snapshots as probe


class BenchmarkSnapshots(unittest.TestCase):
    def test_video_count_keeps_player_and_fallback_posters_after_reflow(self):
        url = "https://media.test/"
        html = """<video controls src="clip.mp4" poster="first.png"></video>
            <video poster="next.png"></video><img src="logo.png"><button>Update</button>
            <script>document.querySelector("button").onclick=()=>document.title="Updated"</script>"""
        with patch("browser.fetch", return_value=Reply(html,url,"text/html","","","")), \
                patch("assets.fetch", return_value=Reply(b"image",url,"image/png","","","")), \
                closing(Session(url,"compatible",ENGINE)) as session:
            button, = [r["target"] for r in session.render()["runs"] if r["data"] == "Update"]
            page = session.click(button, pointer=True)
            self.assertEqual(page["title"], "Updated")
            row = dict(name="youtube")
            probe.snapshot(row, session, page)
            self.assertEqual((row["loaded_image_runs"], row["video_image_runs"]), (3, 2))

    def test_one_session_reports_only_the_final_frame_without_saving_unreviewed_content(self):
        url=probe.SITES["youtube"]
        html=('<script>document.title="private title"</script><script>'+" "*(MAX_SCRIPT_BYTES+1)+
              '</script><a href="/private"><img src="private.png"></a><img src="second.png">')
        def image(address,*args,**kwargs):
            if address.endswith("second.png"):
                raise TimeoutError("private")
            return Reply(b"private",address,"image/png","","","")
        rendered=[]
        def paint(command,*,cwd,**kwargs):
            work=Path(cwd)/".build/visual"
            rendered.append(json.loads((work/"page.json").read_text()))
            (work/"page.png").write_bytes(b"native-output")
        with TemporaryDirectory() as tmp, patch.object(probe,"BUILD",Path(tmp)), \
                patch.object(probe,"BUNDLE",ENGINE.parent),patch.object(probe,"OUT",Path(tmp)), \
                patch.object(probe,"subprocess",SimpleNamespace(run=paint)), \
                patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")) as visit, \
                patch("assets.fetch",side_effect=image) as download,patch("assets.monotonic",return_value=10):
            rows=[]
            probe.capture(Session,"youtube",url,rows)
            self.assertEqual(visit.call_count,1)
            self.assertEqual(download.call_count,2)
            self.assertTrue(all(call.kwargs["deadline"]==18 for call in download.call_args_list))
            self.assertEqual(rendered,[])
            self.assertEqual(list(Path(tmp).iterdir()),[])
            row,=rows
            self.assertFalse(row["captured"])
            self.assertEqual(row["capture_policy"],"technical-only")
            self.assertEqual(row["frame"],"final")
            self.assertFalse(row["redirected"])
            self.assertEqual((row["script_requests"],row["script_ok"],row["script_misses"]),(0,0,[]))
            self.assertEqual((row["script_commands"],row["first_script_limit"]["candidate"]),(1,2))
            self.assertEqual(row["script_size_limit"],"file")
            self.assertEqual(row["image_fetch"],dict(progressive=True,requests=2,http_200=1,
                                                    failures={"timeout":1},denied_statuses={}))
            self.assertEqual((row["image_nodes"],row["image_runs"],row["loaded_image_runs"]),(2,2,1))
            self.assertEqual(row["linked_images"],1)
            self.assertFalse(row["playback_verified"])
            self.assertNotIn("private",repr(row))

    def test_player_sites_never_send_a_page_to_native_capture(self):
        session = SimpleNamespace(listener_errors=0, tree=SimpleNamespace(dom=[]))
        page = dict(javascript=True, scriptErrors=0, images={},
                    runs=[dict(kind="text",data="private",videoURL="unverified")])
        for name in ("pornhub","youtube"):
            with self.subTest(name=name), patch.object(probe,"TemporaryDirectory") as tmp:
                row = dict(name=name,captured=False)
                probe.snapshot(row,session,page)
                tmp.assert_not_called()
                self.assertFalse(row["captured"])
                self.assertEqual(row["capture_policy"],"technical-only")
                self.assertNotIn("private",repr(row))
