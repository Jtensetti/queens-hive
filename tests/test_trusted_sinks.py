"""Only parser-authored nonce classics can enter the locked DOM."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_nonce_policy import ENGINE, SITE, TOKEN, reply
from browser import Session
from script import Realm

GROUP = "require-trusted-types-for 'script'"
POLICY = GROUP + "; script-src 'nonce-" + TOKEN + "' 'self'"
SCRIPT = '<script nonce="' + TOKEN + '">document.title="accepted"</script>'


class TrustedSinks(unittest.TestCase):
    def open(self, body, *policies, **kwargs):
        with patch("browser.fetch",return_value=reply(body,*policies)), \
                patch("assets.fetch") as network, closing(Session(SITE,"compatible",ENGINE,**kwargs)) as session:
            page = session.render()
            network.assert_not_called()
            return page

    def test_xhtml_factory_keeps_the_document_and_script_restrictions(self):
        body = """<title>before</title><svg><path></path></svg><script nonce="Y29kZQ==">
        const html="http://www.w3.org/1999/xhtml";
        const path=document.querySelector("path").cloneNode();
        if (path.namespaceURI!=="http://www.w3.org/2000/svg") throw Error();
        const box=document.createElementNS(html,"div");
        box.style.opacity="0.5";
        if (box.namespaceURI!==html || box.prefix!==null || box.localName!=="div" ||
            box.tagName!=="DIV" || box.style.opacity!=="0.5") throw Error();
        const detached=document.implementation.createHTMLDocument();
        const video=detached.createElementNS(html,"video");
        if (video.ownerDocument!==detached || !(video instanceof HTMLVideoElement)) throw Error();
        const script=document.createElementNS(html,"script");
        for (const op of [()=>script.src="bad.js",()=>script.text="bad",
                          ()=>script.cloneNode().setAttribute("src","bad.js"),
                          ()=>document.createElementNS(html,"iframe").srcdoc="bad"]) {
            let blocked=false;
            try { op(); } catch(e) { blocked=e instanceof TypeError; }
            if (!blocked) throw Error();
        }
        for (const [args,error] of [
            [[html],"TypeError"], [[html,"bad name"],"InvalidCharacterError"],
            [[null,"x:script"],"NamespaceError"], [[html,"xml:lang"],"NamespaceError"],
            [["urn:other","script"],"NotSupportedError"], [[html,"SCRIPT"],"NotSupportedError"]
        ]) {
            let rejected=false;
            try { document.createElementNS(...args); } catch(e) { rejected=e.name===error; }
            if (!rejected) throw Error();
        }
        document.title="ready";
        </script>"""
        page=self.open(body,POLICY)
        self.assertEqual((page["javascript"],page["title"],page["scriptErrors"]),("active","ready",0))

    def test_locked_sinks_preserve_safe_dom_and_reject_strings(self):
        html = """<title>before</title><p id="status">initial</p>
        <script nonce="Y29kZQ==">
        const p=document.getElementById("status"), s=document.createElement("script");
        const frame=document.createElement("iframe");
        for (const op of [
            ()=>p.insertAdjacentHTML("beforeend","<b>dirty</b>"),
            ()=>p.innerHTML="<b>dirty</b>",
            ()=>new DOMParser().parseFromString("<p>dirty</p>","text/html"),
            ()=>frame.srcdoc="dirty", ()=>frame.setAttributeNS(null,"srcdoc","dirty"),
            ()=>s.src="alt.js", ()=>s.setAttribute("src","alt.js"), ()=>s.text="dirty",
            ()=>s.innerText="dirty", ()=>s.textContent="dirty",
            ()=>p.setAttribute("onclick","dirty"), ()=>p.setAttributeNS(null,"onload","dirty")
        ]) {
            let denied=false;
            try { op(); } catch(e) { denied=e instanceof TypeError; }
            if (!denied) throw Error("unprotected");
        }
        if (p.textContent!=="initial" || frame.hasAttribute("srcdoc") || p.hasAttribute("onclick")
            || s.hasAttribute("src") || s.textContent) throw Error("mutation");
        p.textContent="safe";
        document.title="ready";
        </script>
        <script>document.title="missing nonce"</script>
        <script nonce="wrong">document.title="wrong nonce"</script>
        <script nonce="Y29kZQ==" src="no.js"></script>
        <script nonce="Y29kZQ==" type="module">document.title="module"</script>"""
        page=self.open(html,POLICY)
        self.assertEqual((page["javascript"],page["title"],page["scriptErrors"]),("active","ready",0))
        self.assertIn("safe",[run["data"] for run in page["runs"]])

    def test_unavailable_domain_and_additional_constraints_fail_closed(self):
        for policies in [(GROUP,), (POLICY,GROUP+"; sandbox allow-scripts"),
                         (POLICY,"trusted-types app"), (POLICY,"script-src 'none'"),
                         (POLICY,"style-src 'self'"), (POLICY+"; "+GROUP,),
                         (POLICY.replace("'script'","'other'"),)]:
            with self.subTest(policies=policies):
                self.assertEqual(self.open(SCRIPT,*policies)["javascript"],"blocked-csp")
        self.assertEqual(self.open(SCRIPT,POLICY,block_js=True)["javascript"],"blocked-profile")
        meta='<meta http-equiv="Content-Security-Policy" content="'+GROUP+'">'
        self.assertEqual(self.open(meta+SCRIPT,POLICY)["javascript"],"blocked-csp")

    def test_older_dom_cannot_acknowledge_the_lock(self):
        commands=[]
        def old(self, value, kind="d"):
            commands.append((kind,value.get("op") if isinstance(value,dict) else None))
            return True
        with patch.object(Realm,"command",old):
            page=self.open(SCRIPT,POLICY)
        self.assertEqual(commands,[("d","codegenLocked"),("d","init")])
        self.assertNotEqual(page["javascript"],"active")
        self.assertNotEqual(page["title"],"accepted")
