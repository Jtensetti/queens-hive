"""Independent CSP admission for external, element and attribute styles."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))

from csp import NoncePolicy, StylePolicy
from document import Document

SITE = "https://library.test/app/index.html"


class StylePolicies(unittest.TestCase):
    def policy(self,*values):
        result = StylePolicy.from_headers(values,Document(SITE))
        self.assertIsNotNone(result)
        return result

    def test_channels_use_their_own_effective_directives(self):
        policy = self.policy(
            "style-src 'self'; style-src-elem 'self' 'unsafe-inline'; "
            "style-src-attr 'none'")
        self.assertTrue(policy.permits_inline("element"))
        self.assertFalse(policy.permits_inline("attribute"))
        self.assertTrue(policy.permits_url(SITE,SITE.rsplit("/",1)[0]+"/theme.css"))

        inverse = self.policy(
            "style-src 'self'; style-src-elem 'self'; "
            "style-src-attr 'unsafe-inline'")
        self.assertFalse(inverse.permits_inline("element"))
        self.assertTrue(inverse.permits_inline("attribute"))

    def test_every_policy_must_admit_each_channel(self):
        policy = self.policy("style-src 'self' 'unsafe-inline'",
                             "style-src-elem 'self'; style-src-attr 'unsafe-inline'")
        self.assertFalse(policy.permits_inline("element"))
        self.assertTrue(policy.permits_inline("attribute"))
        self.assertTrue(policy.permits_url(SITE,SITE+"theme.css"))
        self.assertFalse(policy.permits_url(SITE,"https://other.test/theme.css"))

    def test_style_and_default_fallbacks_are_kept_separate(self):
        style = self.policy("default-src 'none'; style-src https://cdn.test/assets/")
        self.assertTrue(style.permits_url(SITE,"https://cdn.test/assets/theme.css"))
        self.assertFalse(style.permits_url(SITE,"https://cdn.test/other/theme.css"))
        self.assertFalse(style.permits_inline("element"))
        self.assertFalse(style.permits_inline("attribute"))

        default = self.policy("default-src 'self' 'unsafe-inline'")
        self.assertTrue(default.permits_url(SITE,SITE+"theme.css"))
        self.assertTrue(default.permits_inline("element"))
        self.assertTrue(default.permits_inline("attribute"))

    def test_nonce_and_hash_do_not_create_unattested_inline_authority(self):
        for token in ("'nonce-Y29kZQ=='","'sha256-Y29kZQ=='"):
            with self.subTest(token=token):
                policy = self.policy("style-src 'self' 'unsafe-inline' "+token)
                self.assertFalse(policy.permits_inline("element"))
                self.assertFalse(policy.permits_inline("attribute"))

    def test_script_admission_can_delegate_style_channels_without_weakening_default(self):
        tree = Document(SITE)
        raw = "script-src 'nonce-Y29kZQ=='; style-src 'none'"
        self.assertIsNone(NoncePolicy.from_headers([raw],tree))
        delegated = NoncePolicy.from_headers([raw],tree,require_inline_styles=False)
        self.assertIsNotNone(delegated)
        self.assertTrue(delegated.grants("Y29kZQ=="))

    def test_unknown_duplicate_and_base_sensitive_policies_fail_closed(self):
        tree = Document(SITE)
        self.assertIsNone(StylePolicy.from_headers(["sandbox allow-scripts"],tree))
        self.assertIsNone(StylePolicy.from_headers(
            ["style-src 'self'; style-src https:"],tree))
        tree.has_base = True
        self.assertIsNone(StylePolicy.from_headers(
            ["style-src 'self'; base-uri 'self'"],tree))


if __name__ == "__main__":
    unittest.main()
