"""Generate offline frames for AppKit using the same bundled host and layout as a user."""
from contextlib import closing
from base64 import b64decode
import json
from pathlib import Path
import sys
from unittest.mock import patch

bundle = Path(sys.argv[1]).resolve()
sys.path.insert(0,str(bundle/"host"))
from browser import Session
from transport import Reply

address = "https://library.test/"
html = """<form>
    <p>Visa träffar</p>
    <label><input name=open type=checkbox>Öppet nu</label>
    <label><input type=checkbox disabled checked>Alla språk</label>
    <p>Avdelning</p>
    <label><input name=area type=radio value=all checked>Alla</label>
    <label><input name=area type=radio value=kids>Barn</label>
    </form>"""

with patch("browser.fetch",return_value=Reply(html,address,"text/html","","","")) as send, \
        closing(Session(address,"compatible",bundle/"hive-page")) as session:
    frames = [session.render()]
    controls = [r for r in frames[0]["runs"] if r["kind"]=="toggle"]
    for row in (controls[0],controls[3]):
        frames.append(session.click(row["target"]))
    send.assert_called_once()

# The first target after a search box may be a filter label or a submitter
# for another form. Neither is a safe candidate for the cover search button.
for sibling in ('<label><input type="checkbox" name="open">Öppet nu</label>',
                '<button form="other">Annan sökning</button>', '', None):
    submit = '<button id="submit"> <span> <span> Sök </span> </span> </button>' if sibling is None else '<button>Sök</button>'
    cover = f"""<main style="background-image:url(/cover.png)"><form>
        <input type="search" name="q">{sibling or ''}{submit}
        </form></main><form id="other"></form>"""
    with patch("browser.fetch",return_value=Reply(cover,address,"text/html","","","")), \
            patch("browser.assets",return_value={}), \
            closing(Session(address,"compatible",bundle/"hive-page")) as session:
        frames.append(session.render())

# The inner background must end before the outer one, then the page returns to white.
blocks = ("<style>aside {background-color:#ffeb23} section {background-color:#00aaff}</style>"
          "<aside>First<section>Second</section>Third</aside><p>After</p>")
with patch("browser.fetch",return_value=Reply(blocks,address,"text/html","","","")), \
        closing(Session(address,"compatible",bundle/"hive-page")) as session:
    frames.append(session.render())

# Only the HTML root or first direct body can color the viewport outside the
# content box. The palette below is declared after the rule using it.
for root in ("transparent","#00aaff"):
    markup = (f'<html style="background:{root}"><head><style>'
              'body{background:var(--paper)}:root{--paper:#ffeb23}'
              '</style></head><body>Note</body></html>')
    with patch("browser.fetch",return_value=Reply(markup,address,"text/html","","","")), \
            closing(Session(address,"compatible",bundle/"hive-page")) as session:
        frames.append(session.render())

# A dynamic result inherits its local surface. The root fallback would
# leave almost-black text on navy even though clicking the link works.
cards = """<html><head><style>
    :root{--fallback:#051383;--paper:#e5edf0}
    .catalogue{--surface:var(--paper);--ink:#111}
    .hit{display:flex;color:var(--ink);background:var(--surface,var(--fallback))}
    </style></head><body class="catalogue"><main></main><script>
        const link=document.createElement("a");
        link.className="hit";
        link.href="/books";
        link.textContent="Books";
        document.querySelector("main").append(link);
    </script></body></html>"""
with patch("browser.fetch",return_value=Reply(cards,address,"text/html","","","")), \
        closing(Session(address,"compatible",bundle/"hive-page")) as session:
    frames.append(session.render())

# Separate blocks, a deliberately wrapped heading, and an inline link.
# The padding is clickable while the white sibling margin is not.
stack = """<style>
    .links > * + * {margin-top:16px}
    .links a {display:block;padding:1.5rem;background-color:#e5edf0}
    </style><section class="links"><a href="/news"><b>News</b>
    <p>A paragraph that wraps across multiple lines on small screens</p></a>
    <a href="/events" style="padding:8px 12px 10px 20px">Events</a></section>
    <a href="/outside">Outside</a>"""
