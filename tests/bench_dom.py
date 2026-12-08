"""Compare connected ID lookups in two Crownboard builds and a fresh, headless Chrome profile."""
import argparse
import html as markup
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from document import Document
from script import Realm

SOURCE=Path(__file__).with_name("dom_workload.js").read_text()
HTML="<html><head></head><body>"+"".join(f'<i id="item-{i}"></i>' for i in range(600))+'<pre id="result"></pre></body></html>'
ONE="document.getElementById('result').textContent=JSON.stringify(queensWorkload())"


def crown(engine,repeats):
    doc=Document("https://example.test/")
    doc.feed(HTML)
    doc.close()
    realm=Realm(Path(engine).resolve(),"https://example.test/",doc,[])
    try:
        if realm.command(SOURCE,"s") is not True: raise RuntimeError("Workload could not start")
        results=[]
        for i in range(2+repeats):
            if realm.command(ONE,"s") is not True: raise RuntimeError("Lookup failed")
            row=realm.command({"op":"snapshot"})["tree"][0][3][-1][3][-1]
            if i>=2: results.append(json.loads(row[3][0]))
        return results
    finally:
        realm.close()


def chrome(exe,repeats):
    with tempfile.TemporaryDirectory() as tmp:
        doc=Path(tmp)/"lookup.html"
        loop=f"let rows=[]; for (let i=0;i<{2+repeats};i++) rows.push(queensWorkload());"
        doc.write_text(HTML.replace("</body>","<script>"+SOURCE+loop+
                            "document.getElementById('result').textContent=JSON.stringify(rows.slice(2));</script></body>"))
        proc=subprocess.run([exe,"--headless","--disable-gpu","--disable-dev-shm-usage","--no-first-run",
                             "--user-data-dir="+str(Path(tmp)/"profile"),"--dump-dom",doc.as_uri()],
                            check=True,capture_output=True,text=True,timeout=60)
        match=re.search(r'<pre id="result">([^<]+)</pre>',proc.stdout)
        if not match: raise RuntimeError("Chrome did not finish the DOM workload")
        return json.loads(markup.unescape(match[1]))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("engines",nargs="+")
    p.add_argument("--chrome",required=True)
    p.add_argument("--report",type=Path)
    p.add_argument("--repeats",type=int,default=9)
    opt=p.parse_args()
    version=subprocess.check_output([opt.chrome,"--version"],text=True).strip()
    measured={name:crown(name,opt.repeats) for name in opt.engines}
    measured[version]=chrome(opt.chrome,opt.repeats)
    result={name:dict(median_ns_per_lookup=round(statistics.median(x["ms"]*1e6/x["ops"] for x in rows),1),
                      samples=rows) for name,rows in measured.items()}
    for name,row in result.items(): print(name,row["median_ns_per_lookup"],"ns/lookup")
    if opt.report: opt.report.write_text(json.dumps(result,indent=2)+"\n")
