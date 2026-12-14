"""Use the same locked .any.js sources as the isolated engine, in each reference browser."""
import asyncio
import json
from pathlib import Path
import sys
from playwright.async_api import async_playwright

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wpt_params import CALLBACK, LOCK, OUT, source
import reference_modules
import reference_geometry


async def run(browser, files, harness):
    report = dict(version=browser.version, passed=0, total=0, incomplete=0, files={})
    for name, body in files.items():
        page = await browser.new_page()
        try:
            # One fresh Window for each file, with upstream testharness and no
            # external scripts. Mark end of the synchronous test definitions.
            # testharness must subscribe to the window load event during parsing.
            scripts = (harness,"setup({explicit_done:true,output:false});"+CALLBACK,body,"done();")
            if any("</script" in code.lower() for code in scripts):
                raise ValueError("Script cannot be embedded as-is")
            await page.set_content("<!doctype html><meta charset=utf-8><title>URL and URLSearchParams</title>"
                                   + "".join("<script>"+code+"</script>" for code in scripts))
            await page.wait_for_function("() => !!window.__wpt",timeout=6000)
            result = await page.evaluate("window.__wpt")
            if result["status"]!=0 or not result["cases"]:
                report["incomplete"]+=1
            report["passed"]+=sum(row["status"]==0 for row in result["cases"])
            report["total"]+=len(result["cases"])
        except Exception as exc:
            result = {"error":str(exc)[:240]}
            print(name,result,flush=True)
            report["incomplete"]+=1
        finally:
            await page.close()
        report["files"][name]=result
    return report


async def main():
    OUT.mkdir(exist_ok=True,parents=True)
    suite={key:source(key) for key in LOCK["sources"]}
    harness=suite.pop("resources/testharness.js")
    # Keep the separate behavior comparisons out of the WPT case counts.
    results=dict(revision=LOCK["revision"],browsers={},moduleCases={},geometry={})
    async with async_playwright() as pw:
        for name in ("chromium","chrome","webkit","firefox"):
            browser=await pw.chromium.launch(channel="chrome") if name=="chrome" else await getattr(pw,name).launch()
            try:
                row=await run(browser,suite,harness)
                comparisons=await reference_modules.run(browser)
                try:
                    geometry=await reference_geometry.compare(browser)
                except Exception as exc:
                    geometry={"errors":[type(exc).__name__]}
            finally:
                await browser.close()
            results["browsers"][name]=row
            results["moduleCases"][name]=comparisons
            results["geometry"][name]=geometry
            if "rows" in geometry:
                print(name,"geometry",geometry["matched"],"/",len(geometry["rows"]),
                      "CSS",geometry["css"]["matched"],"/",len(geometry["css"]["rows"]),flush=True)
            print(name,"module comparisons",sum(r["matched"] for r in comparisons.values()),"/",len(comparisons),flush=True)
            print(name,row["version"],row["passed"],"/",row["total"],"incomplete",row["incomplete"],flush=True)
            (OUT/"references.json").write_text(json.dumps(results,indent=2)+"\n")
    return (any(row["incomplete"] or row["total"]!=115 for row in results["browsers"].values())
            or any(g["errors"] or len(g["rows"])!=33 or len(g["css"]["rows"])!=12
                   for g in results["geometry"].values())
            or any("error" in r for cases in results["moduleCases"].values() for r in cases.values()))


if __name__=="__main__":
    raise SystemExit(asyncio.run(main()))
