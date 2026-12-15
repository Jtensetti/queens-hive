"""Exercise the actual page process and the native CSP code-generation lock."""
import json
import os
from pathlib import Path
import resource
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

    def test_current_script_protocol_accepts_only_init_approved_parser_nodes(self):
        tree=[[1,"html",{},[[2,"body",{},[[3,"script",{"id":"approved"},[]],
                                              [4,"script",{"id":"other"},[]]]]]]]
        init=("d",{"op":"init","base":"https://example.test/","location":{},
                   "tree":tree,"scriptNodes":[3]})
        messages=[init,
                  ("c",{"node":4,"source":"throw Error('must not run')"}),
                  ("s","if(document.currentScript!==null)throw Error('stale')"),
                  ("c",{"node":3,"source":
                        "if(document.currentScript?.id!=='approved')throw Error('identity')"})]
        answers=self.exchange(messages)
        self.assertEqual(answers[0],True)
        self.assertEqual(answers[1],{"error":"JavaScript exception"})
        self.assertEqual(answers[2:], [True,True])

    def test_resource_failure_cannot_grant_execution_or_be_replayed(self):
        tree=[[1,"html",{},[[2,"script",{"src":"/missing"},[]]]]]
        init=("d",{"op":"init","base":"https://example.test/","location":{},
                   "tree":tree,"scriptNodes":[],"resourceNodes":[2]})
        event=("e",{"op":"scriptEvent","node":2,"loaded":False})
        answers=self.exchange([init,("c",{"node":2,"source":"1"}),event,event])
        self.assertEqual(answers,[True,{"error":"JavaScript exception"},True,False])

    def test_current_script_init_rejects_duplicate_unknown_and_oversized_tables(self):
        scripts=[[n,"script",{},[]] for n in range(3,68)]
        tree=[[1,"html",{},[[2,"body",{},scripts]]]]
        base={"op":"init","base":"https://example.test/","location":{},"tree":tree}
        cases=([3,3],[2],list(range(3,68)))
        for nodes in cases:
            with self.subTest(nodes=len(nodes)):
                self.assertEqual(self.exchange([("d",{**base,"scriptNodes":nodes})]),[False])

    def test_current_script_command_rejects_non_object_and_non_string_source(self):
        tree=[[1,"html",{},[[2,"body",{},[[3,"script",{},[]]]]]]]
        init=("d",{"op":"init","base":"https://example.test/","location":{},
                   "tree":tree,"scriptNodes":[3]})
        answers=self.exchange([init,("c","source"),("c",{"node":3,"source":4}),
                               ("s","if(document.currentScript!==null)throw Error('stale')")])
        self.assertEqual(answers[0],True)
        self.assertEqual(answers[1:3],[{"error":"JavaScript exception"}]*2)
        self.assertEqual(answers[3],True)

    def test_unknown_switch_is_rejected(self):
        for args in [("--unknown",), (LOCK,"--unknown")]:
            result = subprocess.run([BINARY,*args], input=b"", capture_output=True, timeout=5)
            self.assertEqual(result.returncode,64)

    def test_page_scripts_share_one_cpu_budget(self):
        # Fixed QuickJS work, rather than Date.now(), makes this consume CPU
        # independently of how often the operating system schedules the child.
        source = "{let x=0;for(let i=0;i<100000;i++)x=(x+i)|0;if(x!==704982704)throw 1}"
        messages = [INIT] + [("s",source)]*4096 + [("d",{"op":"snapshot"})]
        wire = "".join(kind + json.dumps(value) + "\n" for kind,value in messages)
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        run = subprocess.run([BINARY],input=wire,text=True,capture_output=True,env={},timeout=20)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu = after.ru_utime+after.ru_stime-before.ru_utime-before.ru_stime
        # Every individual loop is far below 0.75 CPU seconds. Later scripts
        # are rejected by the shared allowance while an ordinary DOM command
        # proves the realm lives. Startup and wire work keep the observed
        # child-process total slightly outside the page-code-only budget.
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertGreater(cpu,2.5)
        self.assertLess(cpu,5.0)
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
