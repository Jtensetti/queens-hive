"""Observed changes and callbacks must remain inside a single page process."""
import unittest

from test_page import ENGINE
from document import Document
from script import Realm


class MutationObservers(unittest.TestCase):
    def setUp(self):
        site="https://library.test/"
        doc=Document(site)
        doc.feed('<main><section><p>First</p></section></main>')
        doc.close()
        self.page=Realm(ENGINE,site,doc,[],restricted=True)
        self.addCleanup(self.page.close)
        self.js("""
            function check(value) { if (!value) throw Error("failed check") }
            const box=document.querySelector("main"), p=box.querySelector("p"), trace=[];
        """)

    def js(self, source):
        self.assertIs(self.page.command(source,"s"),True)

    def test_inert_character_data_stays_out_of_text_and_paint(self):
        self.js("""
            const note=document.createComment("hidden-note");
            const pi=document.createProcessingInstruction("test","hidden-instruction");
            check(note instanceof Comment && note instanceof CharacterData && !(note instanceof Text));
            check(note.nodeType===Node.COMMENT_NODE && note.nodeName==="#comment");
            check(pi instanceof ProcessingInstruction && pi.nodeType===Node.PROCESSING_INSTRUCTION_NODE);
            check(pi.nodeName==="test" && pi.target==="test" && !Reflect.set(pi,"target","changed"));
            const observer=new MutationObserver(()=>{});
            observer.observe(p,{subtree:true,characterDataOldValue:true});
            p.append(note,pi);
            note.appendData("!");
            check(observer.takeRecords()[0].oldValue==="hidden-note");
            check(p.textContent==="First" && p.innerText==="First");
            check(p.innerHTML==="First<!--hidden-note!--><?test hidden-instruction>");
            const copy=p.cloneNode(true), tail=copy.lastChild;
            check(tail instanceof ProcessingInstruction && tail.target===pi.target && tail.data===pi.data);
            check(tail.previousSibling instanceof Comment && copy.textContent==="First");
            const walker=document.createTreeWalker(p,NodeFilter.SHOW_COMMENT);
            check(walker.nextNode()===note && !walker.nextNode());
            document.appendChild(new Comment("hidden-root"));
            check(CDATASection.prototype instanceof Text);
            let errors=0;
            for (const [op,name] of [
                [()=>document.createCDATASection("x"),"NotSupportedError"],
                [()=>document.createProcessingInstruction("bad name","x"),"InvalidCharacterError"],
                [()=>document.createProcessingInstruction("test","?>"),"InvalidCharacterError"],
                [()=>new ProcessingInstruction(),"TypeError"], [()=>new CDATASection(),"TypeError"]
            ]) try { op(); } catch(e) { if(e.name===name) errors++; }
            check(errors===5);
        """)
        snapshot=self.page.command({"op":"snapshot"})
        self.assertNotIn("hidden-",str(snapshot["tree"]))
        self.assertIn("First",str(snapshot["tree"]))

    def test_character_data_edits_use_utf16_and_notify_on_the_original_node(self):
        self.js("""
            const text=p.firstChild, observer=new MutationObserver(()=>{});
            check(text instanceof Text && text instanceof CharacterData && text instanceof Node);
            check(new Text().data==="" && text.nodeValue==="First" && text.length===5);
            observer.observe(p,{subtree:true,characterDataOldValue:true,childList:true});
            text.replaceData(1,3,"🐝");
            check(text.data==="F🐝t" && text.length===4 && text.substringData(1,2)==="🐝");
            text.insertData(3,"s");
            text.deleteData(0,1);
            text.appendData("!");
            check(text.nodeValue==="🐝st!" && text.substringData(2,100)==="st!");
            const tail=text.splitText(2);
            check(text.data==="🐝" && tail.data==="st!" && tail.previousSibling===text);
            check(tail instanceof Text && tail.ownerDocument===document && p.textContent==="🐝st!");
            const records=observer.takeRecords();
            check(records.length===6 && records[4].type==="childList" && records[4].addedNodes[0]===tail);
            check(records[0].target===text && records[0].oldValue==="First" && records[5].oldValue==="🐝st!");
            let errors=0;
            for (const op of [()=>text.insertData(-1,"x"),()=>text.deleteData(3,1),
                              ()=>text.splitText(4),()=>text.substringData(8,0)]) {
                try { op(); } catch(e) { if(e.name==="IndexSizeError") errors++; }
            }
            check(errors===4 && !observer.takeRecords().length);
            text.nodeValue=null;
            check(text.data==="" && tail.data==="st!");
            check(document.createTextNode("x") instanceof CharacterData);
        """)

    def test_module_preload_pattern_and_microtask_order(self):
        self.js("""
            new MutationObserver(function(records,observer){
                if(this!==observer) return;
                for(const record of records) {
                    if(record.type!=="childList") continue;
                    for(const n of record.addedNodes) if(n.tagName==="LINK") trace.push(n.href);
                }
                if(trace.length===3) box.append("again");
                trace.push("batch");
            }).observe(document,{childList:true,subtree:true});
            Promise.resolve().then(()=>trace.push("first"));
            const link=document.createElement("link");
            link.href="helpers.js";
            document.head.appendChild(link);
            p.append("one");
            Promise.resolve().then(()=>trace.push("after"));
            trace.push("sync");
            check(trace.join()==="sync");
        """)
        self.js('check(trace.join()==="sync,first,helpers.js,batch,after,batch")')
        self.assertEqual(self.page.command({"op":"requests"}),[])
        self.assertEqual(self.page.command({"op":"snapshot"})["listenerErrors"],0)

    def test_filters_old_values_and_overlapping_targets(self):
        self.js("""
            const observer=new MutationObserver(()=>trace.push("unexpected"));
            const filter=["data-page"];
            observer.observe(box,{subtree:true,attributeFilter:filter,attributeOldValue:true});
            observer.observe(p,{attributeFilter:filter});
            filter.length=0;
            p.dataset.page="1"; p.id="ignored"; p.dataset.page="2"; delete p.dataset.page;
            p.removeAttribute("data-page");
            const items=observer.takeRecords();
            check(items.length===3 && items.every(r=>r instanceof MutationRecord &&
                r.target===p && r.type==="attributes" && r.attributeName==="data-page" &&
                r.attributeNamespace===null && !r.addedNodes.length && r.nextSibling===null));
            check(items[0].oldValue===null && items[1].oldValue==="1" && items[2].oldValue==="2");
            observer.observe(box,{characterDataOldValue:true,subtree:true});
            const text=p.firstChild;
            text.data="Second"; text.textContent="Third";
            const records=observer.takeRecords();
            check(records.length===2 && records[0].type==="characterData" && records[0].target===text);
            check(records[0].oldValue==="First" && records[1].oldValue==="Second");
            observer.disconnect();
        """)
        self.js("check(!trace.length)")

    def test_child_lists_fragments_replacement_and_siblings(self):
        self.js("""
            const observer=new MutationObserver(()=>trace.push("unexpected"));
            observer.observe(p,{childList:true});
            const first=p.firstChild, b=document.createElement("b"), end=document.createElement("i");
            p.append(end);
            p.insertBefore(b,end);
            b.remove();
            const fragment=document.createDocumentFragment();
            fragment.append("one","two");
            observer.observe(fragment,{childList:true});
            p.appendChild(fragment);
            p.textContent="only";
            const records=observer.takeRecords();
            check(records.length===6 && records.every(r=>r.type==="childList"));
            const [,ins,del,empty,add,replaced]=records;
            check(ins.previousSibling===first && ins.nextSibling===end && ins.addedNodes.item(0)===b);
            check(del.removedNodes[0]===b && del.previousSibling===first && del.nextSibling===end);
            check(empty.target===fragment && empty.removedNodes.length===2);
            check(add.addedNodes.length===2 && add.previousSibling===end && add.nextSibling===null);
            check(replaced.removedNodes.length===4 && replaced.addedNodes[0]===p.firstChild);
        """)

    def test_options_validation_disconnect_and_reuse(self):
        self.js("""
            const observer=new MutationObserver(r=>trace.push(r.length));
            for(const test of [
                ()=>new MutationObserver("code"), ()=>new MutationRecord(),
                ()=>observer.observe({}, {childList:true}),
                ...[{}, {subtree:true}, {childList:true,attributes:false,attributeOldValue:true},
                    {attributes:false,attributeFilter:[]}, {characterData:false,characterDataOldValue:true},
                    {attributeFilter:"id"}].map(o=>()=>observer.observe(p,o))
            ]) {
                let invalid=false;
                try { test() } catch(e) { invalid=e instanceof TypeError }
                check(invalid);
            }
            observer.observe(box,{childList:true});
            p.append("ignored");
            check(!observer.takeRecords().length);
            box.append("discarded");
            observer.disconnect();
            check(!observer.takeRecords().length);
            box.append("ignored");
            observer.observe(box,{attributes:true});
            box.id="new";
        """)
        self.js('check(trace.join()==="1")')

    def test_listener_failure_isolated_and_codegen_locked(self):
        self.js("""
            new MutationObserver(()=>{ throw Error("private diagnostic") }).observe(p,{attributes:true});
            new MutationObserver(()=>{
                try { Function("return 1")() } catch(e) { trace.push(e.name) }
            }).observe(p,{attributes:true});
            p.id="change";
        """)
        self.js('check(trace.join()==="EvalError")')
        self.assertEqual(self.page.command({"op":"snapshot"})["listenerErrors"],1)

    def test_registration_record_and_feedback_limits_allow_later_work(self):
        self.js("""
            const o=new MutationObserver(()=>trace.push("unexpected"));
            const opts={attributes:true};
            for(let i=0;i<512;i++) o.observe(document.createElement("b"),opts);
            let blocked=false;
            try { o.observe(p,opts) } catch(e) { blocked=e.name==="QuotaExceededError" }
            check(blocked);
            o.disconnect();
            o.observe(p,opts);
            for(let i=0;i<4097;i++) p.id=String(i);
            check(o.takeRecords().length===4096);
            o.disconnect();
            const loop=new MutationObserver(()=>{ trace.push(1); p.id="feedback" });
            loop.observe(p,opts);
            p.id="start";
        """)
        self.js("""
            check(trace.length===128);
            loop.disconnect();
            o.observe(p,opts);
            p.id="new";
        """)
        self.js('check(trace.length===129 && trace.at(-1)==="unexpected")')
        self.assertEqual(self.page.command({"op":"snapshot"})["listenerErrors"],2)
