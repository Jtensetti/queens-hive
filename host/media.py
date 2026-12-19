"""User-initiated MP4 playback. Never give AVFoundation a web URL."""
import base64
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import urljoin, urlsplit

from styles import screen
from transport import fetch, origin, serialized_origin

MAX_VIDEO = 32 * 1024 * 1024
MAX_SOURCE = 512 * 1024
LABEL = "Spela video"
AUDIO_LABEL = "Spela ljud"


def _codecs(value):
    """Tokenize a bounded MP4 MIME declaration for the native capability check."""
    if len(value)>256:
        return None
    codecs = None
    for part in value.split(";")[1:]:
        if not part.strip():
            continue
        key,sep,data = part.strip().partition("=")
        if not sep or not key:
            return None
        if key.strip().lower()!="codecs":
            continue
        if codecs is not None:
            return None
        data = data.strip()
        if len(data)>=2 and data[0]==data[-1]=='"':
            data = data[1:-1]
        elif not re.fullmatch(r"[a-zA-Z0-9.]+",data):
            return None
        codecs = tuple(token.strip() for token in data.split(",")) if data else ()
    return codecs or ()


def _command(engine, name, payload):
    try:
        wire = name + " " + json.dumps(payload)
        result = subprocess.run([engine.with_name("hive-commands")],input=wire.encode(),
                                capture_output=True,check=True,timeout=1,env={})
        return json.loads(result.stdout)
    except (OSError,ValueError,subprocess.SubprocessError):
        return None


def _supported(tree, engine, offers, command="mp4-types"):
    cache_name = "_mp4_audio_support" if command == "mp4-audio-types" else "_mp4_support"
    cached = getattr(tree,cache_name,None)
    if cached and cached[:2]==(engine,offers):
        return cached[2]
    flags = _command(engine,command,offers)
    if not isinstance(flags,list) or len(flags)!=len(offers) or any(type(b)!=bool for b in flags):
        return set()
    allowed = {offer for offer,ok in zip(offers,flags) if ok}
    setattr(tree,cache_name,(engine,offers,allowed))
    return allowed


def _candidates(tree, address, policies, width, engine, tag_name, mime_type, extensions,
                command, limit, source=None):
    # Until full CSP source expressions are supported, fail closed for restricted media.
    if any(d.strip().lower().split()[:1] in (["media-src"], ["default-src"], ["sandbox"])
           for rule in policies for d in rule.replace(",", ";").split(";")):
        return {}
    choices, offers = {}, {}
    for i, (ref, tag, attrs, _) in enumerate(tree.dom):
        if len(choices)>=limit:
            break
        if tag != tag_name or i in tree.template_content or (tag_name=="audio" and "controls" not in attrs):
            continue
        options = [attrs] if "src" in attrs else (
            tree.dom[j][2] for j in tree.nodes[i]["children"] if tree.dom[j][1]=="source")
        for option in options:
            if option is not attrs and (query := option.get("media","").strip()):
                tree.responsive = True
                if len(query)>2048 or not screen(query,width):
                    continue
            src = option.get("src","").strip()
            declared = option.get("type","").strip()
            mime = declared.split(";",1)[0].strip().lower()
            if not src or mime not in ("",mime_type):
                continue
            if src.startswith("blob:"):
                # The realm has already bound these private bytes to this exact
                # live video node and object URL. Pages may expose their own
                # visible play button; QH still supplies the native controls.
                if (not source or ref!=source["node"] or attrs.get("src")!=source["videoURL"]):
                    continue
                url = src
            else:
                try:
                    url = urljoin(tree.base,src)
                    if not mime and not urlsplit(url).path.lower().endswith(extensions):
                        continue
                    if origin(url)!=origin(address):
                        continue
                except ValueError:
                    continue
            codecs = _codecs(declared) if declared else ()
            if codecs is None:
                continue
            if codecs:
                if engine is None or (codecs not in offers and len(offers)>=128):
                    continue
                offers[codecs] = None
            choices.setdefault(i,[]).append((url,codecs))
            if not codecs:
                break
    supported = _supported(tree,engine,tuple(offers),command) if offers else set()
    urls = {}
    for i,options in choices.items():
        for url,codecs in options:
            if not codecs or codecs in supported:
                urls[i] = url
                break
    return urls


