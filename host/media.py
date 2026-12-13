"""User-initiated same-origin MP4 downloads. Never give AVFoundation a web URL."""
import json
import sys
import time
from urllib.parse import urljoin, urlsplit

from transport import fetch, origin

MAX_VIDEO = 32 * 1024 * 1024
LABEL = "Spela video i helskärm"


def candidates(tree, address, policies):
    # Until full CSP source expressions are supported, fail closed for restricted media.
    if any(d.strip().lower().split()[:1] in (["media-src"], ["default-src"], ["sandbox"])
           for rule in policies for d in rule.replace(",", ";").split(";")):
        return {}
    urls = {}
    for i, (_, tag, attrs, _) in enumerate(tree.dom):
        if tag != "video" or i in tree.template_content or len(urls) >= 16:
            continue
        options = [attrs] if "src" in attrs else (
            tree.dom[j][2] for j in tree.nodes[i]["children"] if tree.dom[j][1]=="source")
        for option in options:
            src = option.get("src","").strip()
            mime = option.get("type","").split(";")[0].strip().lower()
            if not src or mime not in ("","video/mp4"):
                continue
            try:
                url = urljoin(tree.base,src)
                if mime or urlsplit(url).path.lower().endswith(".mp4"):
                    if origin(url)==origin(address):
                        urls[i] = url
                        break
            except ValueError:
                continue
    return urls


def insert_controls(model, videos):
    if not videos:
        return
    atoms = []
    for atom in model["atoms"]:
        atoms.append(atom)
        if atom["kind"]=="open" and atom["node"] in videos:
            atoms.append(dict(kind="text",node=atom["node"],data=LABEL))
    model["atoms"] = atoms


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
