"""One selector grammar for DOM queries, matching and closest ancestors."""
from contextlib import closing
import unittest
from test_page import Document,ENGINE
from script import Realm

SITE="https://library.test/"
HTML="""<!doctype html><main id="box"><section class="list">
<a id="one" data-cssvars="in" class="card">One</a>
<a id="two" data-cssvars="out" class="card" hidden>Two</a>
<a id="three" data-cssvars="in" title="a),b">Three</a>
</section><a id="four" class="card">Four</a></main>"""
CHECKS = [
    ('[data-cssvars]:not([data-cssvars="out"])', 'one,three'),
    ('a:not([hidden], .list > :last-child)', 'one,four'),
    (':is(.list a, main > a):where(.card, [hidden]):not(#two)', 'one,four'),
    ('a:is(:not(.card), :where(#one, #two))', 'one,two,three'),
    ('a:NOT(:is([hidden], [title="a),b"]))', 'one,four'),
    ('a:where(.bad:unknown, main > a)', 'four'),
    ('a:is(.bad:unknown)', ''),
    (':is(:scope > a, :scope > section > :first-child)', 'one,four'),
    ('a:not(:not(.card))', 'one,two,four'),
]
SCRIPT="""
const check=ok=>{if(!ok)throw Error('check failed')};
const box=document.querySelector('#box'), one=document.querySelector('#one');
"""


class FunctionalSelectors(unittest.TestCase):
    def execute(self,script):
        tree=Document(SITE)
        tree.feed(HTML)
        tree.close()
        with closing(Realm(ENGINE,SITE,tree,[('s',SCRIPT+script)],restricted=True)) as realm:
            self.assertEqual(realm.errors,0)
            self.assertEqual(realm.command({'op':'requests'}),[])

    def test_select_and_combine(self):
        import json
        self.execute("for(const [q,expected] of "+json.dumps(CHECKS)+"""){
            const nodes=box.querySelectorAll(q);
            check(Array.from(nodes,n=>n.id).join()===expected);
            check(box.querySelector(q)===(nodes[0]??null));
        }""")

    def test_cached_parser_keeps_no_nodes_or_previous_matching_context(self):
        self.execute("""
            const query='a:not([hidden]):is(:scope > a)';
            check(box.querySelector(query).id==='four');
            check(one.parentNode.querySelector(query)===one);
            check(one.closest(':where(section.list,main)')===one.parentNode);
            check(one.matches(':not([hidden])'));
            one.setAttribute('hidden','');
            check(!one.matches(':not([hidden])'));
            check(one.parentNode.querySelector(query).id==='three');
            check(box.querySelector(query).id==='four');
        """)

    def test_invalid_negation_and_bounded_nesting(self):
        self.execute("""
            const nested=n=>':not('.repeat(n)+'a'+')'.repeat(n);
            one.matches(nested(6));
            for(const q of [':not()',':not(a,)',':not(a,:no-such-state)',':not(a',':where(a',nested(7)]) {
                let error;
                try {box.querySelector(q)} catch(e) {error=e}
                check(error?.name==='SyntaxError');
            }
        """)
