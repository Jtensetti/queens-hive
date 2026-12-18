"""Run unmodified, hash-locked WPT .any.js files with upstream testharness in shell mode."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".build/wpt"
LOCK = json.loads(Path(__file__).with_suffix(".lock.json").read_text())
CALLBACK = """
add_completion_callback((tests,status) => {
    globalThis.__wpt = {status:status.status, message:status.message,
        cases:tests.map(t=>({name:t.name,status:t.status,message:t.message}))};
});
"""


def source(path):
    dest = OUT/Path(path).name
    if not dest.exists():
        url = "https://raw.githubusercontent.com/web-platform-tests/wpt/" + LOCK["revision"] + "/" + path
        data = subprocess.check_output(["curl","--fail","--silent","--show-error","--max-time","20","--retry","2",url])
    else:
        data = dest.read_bytes()
    if hashlib.sha256(data).hexdigest() != LOCK["sources"][path]:
        raise ValueError(f"WPT hash mismatch: {path}")
    if not dest.exists():
        dest.write_bytes(data)
    return data.decode("utf-8")


def run_realm(code):
    # No Document is installed yet. testharness selects its standalone shell
    # environment. After completion, retrieve results via a local DOM snapshot.
    init = dict(op="init",base="https://example.test/",location={},tree=[])
    messages = [("s",code),("d",init),("s","document.documentElement.setAttribute('results',JSON.stringify(__wpt))"),
                ("d",dict(op="snapshot"))]
    wire = "".join(kind+json.dumps(payload)+"\n" for kind,payload in messages)
    job = subprocess.run([ROOT/".build/crownboard-js"],input=wire,text=True,capture_output=True,timeout=10,check=True)
    lines = [json.loads(row) for row in job.stdout.splitlines()]
    if len(lines)!=4 or any(isinstance(v,dict) and "error" in v for v in lines):
        raise ValueError(f"Realm failed to run WPT: {job.stdout[:250]}")
    return json.loads(lines[-1]["tree"][0][2]["results"])


def run_unit(code):
    # Optional component check for development machines. This mode exercises
    # JS sources only. CI uses the isolated binary and never falls back to this.
    files = ("web_types.js","url_search_params.js","form_data.js","geometry.js", "media_source.js", "dom.js")
    runtime = ";\n".join((ROOT/"runtime"/name).read_text() for name in files)
    script = OUT/"unit.js"
    script.write_text(runtime+";\n"+code+"\n;Promise.resolve().then(()=>print(JSON.stringify(__wpt)));\n")
    output = subprocess.check_output([ROOT/".cache/quickjs/qjs",script],timeout=10)
    return json.loads(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit", action="store_true", help="Standalone JS source check with pinned qjs")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True,parents=True)
    suite = {path:source(path) for path in LOCK["sources"]}
    harness = suite.pop("resources/testharness.js")
    report = dict(revision=LOCK["revision"],runner="quickjs-unit" if args.unit else "crownboard-js",
                  files={},passed=0,total=0,incomplete=0)
    for name,body in suite.items():
        try:
            result = (run_unit if args.unit else run_realm)(harness+"\n"+CALLBACK+"\n"+body)
            if result["status"]!=0 or not result["cases"]:
                report["incomplete"] += 1
            for case in result["cases"]:
                report["total"] += 1
                if case["status"]==0:
                    report["passed"] += 1
                else:
                    print(name,case["name"],case["status"],case["message"])
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
            result = {"error":str(exc)[:240]}
            print(name,result)
            report["incomplete"] += 1
        report["files"][name] = result
    (OUT/(report["runner"]+".json")).write_text(json.dumps(report,indent=2)+"\n")
    print(f'{report["runner"]}: {report["passed"]}/{report["total"]} passed, {report["incomplete"]} incomplete files')
    return report["incomplete"] or report["total"]!=115 or report["passed"]!=report["total"]


if __name__=="__main__":
    raise SystemExit(main())
