"""Exercise the actual page process and the native CSP code-generation lock."""
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page")).with_name("crownboard-js")
LOCK = "--restrict-codegen"
PROBE = ("d", {"op":"codegenLocked"})
INIT = ("d", {"op":"init", "base":"https://example.test/", "location":{}, "tree":[]})

CHECK_LOCK = """
    const arg={};
    if (eval(arg)!==arg) throw Error("non-string eval changed");
    const calls=[
        () => eval("2 + 2"),
        () => (0,eval)("2 + 2"),
        () => Function("return 4"),
        () => new Function("return 4"),
        () => (function(){}).constructor("return 4"),
        () => (function*(){}).constructor("yield 4"),
        () => (async function(){}).constructor("return 4"),
        () => (async function*(){}).constructor("yield 4"),
        () => Reflect.construct(Function,["return 4"]),
    ];
    for (const compile of calls) {
        try { compile(); } catch (e) { if (e instanceof EvalError) continue; throw e; }
        throw Error("unexpected code generation");
    }
"""


class RealmLock(unittest.TestCase):
    def exchange(self, messages, *args):
        wire = "".join(kind + json.dumps(value) + "\n" for kind, value in messages)
        run = subprocess.run([BINARY, *args], input=wire, text=True, capture_output=True,
                             env={}, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        answers = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual(len(answers), len(messages))
        return answers

    def test_locked_classic_and_module(self):
        messages = [PROBE, INIT, ("s",CHECK_LOCK), ("m",CHECK_LOCK), PROBE]
        self.assertEqual(self.exchange(messages, LOCK), [True]*len(messages))

    def test_replacing_globals_does_not_unlock_original_functions(self):
        source = """
            const run=eval, ctor=Function;
            globalThis.eval=globalThis.Function=() => 0;
            let blocked=0;
            for (const compile of [run,ctor,(()=>{}).constructor]) {
                try { compile("1"); } catch (e) { if (e instanceof EvalError) blocked++; }
            }
            if (blocked!==3) throw Error("lock lost");
        """
        self.assertEqual(self.exchange([PROBE, ("s",source), PROBE], LOCK), [True]*3)

    def test_default_realm_keeps_codegen(self):
        script='if (eval("2+2")!==4 || Function("return 1")()!==1) throw Error("disabled");'
        probe, result = self.exchange([PROBE, ("s",script)])
        self.assertIsNot(probe, True)
        self.assertIs(result, True)

    def test_unknown_switch_is_rejected(self):
        for args in [("--unknown",), (LOCK,"--unknown")]:
            result = subprocess.run([BINARY,*args], input=b"", capture_output=True, timeout=5)
            self.assertEqual(result.returncode,64)

    def test_page_scripts_share_one_cpu_budget(self):
        source = "{const end=Date.now()+450;while(Date.now()<end){}}"
        messages = [INIT] + [("s",source)]*12 + [("d",{"op":"snapshot"})]
        wire = "".join(kind + json.dumps(value) + "\n" for kind,value in messages)
        started = time.monotonic()
        run = subprocess.run([BINARY],input=wire,text=True,capture_output=True,env={},timeout=6)
        elapsed = time.monotonic()-started
        # Every individual loop is below 0.75 s. Later scripts are rejected
        # near four seconds while an ordinary DOM command proves the realm lives.
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertGreater(elapsed,2.5)
        self.assertLess(elapsed,5.25)
        answers = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual(len(answers),len(messages))
        self.assertTrue(any(answer=={"error":"JavaScript budget"} for answer in answers))
        self.assertIn("tree",answers[-1])

    @unittest.skipUnless(hasattr(signal,"SIGSTOP"),"requires POSIX process suspension")
    def test_scheduler_delay_does_not_spend_page_cpu_budget(self):
        process = subprocess.Popen([BINARY],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE,text=True,env={})
        try:
            process.stdin.write(INIT[0]+json.dumps(INIT[1])+"\n")
            process.stdin.flush()
            self.assertEqual(json.loads(process.stdout.readline()),True)
            # This remains below the 0.75 s command allowance. Suspend the
            # process while it is running to emulate a loaded CI host.
            source="{const end=Date.now()+500;while(Date.now()<end){}}"
            process.stdin.write("s"+json.dumps(source)+"\n")
            process.stdin.flush()
            time.sleep(0.1)
            os.kill(process.pid,signal.SIGSTOP)
            time.sleep(1)
            os.kill(process.pid,signal.SIGCONT)
            process.stdin.close()
            process.stdin = None
            output,error = process.communicate(timeout=5)
            self.assertEqual(process.returncode,0,error)
            self.assertEqual([json.loads(line) for line in output.splitlines()],[True])
        finally:
            if process.poll() is None:
                os.kill(process.pid,signal.SIGCONT)
                process.kill()
                process.wait()
