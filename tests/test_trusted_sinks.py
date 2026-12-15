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

    def test_locked_sinks_preserve_safe_dom_and_reject_strings(self):
        html = """<title>before</title><p id="status">initial</p>
        <script nonce="Y29kZQ==">
        const p=document.getElementById("status"), s=document.createElement("script");
        const frame=document.createElement("iframe");
        for (const op of [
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
