"""Many small stylesheets share one deterministic document budget."""
from collections import Counter
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from assets import assets
from transport import Reply

K = 1024
SITE = "https://library.test/"
CSS = ("text/css",)


class StyleBudget(unittest.TestCase):
    def load(self, bodies, *, count=64, total=10*1024*K):
        calls = []
        costs = {}

        def fetched(url, *args, **options):
            calls.append((url,options["deadline"],options["max_bytes"],options["_ceiling"]))
            body = bodies[int(url.rsplit("/",1)[1].removesuffix(".css"))]
            budget = options["_budget"]
            limit = options["max_bytes"]
            if len(body)>limit:
                limit = budget.grow(limit,options["_ceiling"],len(body))
            budget.release(limit-len(body))
            return Reply(body.decode(),url,"text/css","","", "",resource_bytes=len(body))

        refs = [(i,f"/{i}.css") for i in range(len(bodies))]
        with patch("assets.context",return_value=object()),patch("assets.fetch",side_effect=fetched):
            found = assets(refs,SITE,SITE,"compatible",None,media=CSS,count=count,size=128*K,
                           expanded_keys=(i for i in range(len(bodies))),expanded_ceiling=1024*K,
                           aggregate_size=total,accepted_costs=costs)
        return found,calls,costs

    def test_sixty_four_candidates_keep_the_previous_ten_mibibyte_ceiling(self):
        bodies = [b"a{display:block}"]*64
        bodies[51] = b"x"*(768*K)
        found,calls,costs = self.load(bodies)
        self.assertEqual(list(found),list(range(64)))
        self.assertEqual(set(costs),set(range(64)))
        self.assertLessEqual(sum(costs.values()),10*1024*K)
        self.assertEqual({row[2:] for row in calls},{(128*K,1024*K)})
        self.assertEqual(len({row[1] for row in calls}),1)

    def test_sixty_fifth_url_never_starts(self):
        found,calls,_ = self.load([b"a{}"]*65)
        self.assertEqual(list(found),list(range(64)))
        self.assertEqual(Counter(url for url,*_ in calls)[SITE+"64.css"],0)

    def test_file_ceiling_and_remaining_document_budget_fail_closed(self):
        found,_,costs = self.load([b"x"*(1024*K+1)])
        self.assertEqual((found,costs),({},{}))
        found,_,costs = self.load([b"x"*(128*K)]*2,count=2,total=256*K)
        self.assertEqual(set(found),{0,1})
        self.assertEqual(sum(costs.values()),256*K)

    def test_cross_origin_css_keeps_file_total_and_credential_boundaries(self):
        cdn="https://static.library-cdn.test/"

        def load(bodies,total):
            costs,calls={},[]
            urls=[cdn+f"{i}.css" for i in range(len(bodies))]
            def fetched(url,*args,**options):
                calls.append(options)
                self.assertEqual(options["document_origin"],SITE)
                self.assertEqual(options["resource_origin"],("library.test",443))
                self.assertEqual(options["within"],("static.library-cdn.test",443))
                self.assertNotIn("jar",options)
                body=bodies[int(url.rsplit("/",1)[1].removesuffix(".css"))]
                budget=options["_budget"]
                limit=options["max_bytes"]
                if len(body)>limit:
                    limit=budget.grow(limit,options["_ceiling"],len(body))
                budget.release(limit-len(body))
                return Reply(body.decode(),url,"text/css","","","",resource_bytes=len(body))
            with patch("assets.context",return_value=object()),patch("assets.fetch",side_effect=fetched):
                found=assets([(url,url) for url in urls],SITE,SITE,"compatible",None,
                             media=CSS,count=len(urls),size=128*K,jar=object(),
                             cors_keys=urls,expanded_keys=urls,expanded_ceiling=1024*K,
                             aggregate_size=total,accepted_costs=costs)
            return found,costs,calls

        found,costs,_=load([b"x"*(1024*K+1)],10*1024*K)
        self.assertEqual((found,costs),({},{}))
        found,costs,calls=load([b"x"*(1024*K)]*11,10*1024*K)
        self.assertLess(len(found),11)
        self.assertLessEqual(sum(costs.values()),10*1024*K)
        self.assertEqual(len(calls),11)


if __name__ == "__main__":
    unittest.main()
