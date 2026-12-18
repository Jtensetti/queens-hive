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

    def test_script_play_never_resolves_before_native_playback_acknowledgement(self):
        markup = """<audio controls src="tone.m4a"></audio><button>Start</button><script>
            const sound=document.querySelector("audio");
            sound.addEventListener("seeked",()=>document.title=sound.paused+"|"+sound.currentTime);
            document.querySelector("button").addEventListener("click",()=>{
                document.title="pending";
                sound.play().then(()=>{
                    document.title="resolved";
                    sound.pause();
                    sound.currentTime=1;
                },()=>document.title="rejected");
            });
        </script>"""
        reply = Reply(markup,BASE,"text/html","","","",False,())
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            target, = [r["target"] for r in page["runs"] if r["data"]=="Start"]
            audio, = [ref for ref,tag,_,_ in session.tree.dom if tag=="audio"]
            result = session.click(target)
            self.assertEqual(result["mediaAction"],dict(id=1,node=audio,operation="play",
                                                        audioURL=BASE+"tone.m4a"))
            self.assertEqual(result["title"],"pending")
            stale = session.media_ack(dict(op="mediaAck",id=9,ok=True,active=True,
                                           paused=False,currentTime=.2))
            self.assertNotIn("mediaAction",stale)
            self.assertEqual(stale["title"],"pending")
            paused = session.media_ack(dict(op="mediaAck",id=1,ok=True,active=True,
                                            paused=False,currentTime=.2))
            self.assertEqual(paused["mediaAction"],dict(id=2,node=audio,operation="pause",
                                                        audioURL=BASE+"tone.m4a"))
            self.assertEqual(paused["title"],"resolved")
            seek = session.media_ack(dict(op="mediaAck",id=2,ok=True,active=True,
                                          paused=True,currentTime=.3))
            self.assertEqual(seek["mediaAction"],dict(id=3,node=audio,operation="seek",
                                                      audioURL=BASE+"tone.m4a",currentTime=1))
            done = session.media_ack(dict(op="mediaAck",id=3,ok=True,active=True,
                                          paused=True,currentTime=1.02))
            fetch.assert_not_called()
        self.assertEqual((done["javascript"],done["scriptErrors"],done["title"]),
                         ("active",0,"true|1.02"))
        self.assertNotIn("mediaAction",done)
        self.assertEqual([r["audioURL"] for r in done["runs"] if r.get("audioURL")],
                         [BASE+"tone.m4a"])

    def test_script_play_rejects_native_failure_and_changed_source(self):
        for mutation in ("",'sound.src="other.m4a";'):
            with self.subTest(mutation=bool(mutation)):
                markup = f'''<audio controls src="tone.m4a"></audio><button>Start</button><script>
                    const sound=document.querySelector("audio");
                    document.querySelector("button").addEventListener("click",()=>{{
                        document.title="pending";
                        sound.play().then(()=>document.title="resolved",()=>document.title="rejected");
                        {mutation}
                    }});
                </script>'''
                reply = Reply(markup,BASE,"text/html","","","",False,())
                with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                        closing(Session(BASE,"compatible",ENGINE)) as session:
                    page = session.render()
                    target, = [r["target"] for r in page["runs"] if r["data"]=="Start"]
                    result = session.click(target)
                    if not mutation:
                        action = result["mediaAction"]
                        result = session.media_ack(dict(op="mediaAck",id=action["id"],ok=False,
                                                        active=False,paused=True,currentTime=0))
                    fetch.assert_not_called()
                self.assertEqual((result["title"],result["scriptErrors"]),("rejected",0))
                self.assertNotIn("mediaAction",result)

    def test_only_direct_host_activation_can_request_script_audio(self):
        programs = {
            "startup": 'tryPlay();',
            "promise": 'Promise.resolve().then(tryPlay);',
            "timer": 'setTimeout(tryPlay,0);',
            "programmatic-click": '''inner.addEventListener("click",tryPlay);
                outer.addEventListener("click",()=>inner.click());'''
        }
        for name,program in programs.items():
            with self.subTest(name=name):
                markup = f'''<audio controls src="tone.m4a"></audio>
                    <button id="outer">Outer</button><button id="inner">Inner</button><script>
                    const sound=document.querySelector("audio"),outer=document.querySelector("#outer"),
                          inner=document.querySelector("#inner");
                    const tryPlay=()=>sound.play().then(()=>document.title="resolved",
                                                        ()=>document.title="rejected");
                    {program}
                    </script>'''
                reply = Reply(markup,BASE,"text/html","","","",False,())
                with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                        closing(Session(BASE,"compatible",ENGINE)) as session:
                    page = session.render()
                    target, = [r["target"] for r in page["runs"] if r["data"]=="Outer"]
                    result = session.click(target)
                    fetch.assert_not_called()
                self.assertNotIn("mediaAction",result)
                self.assertNotEqual(result["title"],"resolved")

    def test_external_stop_updates_only_the_acknowledged_audio(self):
        markup = '''<audio controls src="tone.m4a"></audio><button>Start</button><script>
            const sound=document.querySelector("audio");
            sound.addEventListener("pause",()=>document.title=sound.paused+"|"+sound.currentTime);
            document.querySelector("button").addEventListener("click",()=>sound.play());
        </script>'''
        reply = Reply(markup,BASE,"text/html","","","",False,())
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            target, = [r["target"] for r in page["runs"] if r["data"]=="Start"]
            action = session.click(target)["mediaAction"]
            session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,active=True,
                                   paused=False,currentTime=.2))
            stopped = session.media_state(dict(op="mediaState",node=action["node"],
                audioURL=action["audioURL"],reason="close",active=False,
                paused=True,currentTime=.7))
            stale = session.media_state(dict(op="mediaState",node=action["node"],
                audioURL=action["audioURL"],reason="close",active=False,
                paused=True,currentTime=1))
            fetch.assert_not_called()
        self.assertEqual(stopped["title"],"true|0.7")
        self.assertEqual(stale["title"],"true|0.7")

    def test_native_state_serializes_before_the_next_audio_ack(self):
        markup = '''<audio controls src="a.m4a"></audio><audio controls src="b.m4a"></audio>
            <button id="a">A</button><button id="b">B</button><script>
            const sounds=document.querySelectorAll("audio");
            document.querySelector("#a").addEventListener("click",()=>sounds[0].play());
            document.querySelector("#b").addEventListener("click",()=>sounds[1].play());
        </script>'''
        reply = Reply(markup,BASE,"text/html","","","",False,())
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            buttons = {r["data"]:r["target"] for r in page["runs"] if r["data"] in ("A","B")}
            first = session.click(buttons["A"])["mediaAction"]
            session.media_ack(dict(op="mediaAck",id=first["id"],ok=True,active=True,
                                   paused=False,currentTime=.2))
            second = session.click(buttons["B"])["mediaAction"]
            session.media_state(dict(op="mediaState",node=first["node"],
                audioURL=first["audioURL"],reason="close",active=False,
                paused=True,currentTime=.4))
            self.assertEqual(session.pending_media["id"],second["id"])
            settled = session.media_ack(dict(op="mediaAck",id=second["id"],ok=False,
                                             active=False,paused=True,currentTime=0))
            fetch.assert_not_called()
        self.assertNotIn("mediaAction",settled)

    def test_native_controls_update_dom_and_keep_only_live_playback(self):
        markup = '''<audio controls src="tone.m4a"></audio><button>Start</button><script>
            const sound=document.querySelector("audio"), events=[];
            for (const name of ["play","playing","pause","timeupdate","seeked","ended"])
                sound.addEventListener(name,()=>{ events.push(name); document.title=events.join("|"); });
            sound.addEventListener("pause",()=>sound.currentTime=1,{once:true});
            document.querySelector("button").addEventListener("click",()=>sound.play());
        </script>'''
        reply = Reply(markup,BASE,"text/html","","","",False,())
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            target, = [r["target"] for r in page["runs"] if r["data"]=="Start"]
            play = session.click(target)["mediaAction"]
            session.media_ack(dict(op="mediaAck",id=play["id"],ok=True,active=True,
                                   paused=False,currentTime=.2))
            paused = session.media_state(dict(op="mediaState",node=play["node"],
                audioURL=play["audioURL"],reason="pause",active=True,
                paused=True,currentTime=.6))
            queued = paused["mediaAction"]
            self.assertEqual((queued["operation"],queued["currentTime"]),("seek",1))
            session.media_ack(dict(op="mediaAck",id=queued["id"],ok=True,active=True,
                                   paused=True,currentTime=1))
            sought = session.media_state(dict(op="mediaState",node=play["node"],
                audioURL=play["audioURL"],reason="seek",active=True,
                paused=True,currentTime=1.5))
            resumed = session.media_state(dict(op="mediaState",node=play["node"],
                audioURL=play["audioURL"],reason="play",active=True,
                paused=False,currentTime=1.7))
            ended = session.media_state(dict(op="mediaState",node=play["node"],
                audioURL=play["audioURL"],reason="end",active=True,
                paused=True,currentTime=2))
            self.assertIsNotNone(session.active_media)
            closed = session.media_state(dict(op="mediaState",node=play["node"],
                audioURL=play["audioURL"],reason="close",active=False,
                paused=True,currentTime=2))
            self.assertIsNone(session.active_media)
            fetch.assert_not_called()
        self.assertIn("seeked",sought["title"])
        self.assertIn("playing",resumed["title"])
        self.assertIn("ended",ended["title"])
        self.assertEqual(closed["title"],ended["title"]+"|timeupdate")

    def test_audio_current_time_rejects_values_beyond_native_bound(self):
        markup = '''<audio controls src="tone.m4a"></audio><button>Seek</button><script>
            const sound=document.querySelector("audio");
            document.querySelector("button").addEventListener("click",()=>{
                try { sound.currentTime=86401; document.title="accepted"; }
                catch (error) { document.title=error.name; }
            });
        </script>'''
        reply = Reply(markup,BASE,"text/html","","","",False,())
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            target, = [r["target"] for r in page["runs"] if r["data"]=="Seek"]
            result = session.click(target)
            fetch.assert_not_called()
        self.assertEqual(result["title"],"TypeError")
        self.assertNotIn("mediaAction",result)

    def test_audio_factory_selects_once_and_waits_for_a_visible_user_action(self):
        markup = """<button>Listen</button><script>
            for (const invalid of [()=>Audio(), ()=>new HTMLAudioElement(), ()=>new Audio(Symbol())]) {
                try { invalid(); throw 1 } catch(e) { if (!(e instanceof TypeError)) throw e }
            }
            const blank=new Audio();
            if (blank.hasAttribute("src") || blank.getAttribute("preload")!=="auto") throw 2;
            blank.preload="NoNe";
            if (blank.preload!=="none" || blank.getAttribute("preload")!=="NoNe") throw 2;
            let calls=0;
            const sound=new Audio({toString(){ calls++; return "speech.m4a" }});
            if (calls!==1 || sound.isConnected || sound.currentSrc || sound.preload!=="auto" ||
                !(sound instanceof Audio) || !(sound instanceof HTMLAudioElement) ||
                sound.ownerDocument!==document) throw 3;
            sound.controls=true;
            sound.addEventListener("loadstart",()=>document.title=sound.currentSrc);
            document.body.append(sound);
            let denied=false;
            sound.play().catch(e=>{denied=e.name==="NotAllowedError"});
            document.querySelector("button").onclick=()=>{
                if (denied) sound.play().then(()=>document.title="playing");
            };
        </script>"""
        reply = Reply(markup,BASE,"text/html","","","",False,())
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual((page["scriptErrors"],page["title"]),(0,BASE+"speech.m4a"))
            self.assertNotIn("mediaAction",page)
            button, = [r for r in page["runs"] if r["data"]=="Listen"]
            audio, = [r for r in page["runs"] if r.get("audioURL")]
            clicked = session.click(button["target"],pointer=True)
            self.assertEqual(clicked["mediaAction"],dict(id=1,node=audio["node"],operation="play",
                                                         audioURL=BASE+"speech.m4a"))
            self.assertNotEqual(clicked["title"],"playing")
            started=session.media_ack(dict(op="mediaAck",id=1,ok=True,active=True,paused=False,currentTime=.2))
            self.assertEqual(started["title"],"playing")
            fetch.assert_not_called()

    def test_audio_factory_keeps_source_restrictions(self):
        markup = '<script>const a=new Audio("speech.m4a");a.controls=true;document.body.append(a)</script>'
        self.assertEqual(len(self.render(markup)),1)
        self.assertEqual(self.render(markup,("media-src 'none'",)),[])
        for src in ("//other.test/sound.m4a","data:audio/mp4,bytes","bad.mp3","file:///audio.m4a"):
            self.assertEqual(self.render(markup.replace("speech.m4a",src)),[])

    def test_script_selects_audio_after_click_without_fetching_or_pretending_to_play(self):
        markup = """<button>Choose</button><script>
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
                document.title="selected|";
            });
        </script>"""
        reply = Reply(markup,BASE,"text/html","","","",False,())
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetch, \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            target, = [r["target"] for r in page["runs"] if r["data"]=="Choose"]
            selected = session.click(target)
            fetch.assert_not_called()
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
