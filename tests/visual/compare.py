"""One fixed viewport, no login, no interactions. Reference browsers are test-only."""
import asyncio
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from statistics import median

import numpy as np
from PIL import Image
from playwright.async_api import async_playwright

OUT = Path(".build/visual")
OUT.mkdir(exist_ok=True,parents=True)
SITES = Path(__file__).with_name("sites.txt").read_text().splitlines()
WIDTH,HEIGHT = 1280,800


def paint(index,url,target):
    name = str(index)
    data = OUT/(name+".json")
    request = json.dumps(dict(address=url,mode="compatible",width=WIDTH))+"\n"
    try:
        job = subprocess.run([os.environ["QH_PYTHON"],"host/browser.py",".build/hive-page"],
                             input=request.encode(),capture_output=True,timeout=32,check=True)
        page = json.loads(job.stdout)
        if page.get("httpStatus",200)>=400:
            return f"HTTP {page['httpStatus']}"
        if not any(r["kind"]=="image" and r["image"] or r["kind"]=="text" and r["data"].strip() for r in page["runs"]):
            return "empty document"
        if isinstance(target,BytesIO):
            frame = subprocess.run([".build/snapshot",str(WIDTH),"-"],input=job.stdout,
                                   check=True,capture_output=True,timeout=12)
            target.write(frame.stdout)
            return "ok"
        data.write_bytes(job.stdout)
        subprocess.run([".build/snapshot",str(WIDTH),name],check=True,capture_output=True,timeout=12)
        return "ok"
    except subprocess.CalledProcessError as e:
        if isinstance(target,BytesIO):
            return "process failed"
        if e.stdout:
            try:
                error = json.loads(e.stdout).get("error")
                if error:
                    return str(error)[:160]
            except (ValueError, AttributeError):
                pass
        return e.stderr.decode(errors="replace").strip().splitlines()[-1][:160] if e.stderr else "process failed"
    except Exception as e:
        return type(e).__name__
    finally:
        data.unlink(missing_ok=True)


async def capture(browser,url,path):
    context = await browser.new_context(viewport={"width":WIDTH,"height":HEIGHT},locale="sv-SE",
                                        device_scale_factor=1,accept_downloads=False)
    try:
        page = await context.new_page()
        response = await page.goto(url,wait_until="domcontentloaded",timeout=16000)
        if not response or response.status>=400:
            return f"HTTP {response.status}" if response else "no response"
        try:
            await page.wait_for_load_state("load",timeout=3500)
        except Exception:
            pass
        if isinstance(path,BytesIO):
            path.write(await page.screenshot(animations="disabled",timeout=5500))
        else:
            await page.screenshot(path=path,animations="disabled",timeout=5500)
        return "ok"
    except Exception as e:
        if isinstance(path,BytesIO):
            return type(e).__name__
        return str(e).splitlines()[0][:130]
    finally:
        await context.close()


def pixel_digest(path):
    # Compare live captures even when PNG metadata or compression changes.
    with Image.open(path) as image:
        assert image.size==(WIDTH,HEIGHT)
        return sha256(image.convert("RGB").tobytes()).hexdigest()


def similarity(a,b):
    def read(path):
        with Image.open(path) as image:
            assert image.size==(WIDTH,HEIGHT)
            return np.asarray(image.convert("RGB"),dtype=np.int16)
    x,y = read(a),read(b)
    mask = (np.minimum(x,y)<245).any(axis=2)
    if mask.sum()<512:
        return None
    diff = np.abs(x-y).max(axis=2)
    return round(100*float((diff[mask]<=16).mean()),2)


async def main():
    assert len(SITES)==len(set(SITES))==100
    loop=asyncio.get_running_loop()
    limit=asyncio.Semaphore(2)
    async with async_playwright() as pw:
        engines={"chrome":await pw.chromium.launch(channel="chrome"),
                 "chromium":await pw.chromium.launch(),
                 "webkit":await pw.webkit.launch(),
                 "firefox":await pw.firefox.launch()}
        versions = {key:browser.version for key,browser in engines.items()}
        async def sample(i,site):
            async with limit:
                url="https://"+site
                # Keep the fixed comparisons, but retain only scores for media sites.
                private = site in ("www.youtube.com","www.pornhub.com")
                paths={name:BytesIO() if private else OUT/f"{i}-{name}.png" for name in engines}
                paths["crownboard"]=BytesIO() if private else OUT/f"{i}.png"
                status=await asyncio.gather(loop.run_in_executor(None,paint,i,url,paths["crownboard"]),
                    *(capture(browser,url,paths[key]) for key,browser in engines.items()))
                row=dict(url=url,status=dict(zip(["crownboard",*engines],status)))
                if not private:
                    row["pixel_sha256"] = {name:pixel_digest(path) for name,path in paths.items()
                                           if row["status"][name]=="ok"}
                for name in engines:
                    if row["status"]["crownboard"] == row["status"][name] == "ok":
                        row["crownboard_vs_"+name] = similarity(paths["crownboard"],paths[name])
                    if name != "chrome" and row["status"][name] == row["status"]["chrome"] == "ok":
                        row[name+"_vs_chrome"] = similarity(paths[name],paths["chrome"])
                print(i,row,flush=True)
                return row
        results=await asyncio.gather(*(sample(i,s) for i,s in enumerate(SITES)))
        for browser in engines.values():
            await browser.close()
    summary = {"versions":versions, "addresses":len(results),
               "captured":{name:sum(r["status"][name]=="ok" for r in results)
                           for name in ("crownboard",*engines)}, "pairs":{}}
    for key in sorted({k for row in results for k in row if "_vs_" in k}):
        matched = [r[key] for r in results if r.get(key) is not None]
        summary["pairs"][key] = dict(count=len(matched), missing=len(results)-len(matched),
                                     median=median(matched) if matched else None,
                                      at_least_98=sum(score >= 98 for score in matched))
    (OUT/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(summary)
    (OUT/"report.json").write_text(json.dumps(results,indent=2,ensure_ascii=False)+"\n")

if __name__=="__main__":
    asyncio.run(main())
