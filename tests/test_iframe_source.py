"""Reflect frame sources without inventing a loaded document."""
import unittest
from unittest.mock import patch

from test_history_replace import ENGINE, START
from browser import Session
from transport import Reply


class FrameSource(unittest.TestCase):
    def test_reflection_with_base_and_blocked_navigation(self):
        html = """<base href="/tests/"><body><p id="out"></p><script nonce="c2FmZQ==">
            const frame=document.createElement("iframe");
            const checks=[frame instanceof HTMLIFrameElement, frame.src===""];
            frame.src="one?a=1#two";
            document.body.appendChild(frame);
            checks.push(frame.getAttribute("src")==="one?a=1#two",
                frame.src==="https://library.test:8080/tests/one?a=1#two");
            const copy=frame.cloneNode();
            frame.removeAttribute("src");
            checks.push(frame.src==="",copy.src==="https://library.test:8080/tests/one?a=1#two");
            frame.setAttribute("src","/second");
            checks.push(frame.src==="https://library.test:8080/second");
            document.getElementById("out").textContent=checks.every(Boolean) ? "passed" : "failed";
        </script></body>"""
        reply = Reply(html, START, "text/html", "", "", "", True,
                      ("script-src 'nonce-c2FmZQ=='; frame-src 'none'",))
        with patch("browser.fetch", return_value=reply) as send:
            session = Session(START, "strict", ENGINE)
            self.addCleanup(session.close)
            page = session.render()
            self.assertEqual(page["scriptErrors"], 0)
            self.assertIn("passed", [r["data"] for r in page["runs"]])
            self.assertEqual([a.get("src") for _, t, a, _ in session.tree.dom if t=="iframe"], ["/second"])
            send.assert_called_once()
