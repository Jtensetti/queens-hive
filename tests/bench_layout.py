"""Measure Bee parse/cascade/layout on the same document. No network or paint time."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"host"))
from document import Document

def measure(binaries, repeats):
    tree = Document("https://example.test/")
    rules = "".join(f".feed > .item{i} {{color: #{i:06x}}}" for i in range(24))
    rows = "".join(f'<p class="item{i%24}"><b>Artikel {i}</b> och en länk <a href="/{i}">Läs</a></p>' for i in range(150))
    tree.feed(f'<style>{rules}</style><main class="feed">{rows}</main>')
    data = json.dumps(tree.finish()).encode()
    samples = [[] for _ in binaries]
    digest = None
    for turn in range(repeats+1):
        for j in range(len(binaries)):
            i=(turn+j)%len(binaries)
            start = time.perf_counter()
            result = subprocess.run([binaries[i]],input=data,capture_output=True,check=True)
            elapsed = (time.perf_counter()-start)*1000
            semantic = hashlib.sha256(json.dumps(json.loads(result.stdout),sort_keys=True).encode()).hexdigest()
            if digest is not None and digest != semantic:
                raise RuntimeError("The engines produced different render commands")
            digest = semantic
            if turn: samples[i].append(elapsed)
    for name, timings in zip(binaries,samples):
        print(f"{name}: {len(tree.nodes)} nodes, {repeats} runs, median {statistics.median(timings):.1f} ms")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("engines",nargs="+")
    p.add_argument("--repeats",type=int,default=5)
    opts=p.parse_args()
    measure(opts.engines,opts.repeats)