def candidates(tree, address, policies, width=1280, engine=None, source=None):
    return _candidates(tree,address,policies,width,engine,"video","video/mp4",(".mp4",),
                       "mp4-types",16,source)


def audio_candidates(tree, address, policies, width=1280, engine=None, limit=16):
    return _candidates(tree,address,policies,width,engine,"audio","audio/mp4",(".mp4",".m4a"),
                       "mp4-audio-types",max(0,min(16,limit)))


def pending_posters(tree, model, videos, policy):
    """A player may supply its source only after the user activates it."""
    posters, actions = {}, {}
    clips = {_resource_key(url) for url in videos.values() if not url.startswith("blob:")}
    for i, (_, tag, attrs, kids) in enumerate(tree.dom):
        if tag != "video" or "src" in attrs or i in tree.inactive or i in tree.template_content:
            continue
        # A slot with no source yet is different from a rejected clip.
        if any(tree.dom[j][1]!="source" or tree.dom[j][2].get("src","").strip()
               for j in tree.nodes[i]["children"]):
            continue
        label = attrs.get("aria-label","")[:160]
        if (len(actions)<16 and tree.nodes[i]["listener"] and label.strip() and
                not any(isinstance(k,str) and k.strip() for k in kids) and
                not any(tree.dom[j][1] in ("a","button") for j in tree.nodes[i]["path"])):
            actions[i] = label
        if len(posters)>=16 or not (poster := attrs.get("poster", "").strip()):
            continue
        if policy:
            poster = policy.image_reference(poster)
        try:
            url = urljoin(tree.base, poster)
            if not urlsplit(url).path.lower().endswith((".jpg",".jpeg",".png",".webp",".avif")):
                continue
            if _resource_key(url) in clips:
                continue
        except ValueError:
            continue
        posters[str(i)] = poster
    if posters or actions:
        atoms = []
        for atom in model["atoms"]:
            atoms.append(atom)
            if atom["kind"] != "open":
                continue
            node = atom["node"]
            if str(node) in posters:
                atoms.append(dict(kind="poster",node=node,data=""))
            if node in actions:
                atoms.append(dict(kind="videoAction",node=node,data=actions[node]))
        model["atoms"] = atoms
    return posters


def insert_controls(tree, model, videos, audios=None):
    audios = audios or {}
    players = {**videos,**audios}
    if not players:
        return
    # Keep source, track and fallback content in the DOM. Only the paint
    # stream of a playable element is replaced, including nested fallback links.
    fallback = set()
    for i, node in enumerate(model["nodes"]):
        if node["parent"] in players or node["parent"] in fallback:
            fallback.add(i)
    atoms = []
    for atom in model["atoms"]:
        i = atom["node"]
        if i in fallback or (i in players and atom["kind"] == "text"):
            continue
        atoms.append(atom)
        if atom["kind"]=="open" and i in players:
            attrs = tree.dom[i][2]
            fields = [attrs.get(key,"")[:160] for key in ("aria-label","title")]
            if tree.video_muted.get(i,"muted" in attrs):
                fields.append("muted")
            atoms.append(dict(kind="audio" if i in audios else "video",node=i,
                              data=json.dumps(fields,ensure_ascii=False)))
    model["atoms"] = atoms


def _resource_key(url):
    parts = urlsplit(url)
    return origin(url), parts.path or "/", parts.query


