"""Recheck the three references with python tests/test_selector_matrix.py chromium.

The regular suite only runs Crownboard against the frozen results. The
Playwright browser in a manual comparison may only access in-memory markup.
"""
import argparse
from contextlib import closing
from hashlib import sha256
from itertools import product
import json
import unittest

from test_structural_selectors import Document, ENGINE, HTML, Realm, SITE

INPUT = "1bd27dba56a75d4e063e80466a8b3e53e6a03ded1644b85aed1969592de0b8bb"
# Chromium 158.0.8127.0, Firefox 153.0 and WebKit 26.5 each returned this order.
EXPECTED = "ecd8ccd6e4d24099be452d82eb7498d05e2c2f027dcbf28dea5395fb8961c35d"


def digest(rows):
    return sha256(json.dumps(rows).encode()).hexdigest()


def queries():
    parts = ["a","span","b","*","#a","#b","#c","#d","#e","#f",":nth-child(2n)",":nth-of-type(-n+2)"]
    for a,b,op in product(parts,parts,["+","~",">"," "]):
        yield a+op+b
        yield a+":has("+op+b+")"
    formulas = ("odd","EVEN","n","-n+3","n-2","-n","3n+1","-2n + 4","0n-1","+1","0","-0n+2")
    for fn,ab in product(("child","last-child","of-type","last-of-type"),formulas):
        yield ":nth-"+fn+"("+ab+")"
    for x,op,op2 in product(parts,"+~","+~>"):
        yield "a:has("+op+" "+x+" "+op2+" b)"


def evaluate(batch):
    return """(()=>{const root=document.querySelector('#box');return """+json.dumps(batch)+"""
        .map(q=>[...root.querySelectorAll(q)].map(n=>n.id).join(','))})()"""


def crownboard(rows):
    tree = Document(SITE)
    tree.feed(HTML)
    tree.close()
    result = []
    for start in range(0,len(rows),120):
        expression = evaluate(rows[start:start+120])
        script = 'document.documentElement.setAttribute("data-out",JSON.stringify('+expression+'))'
        with closing(Realm(ENGINE,SITE,tree,[("s",script)],restricted=True)) as realm:
            if realm.errors or realm.command({"op":"requests"}):
                raise ValueError(f"Unexpected script error or request at batch {start}")
            root = realm.command({"op":"snapshot"})["tree"][0]
            result.extend(json.loads(root[2]["data-out"]))
    return result


class SelectorMatrix(unittest.TestCase):
    def test_sibling_and_ordinal_results_in_document_order(self):
        rows = list(queries())
        self.assertEqual(digest(rows),INPUT)
        actual = crownboard(rows)
        self.assertEqual(len(actual),len(rows))
        self.assertEqual(digest(actual),EXPECTED)


def compare():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser",choices=("chromium","firefox","webkit"))
    parser.add_argument("--executable")
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright
    rows = list(queries())
    with sync_playwright() as pw:
        engine = getattr(pw,args.browser)
        with closing(engine.launch(executable_path=args.executable)) as browser:
            page = browser.new_page(service_workers="block")
            page.route("**/*",lambda route:route.abort())
            page.set_content(HTML)
            expected = page.evaluate(evaluate(rows))
            version = browser.version
    actual = crownboard(rows)
    differences = [[q,a,b] for q,a,b in zip(rows,actual,expected,strict=True) if a!=b]
    print(json.dumps(dict(browser=args.browser,version=version,count=len(rows),input=digest(rows),
                          reference=digest(expected),crownboard=digest(actual),differences=differences)))
    return int(bool(differences) or digest(rows)!=INPUT or digest(expected)!=EXPECTED)


if __name__=="__main__":
    raise SystemExit(compare())