scripted = """<a style="display:grid;padding:20px;grid-template-columns:1fr 1fr" href="/row">
    <div>One</div><div>Two</div></a>
    <script>document.querySelector("a").addEventListener("click", e=>e.preventDefault())</script>"""
for markup in (stack,scripted):
    with patch("browser.fetch",return_value=Reply(markup,address,"text/html","","","")), \
            closing(Session(address,"compatible",bundle/"hive-page")) as session:
        frames.append(session.render())

# Repeated URLs must not send playback to the first occurrence.
clips = ('<div><video controls aria-label="Skog" width="96" src="one.mp4" poster="test.png"></video></div>'
         '<div><video controls title="Hav" src="two.mp4"></video></div>'
         '<div><video controls width="280" height="160" src="one.mp4"></video></div>')
pixel = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
with patch("browser.fetch",return_value=Reply(clips,address,"text/html","","","")), \
        patch("assets.fetch",return_value=Reply(pixel,address+"test.png","image/png","","","")) as still, \
        closing(Session(address,"compatible",bundle/"hive-page")) as session:
    frames.append(session.render())
    still.assert_called_once()

for lead in ('<a class="lead" href="/cover" style="display:block;background-image:url(/test.png)"></a>',
             '<a class="lead" href="/cover"><img src="test.png" width="180"></a>'):
    markup = ("""<style>.lead+*{margin-block-start:calc(-1 * 5rem)}
              .card{display:block;padding:12px;background:#ffeb23}</style>"""
              + lead + '<a class="card" href="/news">News</a>')
    with patch("browser.fetch",return_value=Reply(markup,address,"text/html","","","")), \
            patch("assets.fetch",return_value=Reply(pixel,address+"test.png","image/png","","","")), \
            closing(Session(address,"compatible",bundle/"hive-page")) as session:
        frames.append(session.render())

# Two different handlers for one destination. The caption cannot replace
# a missing image whose handler starts playback rather than opening details.
separate = """<a href="/detail"><img src="absent.png" width="160" alt=""></a>
    <a href="/detail">Mer om klippet</a><script>
    const [image,caption]=document.querySelectorAll("a");
    image.addEventListener("click", e=>{ e.preventDefault(); image.textContent="Film"; });
    caption.addEventListener("click", e=>{ e.preventDefault(); caption.textContent="Detaljer"; });
    </script>"""
with patch("browser.fetch",return_value=Reply(separate,address,"text/html","","","")), \
        patch("assets.fetch",side_effect=OSError), \
        closing(Session(address,"compatible",bundle/"hive-page")) as session:
    page = session.render()
    frames.append(page)
    for kind,expected in (("image","Film"),("text","Detaljer")):
        hit, = [r for r in frames[-1]["runs"] if r["kind"]==kind and r["href"]]
        page = session.click(hit["target"])
        assert expected in [r["data"] for r in page["runs"]]

sound = """<audio controls aria-label="Uppläsning">
    <source type='audio/mp4; codecs="mp4a.40.2"' src="speech.m4a"></audio>"""
with patch("browser.fetch",return_value=Reply(sound,address,"text/html","","","")), \
        patch("media.fetch") as download, closing(Session(address,"compatible",bundle/"hive-page")) as session:
    frames.append(session.render())
    download.assert_not_called()

# A page may delegate video playback to a separate visible button because QH
# paints its own player. Audio remains explicitly opt-in through controls.
custom_audio = """<audio src="speech.m4a"></audio><button>Listen</button><script>
    const sound=document.querySelector("audio");
    document.querySelector("button").onclick=()=>sound.play().catch(e=>document.title=e.name);
    </script>"""
