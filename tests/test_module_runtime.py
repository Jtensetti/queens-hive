"""Static imports in one isolated page resolve exclusively to registered sources."""
import unittest

import test_realm_lock as realm

ERROR = {"error":"JavaScript exception"}


def register(path, source):
    return "r", {"path":path, "source":source}


class ModuleRuntime(unittest.TestCase):
    def exchange(self, messages, *args):
        return realm.RealmLock.exchange(self,messages,*args)

    def test_graph_shares_dependency_and_uses_query_identity(self):
        messages = [
            register("/js/main.js?v=1", """
                import { value } from './lib/a.js'
                import { suffix } from '/shared.js?v=1'
                if (value+suffix!=='Öppet!') throw 1
                globalThis.count++
            """),
            register("/js/lib/a.js","export { value } from '../../shared.js?v=1'"),
            register("/shared.js?v=1", """
                globalThis.count=(globalThis.count||0)+1
                export const value='Öppet', suffix='!'
                export function then() { throw 1 }
            """),
            register("/shared.js?v=2", "globalThis.count+=5"),
            ("s","if ('count' in globalThis) throw 1"),
            ("x","/js/main.js?v=1"), ("x","/shared.js?v=1"), ("x","/js/main.js?v=1"),
            ("s","if (count!==2) throw 1"), ("x","/shared.js?v=2"),
            ("s","if (count!==7) throw 1"),
        ]
        for switches in ((),(realm.LOCK,)):
            self.assertEqual(self.exchange(messages,*switches), [True]*len(messages))

    def test_no_aliases_or_external_resolution_even_when_cached(self):
        imports = ['lib.js','https://other.test/lib.js','//host/lib.js','../../lib.js',
                   '/x/../lib.js','./%6cib.js','./lib.js#','./lib.js?','./lib.js?x=1',
                   './lib.js\\0alias', '/lib.js\\u0000more', 'file:///lib.js']
        for switches in ((),(realm.LOCK,)):
            rows = [register("/lib.js","export const x=1")]
            rows += [register(f"/m{i}.js",'import "'+s+'"') for i,s in enumerate(imports)]
            rows += [register("/json.js",'import "./lib.js" with {type:"json"}')]
            n = len(rows)
            rows += [("x","/lib.js"),("x","/json.js")]
            rows += [("x",f"/m{i}.js") for i in range(len(imports))]
            rows += [("m",'import "/lib.js"'), ("s","1")]
            self.assertEqual(self.exchange(rows,*switches), [True]*(n+1)+[ERROR]*(len(imports)+2)+[True])

    def test_failed_module_does_not_stop_later_scripts_or_repeat_effects(self):
        for bad in ('import "./unavailable.js"', 'export let bad =',
                    'globalThis.count++; throw 1', 'await Promise.reject(1)', 'await new Promise(()=>{})'):
            messages = [
                register('/bad.js',bad), register('/good.js','globalThis.ok=true'),
                ('s','globalThis.count=0'), ('x','/bad.js'), ('x','/bad.js'),
                ('x','/good.js'), ('s','if (!globalThis.ok || count>1) throw 1')
            ]
            self.assertEqual(self.exchange(messages,realm.LOCK),[True]*3+[ERROR]*2+[True]*2)

    def test_static_cycle_reuses_in_progress_module_records(self):
        messages = [
            register('/a','import "./b"; globalThis.a=(globalThis.a||0)+1'),
            register('/b','import "./a"; globalThis.b=(globalThis.b||0)+1'),
            register('/self','import "./self"; globalThis.selfRuns=(globalThis.selfRuns||0)+1'),
            register('/c','export const c=1'),
            ('x','/a'), ('x','/b'), ('x','/self'), ('x','/self'), ('x','/c'),
            ('s','if (a!==1 || b!==1 || selfRuns!==1) throw 1'),
        ]
        self.assertEqual(self.exchange(messages), [True]*len(messages))

    def test_lock_preserved_and_no_dynamic_loader(self):
        rows = [realm.PROBE,register('/lib.js','globalThis.called=true'),
                register('/app.js',realm.CHECK_LOCK+"""
                    import('./lib.js').then(()=>globalThis.loaded=true,()=>globalThis.blocked=true)
                """),('x','/app.js'),realm.PROBE,
                ('s','if (globalThis.called || globalThis.loaded || !globalThis.blocked) throw 1')]
        self.assertEqual(self.exchange(rows,realm.LOCK),[True]*len(rows))

    def test_registration_is_bounded_and_sealed_per_document(self):
        bad = ["", '/', './m', '/..', '/a/.', '/./a', '//a', '/a//b','/a/b/', '/a?', '/b?abc/',
               '/a\\b','/a#x','/b\x00c','/x y','/'+'x'*2048]
        rows = [register(path,'') for path in bad] + [('r',None), ('r',{}),register('/a',False)]
        rows += [register('/a',''),register('/a','throw 1'),('x','/a'),register('/b','')]
        self.assertEqual(self.exchange(rows), [ERROR]*(len(bad)+3)+[True,ERROR,True,ERROR])
        self.assertEqual(self.exchange([('x','/a')]),[ERROR])
        rows = [('s','Object.prototype.source="globalThis.called=true"'), ('r',{"path":"/a"}),
                register('/a',''), ('x',None), ('x',['/a']), ('x','/a\x00tail'), ('x','/a'),
                ('s','if(globalThis.called) throw 1')]
        self.assertEqual(self.exchange(rows), [True,ERROR,True]+[ERROR]*3+[True]*2)
        self.assertEqual(self.exchange([register('/'+str(i),'') for i in range(25)]), [True]*24+[ERROR])
        self.assertEqual(self.exchange([register('/a',' '*1048576),register('/b','x')]), [True,ERROR])
