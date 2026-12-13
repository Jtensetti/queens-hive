"""Exercise the actual page process and the native CSP code-generation lock."""
import json
import os
from pathlib import Path
import subprocess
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
