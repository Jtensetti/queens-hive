"""The object URL alone grants neither bytes nor playback."""
from base64 import b64decode
from contextlib import closing, contextmanager
import unittest
from unittest.mock import patch

from test_media import BASE, ENGINE
from test_media_source_host import clip
from browser import Session
from transport import Reply


class MediaSourceTests(unittest.TestCase):
    @contextmanager
    def open(self, script, policies=(), controls=True):
        control = " controls" if controls else ""
        html = "<video"+control+"""></video><button>Play</button><script>
            const v=document.querySelector("video"), m=new MediaSource(), url=URL.createObjectURL(m);
            const mime='video/mp4; codecs="avc1.42E01E, mp4a.40.2"';
            const bytes=new Uint8Array(BYTES);
            document.querySelector("button").onclick=()=>v.play().then(
                ()=>document.title="playing",e=>document.title=e.name);
        """.replace("BYTES",str(list(clip())))+script+"</script>"
        reply = Reply(html,BASE,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=reply) as doc, patch("media.fetch") as film, \
                patch("assets.fetch") as asset, closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(page["scriptErrors"],0)
            self.assertNotIn("mediaAction",page)
            button, = [r["target"] for r in page["runs"] if r["data"]=="Play"]
            yield session, page, button
            doc.assert_called_once()
            film.assert_not_called()
            asset.assert_not_called()

    def test_reader_chunks_reach_the_player_only_after_end_and_click(self):
        with self.open("""
            m.onsourceopen=()=>{
                const b=m.addSourceBuffer(mime);
                const parts=[bytes.subarray(0,16),bytes.subarray(16)];
                const append=async()=>{
                    if (!parts.length) return m.endOfStream();
                    let chunks=0;
                    for await (const value of new Response(parts.shift()).body) {
                        chunks++;
                        b.appendBuffer(value);
                        value.fill(0);
                    }
                    if (chunks!==1) throw new Error();
                };
                b.onupdateend=append;
                append();
            };
            v.src=url;
        """) as (session,page,button):
            source=page["mediaSource"]
            self.assertEqual(b64decode(source["data"],validate=True),clip())
            request=session.click(button,pointer=True)
            self.assertEqual(request["mediaAction"]["videoURL"],source["videoURL"])
            self.assertNotEqual(request["title"],"playing")

    def test_exact_view_bytes_and_play_ack(self):
        with self.open("""
            const log=[m.readyState];
            m.onsourceopen=()=>{
                URL.revokeObjectURL(url);
                const b=m.addSourceBuffer(mime);
                log.push(m.readyState,m.sourceBuffers[0]===b,b instanceof SourceBuffer);
                b.onupdatestart=()=>log.push("start",b.updating);
                b.onupdate=()=>log.push("update",b.updating);
                let n=0;
                b.onupdateend=()=>{
                    log.push("end",b.updating);
                    if (++n===2) return m.endOfStream();
                    const part=new DataView(bytes.buffer,16);
                    Object.defineProperty(part,"byteOffset",{value:0});
                    b.appendBuffer(part);
                    bytes.fill(0);
                };
                b.appendBuffer(bytes.slice(0,16).buffer);
            };
            m.onsourceended=()=>document.title=log.concat(m.readyState).join("/");
            v.src=url;
        """) as (session,page,button):
            cycle = "start/true/update/false/end/false/"
            self.assertEqual(page["title"],"closed/open/true/true/"+cycle*2+"ended")
            self.assertEqual(b64decode(page["mediaSource"]["data"],validate=True),clip())
            request = session.click(button,pointer=True)
            self.assertEqual(request["title"],page["title"])
            action = request["mediaAction"]
            self.assertEqual(action["videoURL"],page["mediaSource"]["videoURL"])
            result = session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,
                                             active=True,paused=False,currentTime=.2))
            self.assertEqual(result["title"],"playing")

    def test_visible_custom_control_plays_the_exact_completed_source(self):
        with self.open("""
            m.onsourceopen=()=>{
                const b=m.addSourceBuffer(mime);
                b.onupdateend=()=>m.endOfStream();
                b.appendBuffer(bytes);
            };
            v.src=url;
        """, controls=False) as (session,page,button):
            source = page["mediaSource"]
            self.assertEqual(b64decode(source["data"],validate=True),clip())
            request = session.click(button,pointer=True)
            action = request["mediaAction"]
            self.assertEqual(action["videoURL"],source["videoURL"])
            result = session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,
                                             active=True,paused=False,currentTime=.2))
            self.assertEqual(result["title"],"playing")

    def test_invalid_transitions_and_budget_do_not_replace_bytes(self):
        with self.open("""
            const errors=[];
            function check(f) { try { f(); errors.push("ok"); } catch(e) { errors.push(e.name); } }
            check(()=>new SourceBuffer());
            check(()=>m.addSourceBuffer(mime));
            check(()=>URL.createObjectURL({}));
            m.onsourceopen=()=>{
                check(()=>m.addSourceBuffer("video/webm"));
                const b=m.addSourceBuffer(mime);
                check(()=>m.addSourceBuffer(mime));
                check(()=>b.appendBuffer({length:5}));
                check(()=>b.appendBuffer(new Uint8Array(524289)));
                b.appendBuffer(bytes);
                check(()=>b.appendBuffer(bytes));
                check(()=>m.endOfStream());
                b.onupdateend=()=>{
                    check(()=>b.appendBuffer(new Uint8Array(524288)));
                    m.endOfStream();
                    check(()=>b.appendBuffer(bytes));
                    document.title=errors.join("/");
                };
            };
            v.src=url;
        """) as (_,page,_button):
            self.assertEqual(page["title"],"TypeError/InvalidStateError/TypeError/NotSupportedError/"
                             "QuotaExceededError/TypeError/QuotaExceededError/InvalidStateError/"
                             "InvalidStateError/QuotaExceededError/InvalidStateError")
            self.assertEqual(b64decode(page["mediaSource"]["data"]),clip())

    def test_incomplete_replaced_or_revoked_sources_cannot_play(self):
        for setup,done in [
                ("URL.revokeObjectURL(url);",""),
                ("",""), ("",'m.endOfStream("decode")'),
                ("","m.endOfStream(); v.removeAttribute('src');"),
                ("","m.endOfStream(); v.src='blob:https://example.test/qh-mse-2';"),
                ("","m.endOfStream(); v.remove(); document.body.appendChild(v);")]:
            script = setup+"""
                m.onsourceopen=()=>{
                    const b=m.addSourceBuffer(mime);
                    b.onupdateend=()=>{ DONE };
                    b.appendBuffer(bytes);
                };
                v.src=url;
            """.replace("DONE",done)
            with self.subTest(setup=setup,done=done), self.open(script) as (session,page,button):
                self.assertNotIn("mediaSource",page)
                self.assertFalse(any("videoURL" in r for r in page["runs"]))
                click = session.click(button,pointer=True)
                self.assertNotIn("mediaAction",click)
                # A selected but unfinished source reaches the host and is
                # rejected there. A missing selection is denied in the realm.
                unfinished = not setup and done in ("",'m.endOfStream("decode")')
                self.assertEqual(click["title"],"NotSupportedError" if unfinished else "NotAllowedError")

    def test_select_and_play_in_one_click_still_requires_the_completed_source(self):
        for changed in (False,True):
            script = """
                m.onsourceopen=()=>{
                    const b=m.addSourceBuffer(mime);
                    b.onupdateend=()=>{ m.endOfStream(); REPLACE };
                    b.appendBuffer(bytes);
                };
                document.querySelector("button").onclick=()=>{
                    v.src=url;
                    document.title="pending";
                    v.play().then(()=>document.title="playing",()=>document.title="rejected");
                };
            """.replace("REPLACE","v.removeAttribute('src');" if changed else "")
            with self.subTest(changed=changed), self.open(script) as (session,page,button):
                self.assertNotIn("mediaSource",page)
                request = session.click(button,pointer=True)
                if changed:
                    self.assertNotIn("mediaAction",request)
                    self.assertEqual(request["title"],"rejected")
                else:
                    self.assertEqual(request["title"],"pending")
                    self.assertEqual(request["mediaAction"]["videoURL"],request["mediaSource"]["videoURL"])
                    self.assertEqual(b64decode(request["mediaSource"]["data"]),clip())

    def test_removed_video_cannot_take_the_pending_source(self):
        with self.open("""
            const old=document.createElement("video"), other=new MediaSource();
            document.body.appendChild(old);
            old.src=URL.createObjectURL(other);
            old.remove();
            m.onsourceopen=()=>{
                const b=m.addSourceBuffer(mime);
                b.onupdateend=()=>m.endOfStream();
                b.appendBuffer(bytes);
            };
            m.onsourceended=()=>document.title=other.readyState+"|"+m.readyState;
            v.src=url;
        """) as (_,page,_button):
            self.assertEqual(page["title"],"closed|ended")
            self.assertEqual(b64decode(page["mediaSource"]["data"]),clip())

    def test_attach_after_a_detached_selection_task(self):
        with self.open("""
            const late=document.createElement("video");
            late.controls=true;
            late.src=url;
            m.onsourceopen=()=>{
                const b=m.addSourceBuffer(mime);
                b.onupdateend=()=>m.endOfStream();
                b.appendBuffer(bytes);
            };
            document.querySelector("button").onclick=()=>{
                document.title=m.readyState;
                document.body.appendChild(late);
            };
        """) as (session,page,button):
            self.assertNotIn("mediaSource",page)
            clicked=session.click(button,pointer=True)
            self.assertEqual(clicked["title"],"closed")
            self.assertEqual(b64decode(clicked["mediaSource"]["data"]),clip())

    def test_meta_policy_after_append_cancels_the_proposal(self):
        with self.open("""
            m.onsourceopen=()=>{
                const b=m.addSourceBuffer(mime);
                b.onupdateend=()=>{
                    m.endOfStream();
                    const meta=document.createElement("meta");
                    meta.setAttribute("http-equiv","Content-Security-Policy");
                    meta.setAttribute("content","media-src 'none'");
                    document.head.appendChild(meta);
                    meta.remove();
                    document.title="restricted";
                };
                b.appendBuffer(bytes);
            };
            v.src=url;
        """) as (session,page,button):
            self.assertEqual(page["title"],"restricted")
            self.assertNotIn("mediaSource",page)
            self.assertNotIn("mediaAction",session.click(button,pointer=True))

    def test_unsupported_tracks_are_not_advertised(self):
        with self.open("""
            document.title=[mime,'audio/mp4; codecs="mp4a.40.2"','video/webm',
                'video/mp4; codecs="av01.0.04M.08"','application/vnd.apple.mpegurl']
                .map(type=>MediaSource.isTypeSupported(type)).join(",");
        """) as (_,page,_button):
            self.assertEqual(page["title"],"true,false,false,false,false")
