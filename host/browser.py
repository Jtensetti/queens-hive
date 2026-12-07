"""Navigation worker. The only executable given page data is the fixed Bee program."""
import base64
import html
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urljoin, urlsplit

from assets import IMAGES, assets
from document import Document
from transport import fetch, validate

RESOURCES = Path(__file__).resolve().parents[1] / "resources"
LOCAL = {"hive:home": "home.html", "hive:keys": "keys.html", "hive:engine": "engine.html"}


def navigate(address, mode, engine, resources=RESOURCES, *, cafile=None):
    local = address in LOCAL
    if local:
        source = (resources / LOCAL[address]).read_text(encoding="utf-8")
        security = "Lokal sida"
    else:
        reply = fetch(address, mode, cafile=cafile)
        source, address = reply.body, reply.address
        if reply.media == "text/plain":
            source = "<pre>" + html.escape(source) + "</pre>"
        security = f"{reply.tls} · {reply.group} · {reply.cipher}"
    tree = Document(address)
    tree.feed(source)
    sheets = {} if local else assets(((v, v) for kind, v in tree.styles if kind == "url"),
                                     tree.base, address, mode, cafile, media=("text/css",), count=4, size=48*1024)
    model = tree.finish(sheets)
    process = subprocess.run([engine], input=json.dumps(model, ensure_ascii=False), capture_output=True,
                             text=True, encoding="utf-8", timeout=15)
    if process.returncode:
        raise ValueError("Bee kunde inte rendera dokumentet. " + process.stderr[:200])
    runs = json.loads(process.stdout)
    for run in runs:
        href = run["href"]
        if href:
            if local and href in LOCAL:
                continue
            url = urljoin(tree.base, href)
            try:
                validate(url)
            except ValueError:
                url = ""
            run["href"] = url
    visible = {r["image"] for r in runs if r["kind"] == "image"}
    pictures = {} if local or not visible else assets(((k, v) for k, v in tree.images.items() if k in visible),
                                                       tree.base, address, mode, cafile, media=IMAGES, count=8, size=384*1024)
    images = {}
    for r in runs:
        if r["kind"] == "image":
            key = r["image"]
            url = tree.images.get(key, "")
            if key in pictures and url not in images:
                images[url] = base64.b64encode(pictures[key]).decode("ascii")
            r["image"] = url if key in pictures else ""
    title = " ".join("".join(tree.titles).split())[:256]
    return dict(address=address, title=title or urlsplit(address).hostname or address,
                security=security, runs=runs, images=images)


if __name__ == "__main__":
    try:
        job = json.load(sys.stdin)
        print(json.dumps(navigate(job["address"], job["mode"], Path(sys.argv[1]).resolve()), ensure_ascii=False))
    except Exception as error:
        print(json.dumps({"error": str(error) or type(error).__name__}))
        sys.exit(1)
