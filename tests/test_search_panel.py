"""Public search observations must use real activation and avoid unrelated buttons."""
import unittest
from unittest.mock import patch
from real_sites import search_probe
from transport import Reply

SITE = "https://library.test/"
CONTROL = """<button type="button" aria-expanded="false" aria-controls="panel"><span>Sök</span></button>
<form inert role="search" id="panel" action="/find">
<input type="search" name="q"><button>Go</button></form>
<script>
document.querySelector("button").addEventListener("click", e=>{
    document.querySelector("form").inert=false;
    e.currentTarget.setAttribute("aria-expanded","true");
    requestAnimationFrame(()=>requestAnimationFrame(()=>document.querySelector("input").focus()));
});
</script>"""


class PanelProbe(unittest.TestCase):
    def simulate(self,markup):
        def reply(url,*a,**kw):
            self.assertIn(url,(SITE,SITE+"find?q=bibliotek"))
            doc=markup if url==SITE else "<h1>Results</h1>"
            return Reply(doc,url,"text/html","","","")
        with patch("browser.fetch",side_effect=reply) as get:
            result = search_probe(SITE)
        return result,get.call_count

    def test_explicit_control_precedes_submission_but_cannot_replace_hits(self):
        result,count = self.simulate(CONTROL)
        self.assertEqual(count,2)
        initial = result["initial"]
        self.assertEqual(initial["search_fields"],0)
        self.assertTrue(initial["panel_clicked"] and initial["panel_opened"])
        self.assertEqual(initial["panel_errors"],0)
        self.assertTrue(result["address_updated"])
        self.assertFalse(result["opened"])
        self.assertEqual(result["matches"],0)

    def test_no_blind_click_or_script_simulation(self):
        for old,new in (('type="button"','type="submit"'),('type="button"','type="button" disabled'),
                        ('"false"','"true"'),('controls="panel"','controls="missing"'),
                        ('role="search"','role="dialog"'),('Sök','Continue'),
                        ('action="/find"','action="https://elsewhere.test/"'),
                        ('action="/find"','method="post"'),('addEventListener("click"','addEventListener("load"')):
            with self.subTest(change=new):
                result,count = self.simulate(CONTROL.replace(old,new))
                self.assertEqual(count,1)
                self.assertNotIn("panel_clicked",result["initial"])
                self.assertEqual(result["error"],"MissingSearchControl")
