"""Dynamic meta CSP activation is monotonic across transient DOM mutations."""
from contextlib import closing
import unittest

from test_page import Document, ENGINE
from script import Realm


SITE = "https://library.test/"


def realm():
    tree = Document(SITE)
    tree.feed("<!doctype html><html><head></head><body></body></html>")
    tree.close()
    return Realm(ENGINE, SITE, tree, [], framed=True)


class MetaCSPActivationLog(unittest.TestCase):
    def policies(self, page):
        value = page.command({"op": "snapshot"})["metaCSPActivations"]
        self.assertEqual(set(value), {"policies", "overflow"})
        self.assertIs(type(value["overflow"]), bool)
        self.assertIs(type(value["policies"]), list)
        return value

    def test_append_then_remove_in_one_command_remains_recorded(self):
        with closing(realm()) as page:
            self.assertIs(page.command(r"""
                const policy=document.createElement('meta');
                policy.setAttribute('http-equiv','Content-Security-Policy');
                policy.setAttribute('content',"style-src 'none'");
                document.head.appendChild(policy);
                policy.remove();
            """, "s"), True)
            self.assertEqual(self.policies(page), {
                "policies": ["style-src 'none'"], "overflow": False,
            })

    def test_only_insertion_activates_and_reinsertion_uses_current_content(self):
        with closing(realm()) as page:
            self.assertIs(page.command(r"""
                const policy=document.createElement('meta');
                document.head.appendChild(policy);
                policy.setAttribute('http-equiv','Content-Security-Policy');
                policy.setAttribute('content',"style-src 'none'");
            """, "s"), True)
            # CSP meta processing happens at insertion. Attribute changes on an
            # already connected element do not retroactively activate it.
            self.assertEqual(self.policies(page), {
                "policies": [], "overflow": False,
            })

            self.assertIs(page.command(r"""
                const current=document.querySelector('meta');
                current.remove();
                document.head.appendChild(current);
                current.remove();
                current.setAttribute('content',"style-src 'self'");
                document.head.appendChild(current);
            """, "s"), True)
            self.assertEqual(self.policies(page), {
                "policies": ["style-src 'none'", "style-src 'self'"],
                "overflow": False,
            })

    def test_duplicate_reinsertions_are_bounded_and_keep_first_order(self):
        with closing(realm()) as page:
            self.assertIs(page.command(r"""
                const add=value=>{
                    const policy=document.createElement('meta');
                    policy.setAttribute('http-equiv','Content-Security-Policy');
                    policy.setAttribute('content',value);
                    document.head.appendChild(policy);
                    policy.remove();
                };
                add("style-src 'self'");
                add("style-src 'none'");
                add("style-src 'self'");
            """, "s"), True)
            self.assertEqual(self.policies(page), {
                "policies": ["style-src 'self'", "style-src 'none'"],
                "overflow": False,
            })

    def test_meta_in_a_connected_second_head_is_still_processed(self):
        with closing(realm()) as page:
            self.assertIs(page.command(r"""
                const second=document.createElement('head');
                const policy=document.createElement('meta');
                policy.setAttribute('http-equiv','Content-Security-Policy');
                policy.setAttribute('content',"style-src 'none'");
                second.appendChild(policy);
                document.documentElement.appendChild(second);
                second.remove();
            """, "s"), True)
            self.assertEqual(self.policies(page), {
                "policies": ["style-src 'none'"], "overflow": False,
            })

    def test_unique_policy_cap_is_sticky_and_never_exposes_excess_text(self):
        with closing(realm()) as page:
            self.assertIs(page.command(r"""
                for (let i=0; i<33; i++) {
                    const policy=document.createElement('meta');
                    policy.setAttribute('http-equiv','Content-Security-Policy');
                    policy.setAttribute('content',"style-src 'self'; report-to p"+i);
                    document.head.appendChild(policy);
                    policy.remove();
                }
            """, "s"), True)
            value = self.policies(page)
            self.assertEqual(len(value["policies"]), 32)
            self.assertTrue(value["overflow"])

            # Overflow is a permanent fail-closed signal for this realm.
            self.assertIs(page.command(r"""
                const policy=document.createElement('meta');
                policy.setAttribute('http-equiv','Content-Security-Policy');
                policy.setAttribute('content',"style-src 'none'");
                document.head.appendChild(policy);
            """, "s"), True)
            later = self.policies(page)
            self.assertEqual(later["policies"], value["policies"])
            self.assertTrue(later["overflow"])

    def test_utf8_byte_cap_fails_closed_without_copying_oversized_content(self):
        with closing(realm()) as page:
            self.assertIs(page.command(r"""
                const policy=document.createElement('meta');
                policy.setAttribute('http-equiv','Content-Security-Policy');
                policy.setAttribute('content',"style-src 'self'; report-to "+'å'.repeat(32768));
                document.head.appendChild(policy);
            """, "s"), True)
            self.assertEqual(self.policies(page), {
                "policies": [], "overflow": True,
            })


if __name__ == "__main__":
    unittest.main()
