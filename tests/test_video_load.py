"""Only an eligible user gesture can request native playback."""
from contextlib import closing, contextmanager
import unittest
from unittest.mock import patch

from test_media import BASE, ENGINE
from browser import Session
from transport import Reply


class VideoLoad(unittest.TestCase):
    @contextmanager
    def open(self, body, policies=(), width=390):
        page = Reply(body,BASE,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=page) as document, patch("media.fetch") as film, \
                patch("assets.fetch") as asset, closing(Session(BASE,"compatible",ENGINE,width=width)) as session:
            yield session
            document.assert_called_once()
            film.assert_not_called()
            asset.assert_not_called()

    def test_script_seek_reports_progress_only_for_its_bound_player(self):
        for kind,name in [("audio","tone.m4a"),("video","clip.mp4")]:
            for accepted in (True,False):
                element=f'<{kind} controls src="{name}"></{kind}>'
                body=element*2+"""<button>Start</button><button>Check</button><script>
                    const [other,player]=document.querySelectorAll("audio,video");
                    const [start,check]=document.querySelectorAll("button");
                    const events=[];
                    const record=kind=>{
                        events.push(kind+":"+player.seeking+":"+other.seeking);
                        document.title=events.join("|");
                    };
                    start.onclick=()=>player.play().then(()=>{
                        player.pause();
                        player.currentTime=2;
                        record("request");
                    });
                    player.onseeking=()=>record("seeking");
                    player.onseeked=()=>record("seeked");
                    check.onclick=()=>record("check");
                </script>"""
                with self.subTest(kind=kind,accepted=accepted), self.open(body) as session:
                    start,check=[r["target"] for r in session.render()["runs"] if r["data"] in ("Start","Check")]
                    play=session.click(start)["mediaAction"]
                    def ack(i,paused,time,ok=True):
                        return session.media_ack(dict(op="mediaAck",id=i,ok=ok,active=True,
                                                      paused=paused,currentTime=time))
                    page=ack(play["id"],False,.25)
                    pending="request:true:false|seeking:true:false"
                    self.assertEqual(page["title"],pending)
                    pause=page["mediaAction"]
                    self.assertEqual(pause["operation"],"pause")
                    action=ack(pause["id"],True,.3)["mediaAction"]
                    self.assertEqual((action["operation"],action["currentTime"]),("seek",2))
                    self.assertEqual(ack(pause["id"],True,.3)["title"],pending)
                    done=ack(action["id"],True,2 if accepted else .3,accepted)
                    expected=pending+("|seeked:false:false" if accepted else "")
                    self.assertEqual(done["title"],expected)
                    self.assertEqual(session.click(check)["title"],expected+"|check:false:false")
                    self.assertEqual(session.listener_errors,0)

    def test_queued_seeks_settle_only_the_last_pending_position(self):
        body="""<video controls src="clip.mp4"></video><button>Play</button><script>
            const v=document.querySelector("video");
            document.title="idle";
            try {v.currentTime=1;} catch(e) {if (v.seeking!==false) throw 1;}
            v.onseeking=()=>document.title+="|pending";
            v.onseeked=()=>document.title+="|done:"+v.currentTime;
            document.querySelector("button").onclick=()=>v.play().then(()=>{
                v.currentTime=1;
                v.currentTime=3;
            });
        </script>"""
        with self.open(body) as session:
            page=session.render()
            self.assertEqual((page["title"],page["scriptErrors"]),("idle",0))
            button,=[r["target"] for r in page["runs"] if r["data"]=="Play"]
            def ack(action,time):
                return session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,active=True,
                                              paused=False,currentTime=time))
            first=ack(session.click(button)["mediaAction"],.5)
            self.assertEqual((first["title"],first["mediaAction"]["currentTime"]),("idle|pending",1))
            second=ack(first["mediaAction"],1)
            self.assertEqual((second["title"],second["mediaAction"]["currentTime"]),("idle|pending",3))
            self.assertEqual(ack(second["mediaAction"],3)["title"],"idle|pending|done:3")
            self.assertEqual(session.listener_errors,0)

    def test_video_uses_only_the_clicked_control_and_observed_playback(self):
        html = """<video controls muted><source src="clip.mp4" type="video/mp4"></video>
        <button>Watch</button><script>
            const v=document.querySelector("video");
            v.addEventListener("pause",()=>document.title="paused");
            v.addEventListener("seeked",()=>document.title=v.paused+"|"+v.currentTime);
            document.querySelector("button").onclick=()=>{
                document.title="waiting";
                v.play().then(()=>{document.title="started";v.pause();v.currentTime=1},
                              ()=>document.title="denied");
            };
        </script>"""
        with self.open(html) as session:
            initial=session.render()
            target,=[r["target"] for r in initial["runs"] if r["data"]=="Watch"]
            page=session.click(target,pointer=True)
            clip,=[r for r in page["runs"] if r.get("videoURL")]
            self.assertTrue(clip["videoMuted"])
            video=dict(node=clip["node"],videoURL=BASE+"clip.mp4")
            self.assertEqual(page["title"],"waiting")
            self.assertEqual(page["mediaAction"],dict(id=1,operation="play",**video))
            def ack(i,paused,seconds):
                return session.media_ack(dict(op="mediaAck",id=i,ok=True,active=True,
                                              paused=paused,currentTime=seconds))
            self.assertEqual(ack(9,False,.5)["title"],"waiting")
            started=ack(1,False,.25)
            self.assertEqual(started["title"],"started")
            self.assertEqual(started["mediaAction"],dict(id=2,operation="pause",**video))
            paused=ack(2,True,.3)
            self.assertEqual(paused["title"],"paused")
            self.assertEqual(paused["mediaAction"],dict(id=3,operation="seek",currentTime=1,**video))
            self.assertEqual(ack(3,True,1)["title"],"true|1")
            state=dict(op="mediaState",reason="seek",active=True,paused=True,currentTime=2)
            wrong=session.media_state(dict(state,node=clip["node"],audioURL=video["videoURL"]))
            self.assertEqual(wrong["title"],"true|1")
            with self.assertRaises(ValueError):
                session.media_state(dict(state,audioURL=video["videoURL"],**video))
            self.assertEqual(session.media_state(dict(state,**video))["title"],"true|2")
            session.media_state(dict(state,**video,reason="close",active=False))
            self.assertIsNone(session.active_media)

    def test_replay_button_observes_native_end_and_resets_on_restart(self):
        for tag,src in (("video","clip.mp4"), ("audio","tone.m4a")):
            html=f"""<{tag} controls src="{src}"></{tag}><button>Play</button>
            <script>
                const m=document.querySelector("{tag}"), button=document.querySelector("button");
                m.onended=()=>{{ if (m.ended && m.paused) button.textContent="Replay"; }};
                m.onplay=()=>{{ if (!m.ended) button.textContent="Pause"; }};
                m.onseeked=()=>{{ if (m.ended===false) button.textContent="Play"; }};
                m.dispatchEvent(new Event("ended"));
                button.onclick=()=>m.play();
            </script>"""
            with self.subTest(tag=tag), self.open(html) as session:
                def start(page,label):
                    target,=[r["target"] for r in page["runs"] if r["data"]==label]
                    action=session.click(target,pointer=True)["mediaAction"]
                    playing=session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,
                                                   active=True,paused=False,currentTime=.2))
                    self.assertIn("Pause",[r["data"] for r in playing["runs"]])
                    return dict(op="mediaState",node=action["node"],active=True,paused=True,
                                **{tag+"URL":action[tag+"URL"]})
                state=start(session.render(),"Play")
                paused=session.media_state(dict(state,reason="pause",currentTime=.7))
                self.assertNotIn("Replay",[r["data"] for r in paused["runs"]])
                ended=session.media_state(dict(state,reason="end",currentTime=2))
                again=start(ended,"Replay")
                session.media_state(dict(again,reason="end",currentTime=2))
                sought=session.media_state(dict(again,reason="seek",currentTime=0))
                self.assertIn("Play",[r["data"] for r in sought["runs"]])

    def test_next_source_does_not_inherit_the_previous_clips_end_or_time(self):
        for tag,src in (("video","clip.mp4"), ("audio","tone.m4a")):
            html=f"""<{tag} controls src="{src}"></{tag}><button>Play</button>
            <script>
                const m=document.querySelector("{tag}");
                document.querySelector("button").onclick=()=>m.play();
                m.onended=()=>{{ if (m.ended) m.src="next-{src}"; }};
                m.onloadstart=m.ontimeupdate=()=>document.title=[m.ended,m.paused,m.currentTime].join("|");
            </script>"""
            with self.subTest(tag=tag), self.open(html) as session:
                target,=[r["target"] for r in session.render()["runs"] if r["data"]=="Play"]
                action=session.click(target,pointer=True)["mediaAction"]
                session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,
                                       active=True,paused=False,currentTime=.2))
                old=dict(op="mediaState",node=action["node"],currentTime=4,paused=True,
                         **{tag+"URL":action[tag+"URL"]})
                page=session.media_state(dict(old,reason="end",active=True))
                self.assertIn(BASE+"next-"+src,[r.get(tag+"URL") for r in page["runs"]])
                self.assertEqual(page["title"],"false|true|0")
                self.assertNotIn("mediaAction",page)
                closed=session.media_state(dict(old,reason="close",active=False))
                self.assertEqual(closed["title"],page["title"])
                self.assertIsNone(session.active_media)

    def test_select_and_play_in_one_click_waits_for_the_selected_source(self):
        for tag,src in (("video","clip.mp4"), ("audio","tone.m4a")):
            for select in ("m.src", "m.firstElementChild.src"):
                html = f"""<{tag} controls><source></{tag}><button>Play</button>
                <script>
                const m=document.querySelector("{tag}");
                m.addEventListener("emptied",()=>document.title+="|emptied");
                m.addEventListener("loadstart",()=>document.title+="|"+m.currentSrc);
                document.querySelector("button").onclick=()=>{{
                    {select}="{src}";
                    m.play().then(()=>document.title+="|playing",()=>document.title+="|denied");
                    document.title="waiting"+m.currentSrc;
                }};
                </script>"""
                with self.subTest(tag=tag,select=select), self.open(html) as session:
                    target,=[r["target"] for r in session.render()["runs"] if r["data"]=="Play"]
                    page=session.click(target,pointer=True)
                    expected="waiting|"+BASE+src
                    self.assertEqual(page["title"],expected)
                    action=page["mediaAction"]
                    self.assertEqual((action["operation"],action[tag+"URL"]),("play",BASE+src))
                    ack=session.media_ack(dict(op="mediaAck",id=action["id"],
                                               ok=True,active=True,paused=False,currentTime=.3))
                    self.assertEqual(ack["title"],expected+"|playing")

    def test_pause_cancels_only_its_own_unsent_play(self):
        for tag,src in (("video","clip.mp4"), ("audio","tone.m4a")):
            for stop in ("m.pause()", "Promise.resolve().then(()=>m.pause())",
                         'm.addEventListener("loadstart",()=>m.pause(),{once:true})'):
                html=f"""<{tag} controls></{tag}><{tag} controls src="{src}"></{tag}>
                <button>Stop</button><button>Retry</button><script>
                const [m,other]=document.querySelectorAll("{tag}");
                const [stop,retry]=document.querySelectorAll("button");
                stop.onclick=()=>{{
                    m.src="{src}";
                    m.play().then(()=>document.title="unexpected",e=>document.title=e.name+"|"+m.paused);
                    {stop};
                }};
                retry.onclick=()=>{{ m.play().then(()=>document.title="playing"); other.pause(); }};
                </script>"""
                with self.subTest(tag=tag,stop=stop), self.open(html) as session:
                    targets={r["data"]:r["target"] for r in session.render()["runs"]
                             if r["data"] in ("Stop","Retry")}
                    page=session.click(targets["Stop"],pointer=True)
                    self.assertNotIn("mediaAction",page)
                    self.assertIsNone(session.pending_media)
                    self.assertEqual(page["title"],"AbortError|true")
                    action=session.click(targets["Retry"],pointer=True)["mediaAction"]
                    self.assertEqual((action["operation"],action[tag+"URL"]),("play",BASE+src))
                    reply=session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,
                                                 active=True,paused=False,currentTime=.3))
                    self.assertEqual(reply["title"],"playing")

    def test_cancelling_a_switch_keeps_the_current_players_seek_before_pause(self):
        html="""<title>List</title><video controls src="a.mp4"></video><video controls src="b.mp4"></video>
        <button>Start</button><button>Switch</button><script>
            const [a,b]=document.querySelectorAll("video"), [start,change]=document.querySelectorAll("button");
            start.onclick=()=>a.play();
            change.onclick=()=>{
                b.play().catch(e=>document.title=e.name);
                a.currentTime=2;
                b.pause();
                a.pause();
            };
        </script>"""
        with self.open(html) as session:
            start,change=[r["target"] for r in session.render()["runs"] if r["data"] in ("Start","Switch")]
            first=session.click(start,pointer=True)["mediaAction"]
            def ack(action,paused,t):
                return session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,active=True,
                                              paused=paused,currentTime=t))
            ack(first,False,.25)
            page=session.click(change,pointer=True)
            self.assertEqual(page["title"],"AbortError")
            seek=page["mediaAction"]
            self.assertEqual((seek["operation"],seek["node"],seek["currentTime"]),("seek",first["node"],2))
            pause=ack(seek,False,2)["mediaAction"]
            self.assertEqual((pause["operation"],pause["node"]),("pause",first["node"]))
            self.assertNotIn("mediaAction",ack(pause,True,2))

    def test_equal_urls_keep_their_own_player_when_the_page_inserts_a_title(self):
        for tag,src in (("video","clip.mp4"), ("audio","tone.m4a")):
            html=f"""<{tag} controls src="{src}"></{tag}><{tag} controls muted src="{src}"></{tag}>
            <button>Play</button><script>
                const m=document.querySelectorAll("{tag}")[1];
                document.querySelector("button").onclick=()=>m.play().then(()=>{{
                    document.title="Playing";
                    m.pause();
                }});
            </script>"""
            with self.subTest(tag=tag), self.open(html) as session:
                key=tag+"URL"
                page=session.render()
                nodes=[r["node"] for r in page["runs"] if r.get(key)]
                self.assertEqual(len(set(nodes)),2)
                target,=[r["target"] for r in page["runs"] if r["data"]=="Play"]
                action=session.click(target,pointer=True)["mediaAction"]
                self.assertEqual(action["node"],nodes[1])
                painted=session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,active=True,
                                               paused=False,currentTime=.3))
                self.assertEqual(painted["title"],"Playing")
                self.assertEqual([r["node"] for r in painted["runs"] if r.get(key)],nodes)
                self.assertEqual(painted["mediaAction"],dict(action,id=2,operation="pause"))

    def test_video_needs_an_unchanged_visible_player_and_direct_user_action(self):
        cases = [
            ("",'play()',(),True), ("controls hidden",'play()',(),False),
            ("controls inert",'play()',(),False),
            ('controls src="https://other.example/clip.mp4"','play()',(),False),
            ('controls style="display:none"','play()',(),False),
            ("controls",'Promise.resolve().then(play)',(),False),
            ("controls",'play();v.controls=false',(),True),
            ("controls",'play();v.src="other.mp4"',(),False),
            ("controls",'play();v.hidden=true',(),False),
            ("controls",'v.src="new.mp4";play();v.src="other.mp4"',(),False),
            ("controls",'v.src="new.mp4";play();v.controls=false',(),True),
            ("controls",'v.src="new.mp4";play();v.setAttribute("inert","")',(),False),
            ("controls",'v.addEventListener("loadstart",()=>v.controls=false);v.src="new.mp4";play()',(),True),
            ("controls",'v.src="new.mp4";Promise.resolve().then(play)',(),False),
            ("controls",'v.src="https://else.test/new.mp4";play()',(),False),
            ("controls",'v.src="new.mp4";play()',("media-src 'none'",),False),
            ("controls",'play()',("media-src 'none'",),False),
            ("controls",'play()',(),True),
        ]
        for attrs,script,policies,allowed in cases:
            src = '' if "src=" in attrs else 'src="clip.mp4"'
            html=f"""<video {attrs} {src}></video><button>Watch</button>
                <script>
                const v=document.querySelector("video");
                const play=()=>v.play().then(()=>document.title="played",()=>document.title="denied");
                document.querySelector("button").onclick=()=>{{{script}}};
                </script>"""
            with self.subTest(attrs=attrs,script=script,policies=policies), self.open(html,policies) as session:
                target,=[r["target"] for r in session.render()["runs"] if r["data"]=="Watch"]
                result=session.click(target)
                if allowed:
                    result=session.media_ack(dict(op="mediaAck",id=result["mediaAction"]["id"],
                                                   ok=True,active=True,paused=False,currentTime=.2))
                self.assertNotIn("mediaAction",result)
                if 'v.src="new.mp4"' in script and not policies and not allowed:
                    self.assertEqual(result["title"],"denied")
                self.assertEqual(result["title"]=="played",allowed)
                self.assertEqual(session.active_media is not None,allowed)

    def test_click_selects_last_source_without_pretending_to_play(self):
        html = """<video aria-label="Select" controls><source src="" type="video/mp4"><source></video>
        <script>
            const v=document.querySelector("video"), [a,b]=v.querySelectorAll("source");
            for (const name of ["play","playing","loadeddata","loadedmetadata","canplay","load"])
                v.addEventListener(name,()=>{document.title="unexpected";});
            v.addEventListener("loadstart",()=>{
                document.title+=v.currentSrc;
                v.muted=true;
            });
            v.addEventListener("click",()=>{
                a.media="(max-width: 600px)";
                a.src="stale.mp4";
                v.load();
                a.src="small.mp4";
                b.src="wide.mp4";
                if (v.load()!==undefined || v.currentSrc!=="") throw 1;
                document.title="selected|";
            });
        </script>"""
        for width in (390,760,1024,1440):
            with self.subTest(width=width), self.open(html,width=width) as session:
                page=session.render()
                target,=[r["target"] for r in page["runs"] if r["data"]=="Select"]
                selected=session.click(target)
                self.assertEqual((selected["scriptErrors"],session.listener_errors),(0,0))
                clip,=[r for r in selected["runs"] if r.get("videoURL")]
                expected=BASE+("small.mp4" if width<=600 else "wide.mp4")
                self.assertEqual((selected["title"],clip["videoURL"],clip["videoMuted"]),
                                 ("selected|"+expected,expected,True))

    def test_direct_src_selects_once_after_click_without_explicit_load(self):
        body = """<video aria-label="Select" controls><source></video><script>
            const v=document.querySelector("video");
            v.addEventListener("loadstart",()=>{document.title+=v.currentSrc;v.muted=true;});
            v.addEventListener("click",()=>{
                v.src="stale.mp4";
                v.setAttribute("src","chosen.mp4");
                if(v.currentSrc!=="") throw 1;
                document.title="selected|";
            });
        </script>"""
        with self.open(body) as session:
            target,=[r["target"] for r in session.render()["runs"] if r["data"]=="Select"]
            selected=session.click(target)
            self.assertEqual((selected["scriptErrors"],session.listener_errors),(0,0))
            self.assertEqual(selected["title"],"selected|"+BASE+"chosen.mp4")
            clip,=[r for r in selected["runs"] if r.get("videoURL")]
            self.assertEqual((clip["videoURL"],clip["videoMuted"]),(BASE+"chosen.mp4",True))

    def test_child_src_selects_once_after_click_without_explicit_load(self):
        body = """<video aria-label="Select" controls><source></video><script>
            const v=document.querySelector("video"), s=v.firstElementChild;
            let starts=0;
            v.addEventListener("loadstart",()=>{
                starts++;
                document.title+=v.currentSrc;
                v.muted=true;
            });
            v.addEventListener("click",()=>{
                s.src="stale.mp4";
                s.setAttribute("src","chosen.mp4");
                if(v.currentSrc!=="") throw 1;
                document.title="selected|";
                setTimeout(()=>{if(starts!==1) document.title="unexpected";});
            });
        </script>"""
        with self.open(body) as session:
            target,=[r["target"] for r in session.render()["runs"] if r["data"]=="Select"]
            selected=session.click(target)
            self.assertEqual((selected["scriptErrors"],session.listener_errors),(0,0))
            self.assertEqual(selected["title"],"selected|"+BASE+"chosen.mp4")
            clip,=[r for r in selected["runs"] if r.get("videoURL")]
            self.assertEqual((clip["videoURL"],clip["videoMuted"]),(BASE+"chosen.mp4",True))

    def test_direct_src_respects_policy_and_origin(self):
        for src,policies in (("other.mp4",("media-src 'none'",)),("https://else.test/v.mp4",())):
            body = """<video controls></video><script>
                const v=document.querySelector("video");
                v.addEventListener("loadstart",()=>{document.title="unexpected";});
                v.src="%s";
                setTimeout(()=>{if(v.currentSrc) document.title="unexpected";});
            </script>""" % src
            with self.subTest(src=src), self.open(body,policies) as session:
                page=session.render()
                self.assertEqual((page["scriptErrors"],session.listener_errors),(0,0))
                self.assertNotEqual(page["title"],"unexpected")
                self.assertFalse(any(r.get("videoURL") for r in page["runs"]))

    def test_reselection_is_asynchronous_and_keeps_mute(self):
        html = """<video controls><source src="one.mp4"></video><script>
            const v=document.querySelector("video"), s=v.firstElementChild;
            document.title="";
            v.muted=true;
            v.addEventListener("emptied",()=>{document.title+="|";});
            v.addEventListener("loadstart",()=>{
                document.title+=v.currentSrc;
                if(v.currentSrc.endsWith("/one.mp4")) {
                    s.src="two.mp4";
                    v.load();
                    if (!v.currentSrc.endsWith("/one.mp4")) throw 1;
                }
            });
            v.load();
        </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["scriptErrors"],session.listener_errors),(0,0))
            self.assertEqual(page["title"],BASE+"one.mp4|"+BASE+"two.mp4")
            clip,=[r for r in page["runs"] if r.get("videoURL")]
            self.assertEqual((clip["videoURL"],clip["videoMuted"]),(BASE+"two.mp4",True))

    def test_removing_last_source_keeps_last_url_but_retires_playback(self):
        html = """<video><source src="one.mp4"></video><script>
            const v=document.querySelector("video");
            let starts=0,stops=0;
            v.addEventListener("loadstart",()=>{
                starts++;
                v.firstElementChild.remove();
                v.load();
            });
            v.addEventListener("emptied",()=>{stops++;});
            v.load();
            setTimeout(()=>{v.load();setTimeout(()=>{document.title=starts+"|"+stops+"|"+v.currentSrc;});});
        </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["scriptErrors"],session.listener_errors,page["title"]),
                             (0,0,"1|1|"+BASE+"one.mp4"))
            self.assertFalse(any(r.get("videoURL") for r in page["runs"]))

    def test_blocked_replacement_clears_the_previous_selection(self):
        html = """<video controls><source src="one.mp4"></video><script>
            const v=document.querySelector("video"), s=v.firstElementChild;
            v.addEventListener("loadstart",()=>{
                if (v.currentSrc!==s.src) throw 1;
                s.src="https://else.test/replacement.mp4";
                v.load();
            });
            v.addEventListener("emptied",()=>{document.title="empty";});
            v.dispatchEvent=()=>{throw 1;};
            v.load();
            setTimeout(()=>{if (v.currentSrc!=="") document.title="stale";});
        </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["scriptErrors"],session.listener_errors,page["title"]),(0,0,"empty"))
            self.assertFalse(any(r.get("videoURL") for r in page["runs"]))

    def test_direct_src_wins_and_receiver_is_checked(self):
        html = """<video src="direct.mp4"><source src="ignored.mp4"></video><script>
            const v=document.querySelector("video");
            try { v.load.call(document.body); throw 1; }
            catch (e) { if (!(e instanceof TypeError)) throw e; }
            v.addEventListener("loadstart",()=>{document.title=v.currentSrc;});
            v.load();
        </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["scriptErrors"],session.listener_errors,page["title"]),
                             (0,0,BASE+"direct.mp4"))
            self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],
                             [BASE+"direct.mp4"])

    def test_empty_unsupported_or_blocked_media_cannot_be_selected(self):
        code = """<script>
            const v=document.querySelector('video');
            document.title="waiting";
            v.addEventListener("loadstart",()=>{document.title="selected "+v.currentSrc;});
            v.load();
            setTimeout(()=>{if (v.currentSrc!=="") document.title="unexpected";});
        </script>"""
        for attrs,source,policies in [
            ("",'src=""',()), ("",'src="other.webm" type="video/webm"',()),
            ("",'src="https://else.test/movie.mp4"',()), ("",'src="http://example.test/movie.mp4"',()),
            ("",'src="//example.test:444/movie.mp4"',()), ("",'src="https://a@example.test/m.mp4"',()),
            ("",r'src="bad\movie.mp4"',()), ("",'src="data:video/mp4,123" type="video/mp4"',()),
            ('src=""','src="child.mp4"',()), ("",'src="movie.mp4"',("media-src 'none'",)),
            ("",'src="movie.mp4" media="(min-width: 600px)"',()),
        ]:
            with self.subTest(source=source,policies=policies), \
                    self.open(f'<video {attrs}><source {source}></video>'+code,policies) as session:
                page=session.render()
                self.assertEqual((page["scriptErrors"],session.listener_errors,page["title"]),(0,0,"waiting"))
                self.assertFalse(any(r.get("videoURL") for r in page["runs"]))

    def test_insert_preconfigured_source_selects_once_without_load(self):
        for tag,clip in (("video","film.mp4"),("audio","speech.m4a")):
            html = f"""<{tag} controls></{tag}><button>Choose</button><script>
                const m=document.querySelector("{tag}");
                m.onloadstart=()=>{{document.title+="|"+m.currentSrc;m.muted=true;}};
                document.querySelector("button").onclick=()=>{{
                    const s=document.createElement("source");
                    s.src="{clip}";
                    m.append(s,s.cloneNode());
                    document.title="selected"+m.currentSrc;
                }};
                </script>"""
            with self.subTest(tag=tag), self.open(html) as session:
                button,=[r["target"] for r in session.render()["runs"] if r["data"]=="Choose"]
                page=session.click(button,pointer=True)
                self.assertEqual((page["title"],page["scriptErrors"],session.listener_errors),
                                 ("selected|"+BASE+clip,0,0))
                row,=[r for r in page["runs"] if r.get(tag+"URL")]
                self.assertEqual((row[tag+"URL"],row[tag+"Muted"]),(BASE+clip,True))
                self.assertNotIn("mediaAction",page)

    def test_empty_child_source_can_offer_a_manual_fallback(self):
        for tag,clip in (("video","film.mp4"),("audio","speech.m4a")):
            html = f"""<{tag} controls><source src=""></{tag}><script>
                const m=document.querySelector("{tag}"), s=m.firstElementChild;
                document.title="pending";
                m.onerror=()=>document.title="bubbled";
                s.addEventListener("error",event=>{{
                    if(event.target!==s || event.bubbles || event.cancelable || m.currentSrc) throw 1;
                    document.title+="|error";
                    const next=document.createElement("source");
                    next.src="{clip}"; m.replaceChildren(next);
                    m.play().catch(e=>document.title+="|"+e.name);
                }},{{once:true}});
                m.onloadstart=()=>document.title+="|"+m.currentSrc;
                </script>"""
            with self.subTest(tag=tag), self.open(html) as session:
                page=session.render()
                self.assertEqual((page["title"],page["scriptErrors"],session.listener_errors),
                                 ("pending|error|NotAllowedError|"+BASE+clip,0,0))
                self.assertEqual([r[tag+"URL"] for r in page["runs"] if r.get(tag+"URL")],[BASE+clip])
                self.assertNotIn("mediaAction",page)

    def test_child_error_is_bound_to_the_failed_selection(self):
        for body in ('m.src="chosen.mp4"', 's.src="chosen.mp4"', 's.remove()', 'm.remove()',
                     'm.prepend(Object.assign(document.createElement("source"),{src:"chosen.mp4"}))',
                     's.src="https://else.test/blocked.mp4"',
                     's.src="blocked.webm";s.type="video/webm"'):
            with self.subTest(body=body), self.open("""<video controls><source></video><script>
                const m=document.querySelector("video"), s=m.firstChild;
                document.title="ready";s.onerror=()=>document.title="stale";
                """+body+"</script>") as session:
                page=session.render()
                self.assertEqual((page["title"],page["scriptErrors"],session.listener_errors),("ready",0,0))
                self.assertNotIn("mediaAction",page)

    def test_appending_a_fallback_does_not_repeat_the_same_source_error(self):
        html="""<video controls><source></video><script>
            const m=document.querySelector("video"), s=m.firstChild;
            document.title="ready";
            s.onerror=()=>{
                document.title+="|error";
                const n=document.createElement("source");
                n.src="https://else.test/blocked.mp4";
                m.append(n);
            };
            </script>"""
        for policies,count in (((),1),(("media-src 'none'",),0)):
            with self.subTest(policies=policies), self.open(html,policies) as session:
                page=session.render()
                self.assertEqual((page["title"],page["scriptErrors"],session.listener_errors),
                                 ("ready"+"|error"*count,0,0))
                self.assertNotIn("mediaAction",page)
                self.assertFalse(any(r.get("videoURL") for r in page["runs"]))

    def test_explicit_reload_retries_an_empty_child_once(self):
        html="""<video controls><source></video><script>
            const m=document.querySelector("video"), s=m.firstChild;
            document.title="waiting";
            s.onerror=()=>{
                document.title+="|error";
                if(document.title==="waiting|error") { m.load(); m.load(); }
            };
            </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["title"],page["scriptErrors"],session.listener_errors),
                             ("waiting|error|error",0,0))
            self.assertNotIn("mediaAction",page)

    def test_parser_src_announces_the_same_selection_as_a_child_without_a_request(self):
        for tag, clip in (("video","clip.mp4"), ("audio","speech.m4a")):
            for src, child in ((f'src="{clip}"', '<source src="ignored.mp4">'),
                               ("", f'<source src="{clip}">')):
                html=f"""<{tag} controls {src}>{child}</{tag}><script>
                    const m=document.querySelector("{tag}");
                    document.title="pending"+m.currentSrc;
                    m.onloadstart=()=>document.title+="|"+m.currentSrc+"|"+m.paused;
                    </script>"""
                for policies in ((), ("media-src 'none'",)):
                    with self.subTest(tag=tag,src=src,policies=policies), self.open(html,policies) as session:
                        page=session.render()
                        expected="pending" if policies else "pending|"+BASE+clip+"|true"
                        self.assertEqual((page["title"],page["scriptErrors"],session.listener_errors),(expected,0,0))
                        self.assertNotIn("mediaAction",page)