with patch("browser.fetch",return_value=Reply(custom_audio,address,"text/html","","","")), \
        patch("media.fetch") as download, closing(Session(address,"compatible",bundle/"hive-page")) as session:
    initial = session.render()
    button, = [r["target"] for r in initial["runs"] if r["data"]=="Listen"]
    denied = session.click(button,pointer=True)
    assert denied["title"]=="NotAllowedError" and "mediaAction" not in denied
    assert not any(r.get("audioURL") for r in denied["runs"])
    download.assert_not_called()

# One user action must bind the second occurrence, never the first identical URL.
repeated = """<video controls src="one.mp4"></video><video controls muted src="one.mp4"></video>
    <button>Play</button><form action="/watch"><button>Reload</button></form><script>
    const selected=document.querySelectorAll("video")[1];
    selected.onplaying=()=>history.pushState(null,"","/watch");
    selected.onpause=()=>document.title="paused|"+selected.currentTime;
    document.querySelector("button").onclick=()=>selected.play();
    </script>"""
with patch("browser.fetch",return_value=Reply(repeated,address,"text/html","","","")), \
        patch("media.fetch") as download, closing(Session(address,"compatible",bundle/"hive-page")) as session:
    initial = session.render()
    button, = [r["target"] for r in initial["runs"] if r["data"]=="Play"]
    page = session.click(button,pointer=True)
    videos = [r for r in page["runs"] if r.get("videoURL")]
    assert len(videos) == 2 and page["mediaAction"]["node"] == videos[1]["node"]
    frames.append(page)
    action = page["mediaAction"]
    playing = session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,active=True,paused=False,currentTime=.2))
    assert playing["address"] == address+"watch" and playing["documentIndex"] == 1
    paused = session.media_state(dict(op="mediaState",node=action["node"],videoURL=action["videoURL"],
                                      reason="pause",active=True,paused=True,currentTime=3))
    assert paused["title"] == "paused|3" and session.traverse(-1)["address"] == address
    restored = session.traverse(1)
    reload_button, = [r["target"] for r in restored["runs"] if r["data"]=="Reload"]
    with patch("browser.fetch",return_value=Reply(repeated,paused["address"],"text/html","","","")) as submit:
        reloaded = session.click(reload_button,pointer=True)
    assert submit.call_count==1 and submit.call_args.args[0] == paused["address"]
    assert reloaded["navigated"] and reloaded["address"] == paused["address"] and session.active_media is None
    assert any(r.get("videoURL")==action["videoURL"] and r["node"]==action["node"] for r in reloaded["runs"])
    download.assert_not_called()

# Keep the old control so AppKit can try its action after the URL changes.
choose = """<title>Initial</title><video controls src="one.mp4"></video>
    <video controls src="two.mp4"></video><button>Play</button><script>
    document.querySelector("button").onclick=()=>{
      const v=document.querySelectorAll("video")[1];
      v.onended=()=>{ if (v.ended && v.paused) v.src="next.mp4"; };
      v.onloadstart=()=>{ if (v.currentSrc.endsWith("/next.mp4")) document.title=v.currentTime+"|"+v.ended; };
      v.muted=true; v.src="one.mp4";
      document.title="waiting";
      v.play().then(()=>document.title="playing",()=>document.title="denied");
    };
    </script>"""
with patch("browser.fetch",return_value=Reply(choose,address,"text/html","","","")), \
        patch("media.fetch") as download, closing(Session(address,"compatible",bundle/"hive-page",width=390)) as session:
    frames.append(session.render())
    button, = [r["target"] for r in frames[-1]["runs"] if r["data"]=="Play"]
    page = session.click(button,pointer=True)
    assert page["title"] == "waiting" and page["mediaAction"]["videoURL"] == address+"one.mp4"
    frames.append(page)
    action = page["mediaAction"]
    session.media_ack(dict(op="mediaAck",id=action["id"],ok=True,active=True,paused=False,currentTime=.2))
    old = dict(op="mediaState",node=action["node"],videoURL=action["videoURL"],paused=True,currentTime=25)
    ended = session.media_state(dict(old,reason="end",active=True))
    assert ended["title"]=="0|false" and "mediaAction" not in ended
    frames.append(ended)
    closed = session.media_state(dict(old,reason="close",active=False))
    assert session.active_media is None and closed["title"]==ended["title"]
    download.assert_not_called()

