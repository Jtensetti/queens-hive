"""Execution budget for classic scripts already omitted from the command list."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import Document, ENGINE
from test_script_integrity import SITE, sri, tag
from script import MAX_SCRIPT_BYTES, Realm, scripts


class BlankClassics(unittest.TestCase):
    def plan(self,html):
        self.tree=Document(SITE)
        self.tree.feed(html)
        self.tree.close()
        return scripts(self.tree,SITE,"compatible",None)[0]

    def test_exact_fit_after_blank_inline_preserves_candidate_number(self):
        code='document.title="ready";'.ljust(MAX_SCRIPT_BYTES)
        blank=" \t\r\n\v\f\u00a0\u2009\u2028\u2029\u3000"
        plan=self.plan(f"<script>{blank}</script><script>{code}</script><script>x</script>")
        self.assertEqual(len(plan),1)
        self.assertEqual(plan.execution[1]["candidate"],2)
        self.assertEqual(plan.source_limit,dict(candidate=3,kind="s",external=False,
                        phase="transient",used_bytes=MAX_SCRIPT_BYTES,needed_bytes=1,
                        max_bytes=MAX_SCRIPT_BYTES))
        with closing(Realm(ENGINE,SITE,self.tree,plan,restricted=True)) as realm:
            self.assertEqual(realm.errors,0)
            snapshot=realm.command({"op":"snapshot"})
            self.assertEqual("".join(Document.from_snapshot(SITE,snapshot).titles),"ready")

    def test_blank_defer_keeps_integrity_and_does_not_unlock_borrowing(self):
        blank=b"\t\n"
        chunk=b"void 0;".ljust(MAX_SCRIPT_BYTES//4)
        bodies={"/blank":blank,"/bad":b"bad","/chunk":chunk,"/over":b"x"}
        html=("<script>    </script>"+tag(sri(blank),"/blank","defer")+
              tag(sri(blank),"/bad","defer")+tag(sri(chunk),"/chunk","defer")*4+
              tag(sri(b"x"),"/over","defer"))
        def loaded(refs,*args,**kwargs):
            self.assertEqual(set(kwargs["raw_keys"]),{ref for ref,_ in refs})
            return {ref:bodies[url] for ref,url in refs}
        with patch("script.assets",side_effect=loaded):
            plan=self.plan(html)
        self.assertEqual([meta["candidate"] for meta in plan.execution.values()],[4,5,6,7])
        self.assertEqual(plan.source_limit,dict(candidate=8,kind="s",external=True,
                        phase="retained",used_bytes=MAX_SCRIPT_BYTES,needed_bytes=1,
                        max_bytes=MAX_SCRIPT_BYTES))

    def test_python_only_whitespace_and_nonblank_sources_still_cost_bytes(self):
        for prefix in ("\x1c","\x85","x ", "/*a*/"):
            with self.subTest(prefix=prefix):
                plan=self.plan(f'<script>{prefix}</script><script>{"a"*MAX_SCRIPT_BYTES}</script>')
                self.assertEqual(plan.source_limit["candidate"],2)
                self.assertEqual(plan.source_limit["used_bytes"],len(prefix.encode()))

    def test_blank_over_file_limit_still_reports_the_first_miss(self):
        plan=self.plan("<script>"+" "*(MAX_SCRIPT_BYTES+1)+"</script>")
        self.assertEqual(plan,[])
        self.assertEqual(plan.source_limit,dict(candidate=1,kind="s",external=False,
                        phase="transient",used_bytes=0,needed_bytes=MAX_SCRIPT_BYTES+1,
                        max_bytes=MAX_SCRIPT_BYTES))
