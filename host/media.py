"""User-initiated same-origin MP4 downloads. Never give AVFoundation a web URL."""
import json
import re
import subprocess
import sys
import time
from urllib.parse import urljoin, urlsplit

from styles import screen
from transport import fetch, origin

MAX_VIDEO = 32 * 1024 * 1024
LABEL = "Spela video"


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


def _supported(tree, engine, offers):
    cached = getattr(tree,"_mp4_support",None)
    if cached and cached[:2]==(engine,offers):
        return cached[2]
    try:
        wire = "mp4-types " + json.dumps(offers)
        result = subprocess.run([engine.with_name("hive-commands")],input=wire.encode(),
                                capture_output=True,check=True,timeout=1,env={})
        flags = json.loads(result.stdout)
    except (OSError,ValueError,subprocess.SubprocessError):
        return set()
    if not isinstance(flags,list) or len(flags)!=len(offers) or any(type(b)!=bool for b in flags):
        return set()
    allowed = {offer for offer,ok in zip(offers,flags) if ok}
    tree._mp4_support = (engine,offers,allowed)
    return allowed


def candidates(tree, address, policies, width=1280, engine=None):
    # Until full CSP source expressions are supported, fail closed for restricted media.
    if any(d.strip().lower().split()[:1] in (["media-src"], ["default-src"], ["sandbox"])
           for rule in policies for d in rule.replace(",", ";").split(";")):
        return {}
    choices, offers = {}, {}
    for i, (_, tag, attrs, _) in enumerate(tree.dom):
        if tag != "video" or i in tree.template_content or len(choices)>=16:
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
            if not src or mime not in ("","video/mp4"):
                continue
            try:
                url = urljoin(tree.base,src)
                if mime or urlsplit(url).path.lower().endswith(".mp4"):
                    if origin(url)==origin(address):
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
            except ValueError:
                continue
    supported = _supported(tree,engine,tuple(offers)) if offers else set()
    urls = {}
    for i,options in choices.items():
        for url,codecs in options:
            if not codecs or codecs in supported:
                urls[i] = url
                break
        if len(urls)==16:
            break
    return urls


def pending_posters(tree, model, videos, policy):
    """A player may supply its source only after the user activates it."""
    posters, actions = {}, {}
    clips = {_resource_key(url) for url in videos.values()}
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
            if atom["kind"] == "open" and str(atom["node"]) in posters:
                atoms.append(dict(kind="poster",node=atom["node"],data=""))
            if atom["kind"] == "open" and atom["node"] in actions:
                atoms.append(dict(kind="videoAction",node=atom["node"],data=actions[atom["node"]]))
        model["atoms"] = atoms
    return posters


def insert_controls(tree, model, videos):
    if not videos:
        return
    # Keep source, track and fallback content in the DOM. Only the paint
    # stream of a playable element is replaced, including nested fallback links.
    fallback = set()
    for i, node in enumerate(model["nodes"]):
        if node["parent"] in videos or node["parent"] in fallback:
            fallback.add(i)
    atoms = []
    for atom in model["atoms"]:
        i = atom["node"]
        if i in fallback or (i in videos and atom["kind"] == "text"):
            continue
        atoms.append(atom)
        if atom["kind"]=="open" and i in videos:
            attrs = tree.dom[i][2]
            fields = [attrs.get(key,"")[:160] for key in ("aria-label","title")]
            if tree.video_muted.get(i,"muted" in attrs):
                fields.append("muted")
            atoms.append(dict(kind="video",node=i,data=json.dumps(fields,ensure_ascii=False)))
    model["atoms"] = atoms


def _resource_key(url):
    parts = urlsplit(url)
    return origin(url), parts.path or "/", parts.query


def insert_posters(tree, runs, refs, videos, policy):
    """Use the ordinary image loader, limits and CSP for visible video stills."""
    clips = {_resource_key(url) for url in videos.values()}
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
    # The native viewport can promote existing links, never supply a URL.
    # This internal priority is longer than any admitted author hint.
    for i in focus:
        r = runs[i]
        if (r.get("kind") == "image" and not r.get("visual") and r.get("image") in keys
                and r.get("href","").startswith("https://")):
            keys[r["image"]] = "@view"
            hinted = True
    ordered = list(keys)
    if hinted and 1 < len(keys) <= 4096:
        ids = _priority_indices(tree,engine,tuple(keys.values()))
        if ids is not None:
            ordered = [ordered[i] for i in ids]
    return {k:refs[k] for k in ordered}


def _priority_indices(tree, engine, hints):
    # A resize can change every URL without changing priority. Retain only
    # one verified permutation per document, never a request or a response.
    cached = getattr(tree,"_image_priority",None)
    if cached and cached[:2] == (engine,hints):
        return cached[2]
    try:
        request = "image-order " + json.dumps(hints)
        answer = subprocess.run([engine.with_name("hive-commands")],input=request.encode(),
                                capture_output=True,check=True,timeout=1,env={})
        ids = json.loads(answer.stdout)
    except (OSError,ValueError,subprocess.SubprocessError):
        return None
    if (isinstance(ids,list) and len(ids)==len(hints) and all(type(i) is int for i in ids)
            and set(ids)==set(range(len(hints)))):
        tree._image_priority = (engine,hints,tuple(ids))
        return tree._image_priority[2]
    return None


def download(address, url, mode, cafile=None):
    site = origin(address)
    if origin(url)!=site:
        raise ValueError("Video origin mismatch")
    reply = fetch(url,mode,cafile,within=site,media_types=("video/mp4",),
                  max_bytes=MAX_VIDEO,deadline=time.monotonic()+35)
    data = reply.body
    if reply.status != 200 or len(data)<16 or data[4:8]!=b"ftyp" or not 16<=int.from_bytes(data[:4],"big")<=len(data):
        raise ValueError("Not an MP4 file")
    return data


if __name__=="__main__":
    try:
        job = json.loads(sys.stdin.buffer.readline(65536))
        sys.stdout.buffer.write(download(job["page"],job["url"],job["mode"]))
    except Exception:
        sys.exit(1)