def insert_posters(tree, runs, refs, videos, policy):
    """Use the ordinary image loader, limits and CSP for visible video stills."""
    clips = {_resource_key(url) for url in videos.values() if not url.startswith("blob:")}
    painted = []
    for control in runs:
        painted.append(control)
        if not control.get("videoURL"):
            continue
        node = control["node"]
        poster = tree.dom[node][2].get("poster", "").strip()
        if policy:
            poster = policy.image_reference(poster)
        if not poster:
            continue
        try:
            if _resource_key(urljoin(tree.base, poster)) in clips:
                continue
        except ValueError:
            continue
        key = f"poster:{node}"
        refs[key] = poster
        # A failed image leaves the one accessible play action intact.
        image = dict(control, kind="image", visual="poster", image=key, data="")
        del image["videoURL"]
        image.pop("videoMuted",None)
        painted[-1] = image
        painted.append(control)
    if len(painted) != len(runs):
        runs[:] = painted


def image_order(tree, runs, refs, engine, focus=()):
    # srcset-only images and posters can be discovered after ordinary src
    # entries. Recover their paint order before the shared request limit.
    keys = {}
    hinted = False
    for r in runs:
        k = r.get("image")
        if not k or k not in refs or k in keys or not refs[k]:
            continue
        _,tag,attrs,_ = tree.dom[r["node"]]
        hint = attrs.get("fetchpriority","") if tag=="img" else ""
        keys[k] = hint if hint.isascii() and len(hint) <= 4 else ""
        hinted |= bool(keys[k])
    ordered = list(keys)
    if (hinted or focus) and 1 < len(keys) <= 4096:
        positions = {key:i for i,key in enumerate(keys)} if focus else {}
        visible = tuple(dict.fromkeys(positions[k] for k in focus if k in positions))
        ids = _priority_indices(tree,engine,tuple(keys.values()),visible)
        if ids is not None:
            ordered = [ordered[i] for i in ids]
    return {k:refs[k] for k in ordered}


def _priority_indices(tree, engine, hints, visible):
    # A resize can change every URL without changing priority. Retain only
    # one verified permutation per document, never a request or a response.
    cached = getattr(tree,"_image_priority",None)
    if cached and cached[:3] == (engine,hints,visible):
        return cached[3]
    ids = _command(engine,"image-order",dict(hints=hints,visible=visible) if visible else hints)
    if (isinstance(ids,list) and len(ids)==len(hints) and all(type(i) is int for i in ids)
            and set(ids)==set(range(len(hints)))):
        tree._image_priority = (engine,hints,visible,tuple(ids))
        return tree._image_priority[3]
    return None


def _check_mp4(data, length):
    if len(data)<16 or data[4:8]!=b"ftyp" or not 16<=int.from_bytes(data[:4],"big")<=length:
        raise ValueError("Not an MP4 file")


def _boxes(data):
    """Only nonempty, 32-bit, fully contained boxes are admitted here."""
    while data:
        if len(data)<8:
            raise ValueError("Truncated MP4 header")
        size, kind = struct.unpack_from(">I4s",data)
        if not 8<size<=len(data):
            raise ValueError("Invalid MP4 box")
        yield kind, data[8:size]
        data = data[size:]


def _child(data, kind):
    child, = (payload for tag,payload in _boxes(data) if tag==kind)
    return child


def _fragmented_video(data):
    _check_mp4(data,len(data))
    boxes = _boxes(memoryview(data))
    next(boxes)  # ftyp
    kind, movie = next(boxes,(None,None))
    if kind!=b"moov":
        return False
    codecs = set()
    for kind,track in _boxes(movie):
        if kind in (b"mvhd",b"mvex",b"udta"):
            continue
        if kind!=b"trak":  # In particular, never open a reference movie (rmra).
            return False
        info = _child(_child(track,b"mdia"),b"minf")
        # A single local URL entry with the self-contained flag, never a path.
        refs = _child(_child(info,b"dinf"),b"dref")
        if refs!=struct.pack(">III4sI",0,1,12,b"url ",1):
            return False
        samples = _child(_child(info,b"stbl"),b"stsd")
        (codec,entry), = _boxes(samples[8:])
        if (samples[:8]!=struct.pack(">II",0,1) or entry[:8]!=struct.pack(">Q",1) or
                codec not in (b"avc1",b"mp4a") or codec in codecs):
            return False
        codecs.add(codec)
    if b"avc1" not in codecs:
        return False
    complete = False
    for kind,_ in boxes:
        if kind==b"mfra":
            return complete and next(boxes,None) is None
        if kind!=b"moof" or next(boxes,(None,None))[0]!=b"mdat":
            return False
        complete = True
    return complete


