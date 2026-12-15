"""The host accepts only bounded, append-only meta CSP activation logs."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))

from browser import (FrameContext, _initial_meta_csp_activations,
                     _validated_meta_csp_activations)
from document import Document

SITE = "https://example.test/frame"


class MetaCSPHost(unittest.TestCase):
    def test_log_must_extend_the_exact_previous_prefix(self):
        value = {"policies":["style-src 'self'","style-src 'none'"],"overflow":False}
        self.assertEqual(_validated_meta_csp_activations(
            value,("style-src 'self'",)),(tuple(value["policies"]),False))
        for invalid in (
            {"policies":["style-src 'none'"],"overflow":False},
            {"policies":["style-src 'self'","style-src 'self'"],"overflow":False},
            {"policies":[],"overflow":0},
            {"policies":[],"overflow":False,"extra":True},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                _validated_meta_csp_activations(invalid,("style-src 'self'",))

    def test_caps_are_rechecked_at_the_host_boundary(self):
        with self.assertRaises(ValueError):
            _validated_meta_csp_activations({
                "policies":[str(index) for index in range(33)],"overflow":True})
        with self.assertRaises(ValueError):
            _validated_meta_csp_activations({
                "policies":["å"*32769],"overflow":True})
        self.assertEqual(_validated_meta_csp_activations({
            "policies":["x"],"overflow":True}),(("x",),True))
        with self.assertRaises(ValueError):
            _validated_meta_csp_activations({
                "policies":["\ud800"],"overflow":False})

        tree = Document(SITE)
        tree.feed('<html><head><meta http-equiv="Content-Security-Policy" '
                  'content="\ud800"></head><body></body></html>')
        tree.close()
        child = FrameContext(1,1,SITE,SITE,tree)
        self.assertTrue(child.meta_csp_overflow)
        self.assertFalse(child.paint_styles)

    def test_new_or_invalid_child_log_permanently_closes_styles(self):
        tree = Document(SITE)
        tree.feed("<p>child</p>")
        tree.close()
        child = FrameContext(1,1,SITE,SITE,tree)
        child.observe_csp_activations({
            "metaCSPActivations":{"policies":["style-src 'none'"],"overflow":False}})
        self.assertFalse(child.paint_styles)
        child.observe_csp_activations({
            "metaCSPActivations":{"policies":[],"overflow":False}})
        self.assertFalse(child.paint_styles)

    def test_template_head_is_not_part_of_the_initial_activation_prefix(self):
        tree = Document(SITE)
        tree.feed("""<template><head><meta http-equiv="Content-Security-Policy"
                  content="frame-src 'none'"></head></template>""")
        tree.close()
        self.assertEqual(_initial_meta_csp_activations(tree),((),False))

        unicode_space = Document(SITE)
        unicode_space.feed(
            '<head><meta http-equiv="\u00a0Content-Security-Policy\u00a0" '
            'content="frame-src \'none\'"></head>')
        unicode_space.close()
        self.assertEqual(_initial_meta_csp_activations(unicode_space),((),False))


if __name__ == "__main__":
    unittest.main()
