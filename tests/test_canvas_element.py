"""Canvas dimensions and capability checks when a context is unavailable."""
from contextlib import closing
import unittest

from test_page import Document, ENGINE
from script import Realm


class CanvasElement(unittest.TestCase):
    def test_parser_and_dynamic_elements_report_dimensions_and_no_context(self):
        site="https://library.test/"
        doc=Document(site)
        doc.feed("<canvas>Alternative</canvas>")
        doc.close()
        source="""
        function check(ok) { if (!ok) throw Error(); }
        for (const canvas of [document.querySelector("canvas"),
                             document.createElementNS("http://www.w3.org/1999/xhtml","canvas")]) {
            check(canvas instanceof HTMLCanvasElement && canvas.width===300 && canvas.height===150);
            canvas.width=0;
            canvas.height=25;
            check(canvas.width===0 && canvas.getAttribute("height")==="25");
            canvas.setAttribute("height","-1");
            check(canvas.height===150);
            const clone=canvas.cloneNode();
            check(clone instanceof HTMLCanvasElement && clone.width===0);
            check(clone.getContext("2d")===null && canvas.getContext("webgl")===null);
            let errors=0;
            for (const args of [[],[Symbol()]]) {
                try { canvas.getContext(...args); } catch (e) { if(e instanceof TypeError) errors++; }
            }
            check(errors===2);
        }
        check(document.querySelector("canvas").textContent==="Alternative");
        """
        with closing(Realm(ENGINE,site,doc,[("s",source)],restricted=True)) as realm:
            self.assertEqual(realm.errors,0)
            self.assertEqual(realm.command({"op":"requests"}),[])
