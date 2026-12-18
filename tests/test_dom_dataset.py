"""Exercise data-* properties across host parsing, JS execution and DOM snapshots."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from browser import Session
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))


class DatasetTests(unittest.TestCase):
    def run_script(self, script):
        source = '<p data-item-id="42" data-note--text="ok" title="sample"></p><script>' + script + '</script>'
        reply = Reply(source, "https://example.test/", "text/html", "TLS", "group", "cipher")
        with patch("browser.fetch", return_value=reply):
            session = Session(reply.address, "strict", ENGINE)
        self.addCleanup(session.close)
        page = session.render()
        self.assertEqual(page["javascript"], "active")
        self.assertEqual(page["scriptErrors"], 0)
        self.assertIn("passed", [r["data"] for r in page["runs"] if r["kind"] == "text"])
        return next(attrs for _,tag,attrs,_ in session.tree.dom if tag=="p")

    def test_live_mapping(self):
        attrs = self.run_script("""
            const p=document.querySelector('p'), d=p.dataset;
            const checks=[d===p.dataset, d!==document.body.dataset, d.itemId==='42',
                d['note-Text']==='ok', Object.keys(d).join(',')==='itemId,note-Text',
                !('title' in d), !('item-id' in d), d.missing===undefined];
            p.setAttribute('DATA-ITEM-ID','43');
            checks.push(d.itemId==='43', Object.getOwnPropertyDescriptor(d,'itemId').value==='43');
            p.removeAttribute('data-note--text');
            checks.push(!('note-Text' in d));
            d.someURL=123;
            d.note=null;
            d['row-2']='';
            checks.push(p.getAttribute('data-some-u-r-l')==='123', d.note==='null',
                        d['row-2']==='',Object.keys(d).includes('someURL'));
            delete d.itemId;
            checks.push(!p.hasAttribute('data-item-id'),delete d.noSuchKey);
            p.textContent=checks.every(Boolean) ? 'passed' : JSON.stringify(checks);
        """)
        self.assertEqual(attrs, {"title":"sample","data-some-u-r-l":"123","data-note":"null","data-row-2":""})

    def test_special_names_are_inert(self):
        self.run_script("""
            const p=document.querySelector('p'), d=p.dataset;
            const checks=[d.constructor===undefined, d.__proto__===undefined];
            d.__proto__={bad:true};
            d.constructor='own';
            checks.push(p.getAttribute('data-__proto__')==='[object Object]',d.constructor==='own',
                ({}).bad===undefined, document.body.dataset.constructor===undefined,
                !Reflect.setPrototypeOf(d,{bad:true}), d.bad===undefined);
            delete d.__proto__;
            checks.push(!('__proto__' in d));
            for(const [key,expected,code] of [['bad-key','SyntaxError',12],['bad key','InvalidCharacterError',5]]){
                try { d[key]='bad'; checks.push(false); }
                catch (e) { checks.push(e instanceof DOMException, e.name===expected, e.code===code); }
            }
            checks.push(!p.hasAttribute('data-bad-key'),!p.hasAttribute('data-bad key'));
            p.textContent=checks.every(Boolean) ? 'passed' : JSON.stringify(checks);
        """)

    def test_dom_exception_legacy_codes(self):
        self.run_script("""
            const p=document.querySelector('p'), e=new DOMException('retry','AbortError');
            const checks=[e instanceof Error, e.message==='retry', String(e)==='AbortError: retry',
                e.code===20, e.code===DOMException.ABORT_ERR, e.DATA_CLONE_ERR===25,
                new DOMException().name==='Error', new DOMException().message==='',
                new DOMException('','NotAllowedError').code===0, new DOMException('','__proto__').code===0,
                new DOMException('','DOMStringSizeError').code===0, DOMException.DOMSTRING_SIZE_ERR===2,
                Object.prototype.toString.call(e)==='[object DOMException]',
                !Reflect.set(e,'name','changed'), !Reflect.set(DOMException,'SYNTAX_ERR',999)];
            p.textContent=checks.every(Boolean) ? 'passed' : JSON.stringify(checks);
        """)

    def test_text_decoder_fragmented_utf8_and_view_boundaries(self):
        self.run_script(r"""
            const bytes = new TextEncoder().encode("\ufeffå🐝€\ufeff");
            const d = new TextDecoder("  Utf8\n"), checks = [
                d.encoding==="utf-8", !d.fatal, !d.ignoreBOM,
                Object.prototype.toString.call(d)==="[object TextDecoder]",
                new TextDecoder("utf-8",{ignoreBOM:true}).decode(bytes.buffer)==="\ufeffå🐝€\ufeff"
            ];
            for(let i=0;i<=bytes.length;i++) {
                const part=bytes.slice(0,i);
                const first=d.decode(part,{stream:true});
                part.fill(0);
                const end=d.decode(new DataView(bytes.buffer,i),{stream:true});
                checks.push(first+end+d.decode()==="å🐝€\ufeff");
            }
            const word=new Uint16Array([0x6161,0x6262,0x6363]);
            checks.push(d.decode(word.subarray(1,2))==="bb",
                d.decode(new Uint8Array([0xe2,0x82]),{stream:true})==="",d.decode()==="�",
                d.decode(bytes)==="å🐝€\ufeff");
            document.querySelector("p").textContent=checks.every(Boolean)?"passed":JSON.stringify(checks);
        """)

    def test_text_decoder_errors_reset_and_ignore_spoofed_slice(self):
        self.run_script(r"""
            const d=new TextDecoder(), strict=new TextDecoder("utf-8",{fatal:true});
            const bytes=Uint8Array.of(48,49,50), view=bytes.subarray(1,2);
            Object.defineProperty(view,"byteOffset",{value:0});
            Object.defineProperty(view,"byteLength",{value:3});
            const checks=[d.decode(view)==="1",strict.fatal,
                d.decode(Uint8Array.of(0xe2,65,0xed,0xa0,0x80))==="�A���"];
            for(const test of [()=>d.decode("x"),()=>d.decode(null),()=>d.decode.call({},bytes),
                    ()=>{strict.decode(bytes,{stream:true}); strict.decode(Uint8Array.of(0xff),{stream:true});},
                    ()=>strict.decode(Uint8Array.of(0xf0))]) {
                try { test(); checks.push(false); } catch(e) { checks.push(e instanceof TypeError); }
                checks.push(strict.decode(Uint8Array.of(0xef,0xbb,0xbf,65))==="A");
            }
            try { new TextDecoder("bad"); checks.push(false); } catch(e) { checks.push(e instanceof RangeError); }
            document.querySelector("p").textContent=checks.every(Boolean)?"passed":JSON.stringify(checks);
        """)

    def test_text_decoder_uses_internal_byte_range_and_character_values(self):
        self.run_script(r"""
            const d=new TextDecoder(), bytes=Uint8Array.of(65,195,165);
            const p=Object.getPrototypeOf(Uint8Array.prototype);
            const length=Object.getOwnPropertyDescriptor(p,"length");
            const {fromCharCode,fromCodePoint}=String;
            let result;
            try {
                String.fromCharCode=String.fromCodePoint=()=>"x";
                Object.defineProperty(p,"length",{value:0,configurable:true});
                result=d.decode(bytes);
            } finally {
                Object.defineProperty(p,"length",length);
                Object.assign(String,{fromCharCode,fromCodePoint});
            }
            const view=new DataView(bytes.buffer);
            bytes.buffer.transfer();
            const checks=[result==="Aå",d.decode(bytes.buffer)==="",d.decode(bytes)==="",d.decode(view)===""];
            if (typeof SharedArrayBuffer!=="undefined") {
                const shared=new Uint8Array(new SharedArrayBuffer(2));
                shared.set([65,66]);
                checks.push(d.decode(shared.buffer)==="AB",d.decode(shared.subarray(1))==="B");
            }
            document.querySelector("p").textContent=checks.every(Boolean)?"passed":JSON.stringify(checks);
        """)

    def test_text_encoder_code_units_and_view_boundaries(self):
        self.run_script(r"""
            const p=document.querySelector('p'), e=new TextEncoder(), text='aå€🐝\ud800';
            const bytes=e.encode(text);
            const checks=[e.encoding==='utf-8', e.encode().length===0, bytes instanceof Uint8Array,
                bytes.join(',')==='97,195,165,226,130,172,240,159,144,157,239,191,189',
                e.encode('\udc00').join(',')==='239,191,189'];
            const dest=new Uint8Array(18);
            for (const [size,read,written] of [[0,0,0],[2,1,1],[5,2,3],[9,3,6],[10,5,10],[13,6,13]]){
                dest.fill(255);
                const result=e.encodeInto(text,dest.subarray(2,2+size));
                checks.push(result.read===read, result.written===written,
                    dest.every((byte,i)=>byte===(i>=2 && i<2+written ? bytes[i-2] : 255)));
            }
            for(const invalid of [{},new Int8Array(20),new Uint8ClampedArray(5),new ArrayBuffer(4)]){
                try { e.encodeInto('x',invalid); checks.push(false); } catch(err){ checks.push(err instanceof TypeError); }
            }
            p.textContent=checks.every(Boolean) ? 'passed' : JSON.stringify(checks);
        """)

    def test_bounded_base64_for_authorization_values(self):
        self.run_script(r"""
            const p=document.querySelector('p'), checks=[
                btoa('3180:14493:SearchKey')==='MzE4MDoxNDQ5MzpTZWFyY2hLZXk=',
                btoa('\x00\xff')==='AP8=', atob(' AP8=\n')==='\x00\xff',
                atob('YQ')==='a', btoa('')==='' && atob('')===''
            ];
            for(const [run,name] of [
                [()=>btoa('🐝'),'InvalidCharacterError'],
                [()=>atob('A==='),'InvalidCharacterError'],
                [()=>btoa('x'.repeat(65537)),'QuotaExceededError'],
                [()=>atob('A'.repeat(87385)),'InvalidCharacterError']
            ]) {
                try { run(); checks.push(false); }
                catch(error) { checks.push(error instanceof DOMException,error.name===name); }
            }
            p.textContent=checks.every(Boolean) ? 'passed' : JSON.stringify(checks);
        """)
