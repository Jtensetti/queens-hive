from contextlib import closing
from http.server import ThreadingHTTPServer
from io import BytesIO
import struct
import threading
import unittest
from unittest.mock import patch

from test_media import BASE, ENGINE
from test_progressive_transport import LAST, PREFIX, MediaHandler
import test_transport
from browser import Session
from media import MovieWriter, download
from transport import Reply, ResponseRejected


class AudioControls(unittest.TestCase):
    def render(self, markup, policies=()):
        reply = Reply(markup,BASE,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            fetch.assert_not_called()
            return [r for r in page["runs"] if r.get("audioURL") or r.get("videoURL")]

    def test_aac_selection_is_separate_from_video(self):
        runs = self.render("""<audio controls muted aria-label="Uppläsning">
            <source type='audio/mp4; codecs="avc1.42E01E"' src="wrong.mp4">
            <source type='video/mp4' src="video.mp4">
            <source type='audio/mp4; codecs="mp4a.40.2"' src="speech">
            </audio><video src="movie.mp4"></video>""")
        sound, movie = runs
        self.assertEqual(sound["audioURL"], BASE+"speech")
        self.assertEqual(sound["data"], "Spela ljud, Uppläsning")
        self.assertTrue(sound["audioMuted"])
        self.assertNotIn("videoURL",sound)
        self.assertEqual(movie["data"], "Spela video")
        self.assertNotIn("audioURL",movie)

    def test_restricted_or_inactive_audio_is_not_actionable(self):
        clip = '<audio controls src="speech.m4a"></audio>'
        self.assertEqual(self.render(clip)[0]["audioURL"],BASE+"speech.m4a")
        self.assertEqual(self.render(clip,("media-src 'none'",)),[])
        for change in ("autoplay","controls hidden","controls inert"):
            self.assertEqual(self.render(clip.replace("controls",change)),[])
        for url in ("//other.test/a.m4a","data:audio/mp4,bytes","bad.mp3","file:///x.m4a"):
            self.assertEqual(self.render(clip.replace("speech.m4a",url)),[])
        self.assertEqual(len(self.render(clip*17)),16)

    def test_script_selects_audio_after_click_without_fetching_or_pretending_to_play(self):
        preamble = "function setLabel(value){window.selectedLabel=value.label}"
        config = r'setLabel({"label":"\u0073elected|"});'
        action = """
            const button=document.querySelector("button");
            button.addEventListener("click",()=>{
                const sound=document.createElement("audio");
                if (!(sound instanceof HTMLMediaElement) || !(sound instanceof HTMLAudioElement) ||
                    sound instanceof HTMLVideoElement) throw 1;
                if (sound.canPlayType('audio/mp4; codecs="mp4a.40.2"')!=="probably" ||
                    sound.canPlayType('video/mp4; codecs="avc1.42E01E"')!=="") throw 2;
                sound.controls=true;
                sound.muted=true;
                sound.addEventListener("loadstart",()=>document.title+=sound.currentSrc);
                sound.src="stale.m4a";
                sound.setAttribute("src","speech.m4a");
                document.body.append(sound);
                if (sound.currentSrc!=="") throw 3;
                document.title=window.selectedLabel;
            });
        """
        markup = (f"<script>{preamble}</script><script>{config}</script>"
                  f"<button>Choose</button><script>{action}</script>")
        budget = sum(len(source.encode("utf-8")) for source in (preamble,config,action))-4
        reply = Reply(markup,BASE,"text/html","","","",False,())
        with patch("script.MAX_SCRIPT_BYTES",budget), patch("browser.fetch",return_value=reply), \
                patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(session.initializer_bytes_saved,5)
            target, = [r["target"] for r in page["runs"] if r["data"]=="Choose"]
            selected = session.click(target)
            fetch.assert_not_called()
            self.assertEqual(session.listener_errors,0)
        self.assertEqual((selected["javascript"],selected["scriptErrors"],selected["title"]),
                         ("active",0,"selected|"+BASE+"speech.m4a"))
        sound, = [r for r in selected["runs"] if r.get("audioURL")]
        self.assertEqual((sound["audioURL"],sound["audioMuted"]),(BASE+"speech.m4a",True))

    def test_same_origin_binary_audio_and_progress_over_tls(self):
        test_transport.TLS.setUpClass.__func__(type(self))
        body = PREFIX + LAST + b"\xff"
        release = threading.Event()
        class Progress(BytesIO):
            def flush(self):
                release.set()

        class Sound(MediaHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type","audio/mp4")
                self.send_header("Content-Length",str(len(body)))
                self.send_header("Connection","close")
                self.end_headers()
                if self.path == "/growing":
                    self.wfile.write(PREFIX)
                    if release.wait(2):
                        self.wfile.write(body[len(PREFIX):])
                else:
                    self.wfile.write(body)

        with ThreadingHTTPServer(("127.0.0.1",0),Sound) as server:
            context = test_transport.TLS.server_context(self,"X25519")
            server.socket = context.wrap_socket(server.socket,server_side=True)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            base = f"https://localhost:{server.server_port}/"
            args = (base,base+"clip.m4a","compatible",self.cert)
            try:
                self.assertEqual(download(*args,audio=True),body)
                writer = MovieWriter(ENGINE,BytesIO(),Progress())
                self.assertEqual(download(base,base+"growing","compatible",self.cert,
                                          audio=True,stream=writer),b"")
                self.assertEqual(writer.output.getvalue(),body)
                self.assertEqual(writer.progress.getvalue(),struct.pack(">II",len(body),len(PREFIX)))
                with self.assertRaises(ResponseRejected) as error:
                    download(*args)
                self.assertEqual(error.exception.phase,"media-type")
            finally:
                server.shutdown()