def completed_source(address, source, previous=None):
    """Admit one finished MediaSource from the private top-level snapshot."""
    if type(source) is not dict or set(source)!={"node","videoURL","data"}:
        return None
    node,url,encoded = source["node"],source["videoURL"],source["data"]
    if (type(node) is not int or not 0<node<=2**31 or type(url) is not str or len(url)>8192 or
            type(encoded) is not str or len(encoded)>4*((MAX_SOURCE+2)//3)):
        return None
    try:
        prefix = "blob:"+serialized_origin(address)+"/qh-mse-"
        if not url.startswith(prefix) or not re.fullmatch(r"[1-9]|[1-5][0-9]|6[0-4]",url[len(prefix):]):
            return None
        if source==previous:
            return previous
        data = base64.b64decode(encoded,validate=True)
        if len(data)<=MAX_SOURCE and _fragmented_video(data):
            return source
    except ValueError:
        pass
    return None


class MovieWriter:
    """Write once to the private file. Announce only flushed fast-start prefixes."""
    def __init__(self, engine, output, progress):
        self.engine, self.output, self.progress = engine, output, progress
        self.prefix = bytearray()
        self.written = self.announced = 0
        self.ready = None
        self.lock = threading.Lock()
        self.timer = self.error = None

    def _publish(self, length):
        self.output.flush()
        self.progress.write(struct.pack(">II",length,self.written))
        self.progress.flush()
        self.announced = self.written

    def _flush_pending(self, length):
        with self.lock:
            if self.timer and self.announced < self.written < length:
                try:
                    self._publish(length)
                except OSError as exc:
                    self.error = exc
            self.timer = None

    def stop(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.error:
                raise self.error

    def __call__(self, length, part):
        if self.ready is None:
            self.prefix.extend(part[:256-len(self.prefix)])
            if len(self.prefix) == min(length,256):
                _check_mp4(self.prefix,length)
                self.ready = 0
                if length > 65536:
                    end = _command(self.engine,"mp4-start",dict(length=length,prefix=list(self.prefix)))
                    if type(end) is int and 0 < end < length:
                        self.ready = end
        with self.lock:
            if self.error:
                raise self.error
            self.output.write(part)
            self.written += len(part)
            if self.ready and self.ready <= self.written < length:
                if self.written-self.announced >= 65536:
                    self._publish(length)
                elif self.announced and not self.timer:
                    # A short burst can complete a fragment before the next 64 KiB.
                    self.timer = threading.Timer(0.1,self._flush_pending,(length,))
                    self.timer.start()


def download(address, url, mode, cafile=None, *, stream=None, audio=False):
    site = origin(address)
    if origin(url)!=site:
        raise ValueError("Video origin mismatch")
    media_type = "audio/mp4" if audio else "video/mp4"
    try:
        reply = fetch(url,mode,cafile,within=site,media_types=(media_type,),
                      max_bytes=MAX_VIDEO,deadline=time.monotonic()+35,_body_sink=stream)
    finally:
        if stream is not None:
            stream.stop()
    if stream is not None and stream.written:
        return b""
    data = reply.body
    if reply.status != 200:
        raise ValueError("Not an MP4 file")
    _check_mp4(data,len(data))
    return data


if __name__=="__main__":
    try:
        job = json.loads(sys.stdin.buffer.readline(65536))
        audio = job.get("audio",False)
        if type(audio) is not bool:
            raise ValueError("Invalid media kind")
        writer = MovieWriter(Path(__file__).resolve().parents[1]/"hive-commands",
                             sys.stdout.buffer,sys.stderr.buffer) if job.get("progressive") else None
        sys.stdout.buffer.write(download(job["page"],job["url"],job["mode"],stream=writer,audio=audio))
        sys.stdout.buffer.flush()
    except Exception:
        sys.exit(1)