frames.extend([initial,playing,paused,reloaded])

# The offline H.264 sample in VideoSmoke.swift remuxed without re-encoding:
# Neutral moving bars, generated with ffmpeg's nullsrc/geq filters and fragmented
# at keyframes.  Text storage keeps the exact fixture reviewable in Git.
movie = b64decode("".join(Path(__file__).with_name("moving-fragmented.b64").read_text().split()), validate=True)
cuts = [0]
while True:
    at = movie.find(b"moof",cuts[-1]+8)
    if at<0:
        break
    cuts.append(at-4)
cuts.append(len(movie))
assert 3 <= len(cuts) <= 16
parts = {address+str(i):movie[a:b] for i,(a,b) in enumerate(zip(cuts,cuts[1:]))}
segmented = """<video muted></video><button>Play</button><script>
    const video=document.querySelector("video"), source=new MediaSource();
    const parts=PARTS;
    source.onsourceopen=()=>{
        const buffer=source.addSourceBuffer('video/mp4; codecs="avc1.64100A"');
        const append=async()=>{
            const reader=(await fetch(parts.shift())).body.getReader();
            const chunk=await reader.read();
            if (chunk.done || !(await reader.read()).done) throw new Error();
            reader.releaseLock();
            buffer.appendBuffer(chunk.value);
        };
        buffer.onupdateend=()=>parts.length ? append() : source.endOfStream();
        append();
    };
    source.onsourceended=()=>document.title="custom-controls/"+source.readyState;
    video.src=URL.createObjectURL(source);
    document.querySelector("button").onclick=()=>video.play();
    </script>""".replace("PARTS",json.dumps(list(parts)))
def offline(url,*args,**kwargs):
    if url==address:
        return Reply(segmented,address,"text/html","","","")
    return Reply(parts[url],url,"video/mp4","","","")

with patch("browser.fetch",side_effect=offline) as network, \
        patch("media.fetch") as download, closing(Session(address,"compatible",bundle/"hive-page")) as session:
    page = session.render()
    assert page["title"]=="custom-controls/ended" and not page["scriptErrors"] and "mediaAction" not in page
    button, = [r["target"] for r in page["runs"] if r["data"]=="Play"]
    page = session.click(button,pointer=True)
    assert b64decode(page["mediaSource"]["data"],validate=True)==movie
    assert page["mediaAction"]["videoURL"]==page["mediaSource"]["videoURL"]
    assert [call.args[0] for call in network.call_args_list]==[address,*parts]
    frames.append(page)
    download.assert_not_called()

# Real HN geometry: its 18 px logo is intentionally block-level inside the
# first cell, while all cells must still share one table-wide row/column flow.
table = '''<table><tbody><tr><td width="18"><a href="/news"><img style="display:block"
    src="test.png" width="18" height="18" alt="Y"></a></td>
    <td><a href="/newest">new</a> | <a href="/past">past</a></td>
    <td style="text-align:right"><a href="/login">login</a></td></tr>
    <tr><td>2.</td><td><a href="/item">story</a></td><td>age</td></tr></tbody></table>'''
for width in (390,1280):
    with patch("browser.fetch",return_value=Reply(table,address,"text/html","","","")), \
            patch("browser.assets",return_value={address+"test.png":pixel}) as still, \
            closing(Session(address,"compatible",bundle/"hive-page",width=width,block_js=True)) as session:
        frames.append(session.render())
        still.assert_called_once()
print(json.dumps(frames))
