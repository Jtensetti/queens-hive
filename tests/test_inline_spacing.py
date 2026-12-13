"""Preserve spacing across inline text runs and labels in a collapsed menu."""
from types import SimpleNamespace
import unittest
from urllib.parse import urljoin

from test_page import Document, render
from visuals import decorate


def menu(content):
    markup = ('<header><a href="/"><img alt="Home"></a>'
              '<button aria-controls="items">Meny</button>'
              '<nav id="items" hidden>' + content + '</nav></header>')
    tree = Document("https://library.test/")
    tree.feed(markup)
    tree.finish()
    runs = render(markup)
    decorate(SimpleNamespace(tree=tree, resolve=lambda href: urljoin(tree.base,href)),runs)
    return next(run.get("menu",[]) for run in runs if run["data"]=="Meny")


class InlineSpacing(unittest.TestCase):
    def test_grid_and_flex_preserve_non_collapsible_spaces(self):
        for display in ("grid","flex"):
            with self.subTest(display=display):
                runs = render(f'<a href="/one" style="display:{display}">'
                              '<b>1</b>&nbsp;<em>000</em>&#8239;<span>kr</span>&thinsp;<i>!</i>'
                              '\n \t\r\f</a>')
                self.assertEqual([(r["data"],r["href"]) for r in runs if r["kind"]=="text"],
                                 [(s,"/one") for s in ("1","\xa0","000","\u202f","kr","\u2009","!")])

    def test_menu_highlights_do_not_split_words_or_punctuation(self):
        self.assertEqual(menu('<a href="/one">  <mark>Bibliotek</mark>et, <em>öppet</em>!</a>'
                              '<a href="/two">E-<b>tjänster</b><br>och  \n  blanketter</a>'
                              '<a href="/three">Kapitel&nbsp;<i>2</i></a>'),
                         [dict(label=label,url="https://library.test/"+slug) for label,slug in
                          (("Biblioteket, öppet!","one"),("E-tjänster och blanketter","two"),
                           ("Kapitel\xa02","three"))])

    def test_menu_hidden_text_and_templates_are_excluded(self):
        links = menu('<a href="/one"><span hidden>wrong</span>Sök<svg><text>icon</text></svg>'
                     '<span aria-hidden="true">→</span></a>'
                     '<template><a href="/unused" aria-label="Template">Template</a></template>'
                     '<a href="/two" aria-label="Flikar">X</a>')
        self.assertEqual(links,[dict(label="Sök",url="https://library.test/one"),
                                dict(label="Flikar",url="https://library.test/two")])

    def test_menu_label_budget_and_explicit_breaks(self):
        links = menu('<a href="/x"><div>Här</div><div>finns</div>'+'a'*300+'</a>')
        self.assertEqual(links[0]["label"],"Här finns "+"a"*110)

    def test_excerpt_no_implicit_spaces_in_words(self):
        markup = '<p>Ditt <mark>bibliotek</mark> är nära. <b>En</b> <em>till</em> <mark>träff</mark>!</p>'
        for width in (390,1024,1440):
            runs = render(markup,width)
            self.assertEqual("".join(r["data"] for r in runs if r["kind"]=="text"),
                             "Ditt bibliotek är nära. En till träff!")
