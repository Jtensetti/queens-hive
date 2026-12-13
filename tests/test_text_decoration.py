"""Line decoration follows the CSS cascade independently of the link target."""
import unittest
from test_page import render


class TextDecoration(unittest.TestCase):
    def marks(self, markup):
        return {r["data"]:(r.get("textLines"),r["href"]) for r in render(markup)
                if r["kind"]=="text" and r["data"].strip()}

    def test_card_keeps_only_the_title_underlined(self):
        items=self.marks("""<style>
            a.card {text-decoration: none}
            .card strong {text-decoration-line: underline}
        </style><a class="card" href="/article"><strong>Title</strong><time>Date</time>
        <span>Summary</span></a><a href="/news">News</a>""")
        self.assertEqual(items,{"Title":(1,"/article"),"Date":(0,"/article"),
                                "Summary":(0,"/article"),"News":(1,"/news")})

    def test_propagation_is_not_cancelled_on_child(self):
        items=self.marks("""<u>Under<span style="text-decoration:none">Still</span><s>Both</s></u>
            <del>Old</del><ins>New</ins><span>Plain</span>""")
        self.assertEqual(items,{"Under":(1,""),"Still":(1,""),"Both":(3,""),
                                "Old":(2,""),"New":(1,""),"Plain":(0,"")})

    def test_shorthand_order_specificity_and_inline(self):
        items=self.marks("""<style>
            .result {text-decoration-line:underline;text-decoration:none}
            #main {text-decoration:underline solid red}
            a {text-decoration:line-through}
        </style><a class="result" href="/one">One</a>
        <a id="main" class="result" href="/two">Two</a>
        <a style="text-decoration:underline line-through" href="/three">Three</a>""")
        self.assertEqual(items,{"One":(0,"/one"),"Two":(1,"/two"),"Three":(3,"/three")})

    def test_scoped_utilities_preserve_weight_and_link_destinations(self):
        items=render("""<style>@layer utilities {
            .theme :is(.no-underline){text-decoration-line:none}
            .theme :is(.heading){font-weight:500}
        }</style><div class="theme"><a class="no-underline" href="/one">
            <h3 class="heading">Heading</h3><span>Details</span></a></div>
        <a class="no-underline" href="/two">Outside</a>""")
        text=[(r["data"],r["href"],r["textLines"],r["medium"])
              for r in items if r["kind"]=="text" and r["data"].strip()]
        self.assertEqual(text,[("Heading","/one",0,True),("Details","/one",0,False),
                               ("Outside","/two",1,False)])
