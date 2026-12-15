"""Live, filtered tree traversal in the restricted DOM."""
from contextlib import closing
import unittest

from test_page import Document, ENGINE
from script import Realm


class TreeWalkers(unittest.TestCase):
    def run_script(self,body):
        site="https://library.test/"
        doc=Document(site)
        doc.feed('<main>One<section><a>Two</a><i>Three</i></section>'
                 '<aside><em>Hidden</em></aside><b>Four</b></main><p>Outside</p>')
        doc.close()
        script="""
        function check(ok) { if (!ok) throw Error(); }
        const root=document.querySelector("main"), a=root.querySelector("a");
        const i=root.querySelector("i"), b=root.querySelector("b");
        """ + body
        with closing(Realm(ENGINE,site,doc,[("s",script)],restricted=True)) as realm:
            self.assertEqual(realm.errors,0)
            self.assertEqual(realm.command({"op":"requests"}),[])

    def test_mask_and_live_current_node(self):
        self.run_script("""
            const all=document.createTreeWalker(root);
            check(all instanceof TreeWalker && all.whatToShow===0xffffffff);
            check(all.filter===null && all.root===root && all.currentNode===root);
            check(all.firstChild().data==="One" && all.nextSibling()===a.parentNode);
            const w=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT,null,false);
            check(w.firstChild()===a.parentNode && w.lastChild()===i);
            check(w.previousSibling()===a && w.previousSibling()===null && w.currentNode===a);
            const button=document.createElement("button");
            i.parentNode.insertBefore(button,i);
            check(w.nextNode()===button && w.nextNode()===i);
            w.currentNode=root;
            check(!w.parentNode() && !w.previousNode() && !w.nextSibling());
            check(w.lastChild()===b && !w.nextNode() && w.currentNode===b);
            const other=document.createDocumentFragment();
            other.append("x",button);
            w.currentNode=other;
            check(w.firstChild()===button && !w.nextSibling());
        """)

    def test_skip_promotes_children_reject_prunes_in_both_directions(self):
        self.run_script("""
            const filter={acceptNode(n) {
                check(this===filter && n.nodeType===1);
                return n.localName==="section" ? NodeFilter.FILTER_SKIP :
                       n.localName==="aside" ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
            }};
            const w=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT,filter);
            check(w.filter===filter && w.firstChild()===a && w.nextSibling()===i && w.nextSibling()===b);
            check(!w.nextSibling() && w.previousSibling()===i && w.previousSibling()===a);
            check(w.parentNode()===root && w.nextNode()===a && w.nextNode()===i);
            check(w.nextNode()===b && w.previousNode()===i && w.previousNode()===a);
            check(w.previousNode()===root && w.lastChild()===b && w.parentNode()===root);
            const text=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,n=>NodeFilter.FILTER_ACCEPT);
            check(text.firstChild().data==="One" && text.nextSibling().data==="Two");
            check(text.nextNode().data==="Three" && text.previousNode().data==="Two");
            check(!text.parentNode() && text.currentNode.data==="Two");
        """)

    def test_filter_exceptions_reentry_and_invalid_inputs(self):
        self.run_script("""
            const w=document.createTreeWalker(root,NodeFilter.SHOW_ALL,()=>{
                if (!reentered) { reentered=true; w.nextNode(); }
                return NodeFilter.FILTER_ACCEPT;
            });
            let reentered=false, count=0;
            try { w.nextNode(); } catch(e) { if(e.name==="InvalidStateError") count++; }
            check(count===1 && w.currentNode===root && w.firstChild()===root.firstChild);
            for (const op of [()=>new TreeWalker(),()=>document.createTreeWalker({}),
                              ()=>document.createTreeWalker(root,-1,42),()=>w.currentNode=null]) {
                try { op(); } catch(e) { if (e instanceof TypeError) count++; }
            }
            check(count===5 && w.currentNode===root.firstChild);
        """)
