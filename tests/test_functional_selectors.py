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

    def test_escaped_names_and_selector_lists(self):
        self.execute(r"""
            one.className='md:flex w-1/2 hover:bg-[#abc] part,other open) @lg';
            check(one.matches('.md\\:flex.w-1\\/2'));
            check(box.querySelector('.hover\\:bg-\\[\\#abc\\]')===one);
            check(one.matches(':is(.part\\,other,.no)'));
            check(box.matches(':has(.open\\))') && one.matches('.\\@lg'));
            check(one.matches('.\\6d\r\nd\\:flex') && one.matches('.\\00006d d\\:flex'));
            one.className='first second';
            check(!one.matches('.'+CSS.escape(one.className)));
            check(one.matches('*') && !one.matches('\\*'));
            one.id='trailing ';
            check(one.matches('#trailing\\ ') && one.matches(':is(#trailing\\ )'));
            one.id='�x';
            check(one.matches('#\\0 x') && one.matches('#\\d800 x') && one.matches('#\\110000x'));
            for(const q of ['.123','#-2','.bad\\\nname','#-','//broken']) {
                let error;
                try { box.querySelector(q) } catch(e) { error=e }
                check(error instanceof DOMException && error.name==='SyntaxError' && error.code===12);
            }
        """)

    def test_css_escape_round_trip_without_selector_injection(self):
        self.execute(r"""
            check(CSS.escape("-")==="\\-" && CSS.escape("-2a")==="-\\32 a");
            check(CSS.escape("2a")==="\\32 a" && CSS.escape("\0")==="�");
            check(CSS.escape("\t!a")==="\\9 \\!a");
            let missing;
            try { CSS.escape() } catch(e) { missing=e }
            check(missing instanceof TypeError);
            for (const id of ["-","5ab","x, #two","x) > #two","x\\","a\"b", "sök#1",
                              "x\u00a0","🔑",".","1:2","multi word ","name\t"]) {
                one.id=id;
                const selector='#'+CSS.escape(id);
                check(box.querySelector(selector)===one);
                check(box.querySelectorAll(':is('+selector+')').length===1);
                check(!document.querySelector('#two').matches(selector));
            }
        """)

    def test_escaped_classes_match_geometry_and_follow_mutation(self):
        self.execute(r"""
            const block=document.createElement("div"), style=document.createElement("style");
            style.textContent='div{width:181px}.sm\\:w-1\\/2{width:93px}'+
                '.\\31 col{width:107px}.absent\\,div{width:501px!important}';
            document.head.appendChild(style);
            box.appendChild(block);
            check(block.offsetWidth===181);
            block.className='sm:w-1/2';
            check(block.offsetWidth===93 && block.matches('.'+CSS.escape(block.className)));
            block.className='1col';
            check(block.offsetWidth===107);
            block.className='';
            check(block.offsetWidth===181);
        """)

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

    def test_has_relative_paths_alternatives_and_nested_filters(self):
        self.execute("""
            const list=one.parentNode;
            check(box.matches('main:has(a[hidden])'));
            check(!box.matches('main:has(> a[hidden])'));
            check(box.matches('main:has(> .missing, > section > a[hidden])'));
            check(!list.matches('section:has(main a, section a)'));
            check(one.closest('section:has(> :is(#two,#three):not(.card))')===list);
            check(document.querySelector('main:HAS([title="a),b"])')===box);
            check(box.querySelector(':scope > :where(section:has(> #one))')===list);
            check(box.querySelector('section:not(:has([hidden]))')===null);
            check(box.matches(':has(.list):has(> #four)'));
            check(box.querySelector('a:has(*)')===null);
            check(!one.matches(':has(#one)'));
        """)

    def test_has_strict_list_and_invalid_nesting(self):
        self.execute("""
            for(const q of [':has()',':has(>)',':has(>> a)',':has(.a,)',':has(, .card)',
                           ':has(.card, :unknown)',':has(.card, >)',':has(a',
                           ':has(:has(a))',':has(:not(section:has(a)))',':has(::before)']) {
                let error;
                try {box.querySelector(q)} catch(e) {error=e}
                check(error?.name==='SyntaxError');
            }
            check(one.matches(':is(:has(>), #one)'));
            check(box.matches(':has(:where(:unknown, .card))'));
        """)

    def test_has_rebinds_after_attribute_changes_and_moves(self):
        self.execute("""
            const q='[data-js-mod-menu-item]:has([data-js-mod-menu-expandable-wrapper])';
            const a=one.parentNode, b=box.querySelector('#four');
            for(const n of [a,b]) n.setAttribute('data-js-mod-menu-item','');
            check(document.querySelector(q)===null);
            one.setAttribute('data-js-mod-menu-expandable-wrapper','');
            const old=document.querySelectorAll(q);
            check(old.length===1 && old[0]===a);
            b.appendChild(one);
            check(!a.matches(q) && one.closest(q)===b);
            check(document.querySelector(q)===b && old[0]===a);
            one.removeAttribute('data-js-mod-menu-expandable-wrapper');
            check(document.querySelector(q)===null);
        """)

    def test_has_reuses_subtree_results_and_limits_work_per_query(self):
        self.execute("""
            let child=one;
            for(let i=0;i<520;i++) child=child.appendChild(document.createElement('div'));
            // Repeatedly descending the whole chain would exceed the search budget.
            check(one.querySelectorAll('div:has(.missing)').length===0);
            let error;
            try { one.matches(':has('+Array(260).fill('.bad').join(',')+')') }
            catch(e) { error=e }
            check(error?.name==='RangeError');
            child.className='found';
            check(one.querySelectorAll('div:has(.found)').length===519);
        """)

    def test_single_anchor_has_keeps_direct_scope_and_sibling_order(self):
        self.execute("""
            const target=document.createElement("span");
            target.className="answer";
            one.appendChild(target);
            check(one.matches(':has(> .answer)'));
            check(box.matches(':is(:has(.answer))') && !box.matches(':has(> .answer)'));
            check(!box.matches(':has(:scope)') && !target.matches(':has(*)'));
            check(target.matches('section:has(.answer) span'));
            check(box.matches(':has(> section, > aside)'));
            check(box.matches(':has(> a[id=four])'));
            box.appendChild(target);
            check(!one.matches(':has(.answer)') && box.matches(':has(> .answer)'));
            check(!target.matches('section:has(.answer) span'));
        """)

    def test_append_rejects_self_and_ancestor_without_moving_nodes(self):
        self.execute("""
            const root=document.createElement("div"), leaf=document.createElement("span");
            const reject=(parent,node)=>{
                let error;
                try { parent.appendChild(node) } catch(e) { error=e }
                check(error?.message==="HierarchyRequestError");
            };
            reject(leaf,leaf);
            root.appendChild(leaf);
            reject(leaf,root);
            root.contains=()=>false;
            reject(leaf,root);
            check(root.parentNode===null && leaf.parentNode===root && root.firstChild===leaf);
            one.appendChild(leaf);
            check(root.firstChild===null && leaf.parentNode===one);
        """)

    def test_exact_class_tokens_use_html_spaces_across_queries_and_mutations(self):
        self.execute(r"""
            one.className='cards card-extra discard';
            check(!one.matches('[class~="cards card-extra discard"]'));
            check(document.getElementsByClassName('  ').length===0);
            one.className='cards sm:flex .card';
            check(document.getElementsByClassName('sm:flex .card')[0]===one);
            const selected=()=>Array.from(document.querySelectorAll('.card'),n=>n.id).join();
            check(selected()==='two,four');
            one.className='a\u00a0card\u00a0b';
            check(document.getElementsByClassName('a\u00a0card\u00a0b')[0]===one);
            check(!one.classList.contains('card') && !one.matches('.card'));
            check(!one.matches('[class~=card]') && selected()==='two,four');
            for (const sep of [' ', '\t', '\f', '\r', '\n']) {
                one.className='cards'+sep+'card'+sep+'last';
                check(one.classList.contains('card') && one.matches('a.card[class~=card]'));
                check(document.querySelector('.card')===one && selected()==='one,two,four');
            }
            const list=document.querySelectorAll('.card');
            const detached=document.createDocumentFragment();
            detached.appendChild(one);
            check(selected()==='two,four' && list[0]===one && list.length===3);
            check(detached.querySelector('.card')===one);
            box.appendChild(one);
            check(selected()==='two,four,one');
            one.classList.remove('card');
            check(selected()==='two,four');
        """)

    def test_query_order_scope_and_exclusion_of_root(self):
        self.execute("""
            const a=document.createElement('a');
            a.id='nested'; a.className='card'; one.appendChild(a);
            const ids=(root,q)=>Array.from(root.querySelectorAll(q),n=>n.id).join();
            check(ids(one,'.card')==='nested');
            check(ids(document,'.card,#one,section > a')==='one,nested,two,three,four');
            check(ids(box,':scope > section a.card')==='one,nested,two');
            check(document.querySelector('section a, #four')===one);
            check(ids(box,'[hidden],a[id]')==='one,nested,two,three,four');
            check(ids(box,'[missing]')==='' && box.querySelector('.missing')===null);
            const other=document.implementation.createHTMLDocument();
            other.body.appendChild(one);
            check(ids(other,'.card')==='one,nested');
            check(ids(document,'.card')==='two,four');
        """)

    def test_held_class_and_tag_collections_follow_moves_and_attribute_changes(self):
        self.execute("""
            const cards=box.getElementsByClassName('card');
            const links=box.getElementsByTagName('A');
            const all=box.getElementsByTagName('*');
            const fixed=box.querySelectorAll('.card');
            check(cards.length===3 && links.length===4 && all.length===5);
            one.classList.remove('card');
            check(cards.length===2 && links.length===4 && fixed.length===3 && cards[0].id==='two');
            one.className='card active';
            check(cards[0]===one && cards.item(0)===one);
            check(cards.namedItem('one')===one && links.one===one);
            one.setAttribute('name','first');
            check(cards.namedItem('first')===one && cards.first===one);
            check(cards.item(99)===null && links.namedItem('')===null && !('5' in cards));
            one.remove();
            check(links.length===3 && cards.length===2 && all.length===4 && !('first' in cards));
            box.appendChild(one);
            check(Array.from(cards,n=>n.id).join()==='two,four,one');
            check(links.item(3)===one && cards.namedItem('first')===one);
            const other=document.implementation.createHTMLDocument();
            const moved=other.getElementsByClassName('active card');
            check(moved.length===0);
            other.body.appendChild(one);
            check(moved[0]===one && links.item(3)===null && cards.length===2);
            one.removeAttribute('class');
            check(moved.length===0);
            check(box.getElementsByTagName('a.card').length===0);
            check(box.getElementsByClassName('').item(0)===null);
        """)
