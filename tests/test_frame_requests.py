"""Bound frame navigation proposals before the host applies network policy."""
from contextlib import closing
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from document import Document
from script import Realm

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
SITE = "https://library.test:8080/books/index.html"


def document(source="<body></body>"):
    tree = Document(SITE)
    tree.feed(source)
    tree.close()
    return tree


class FrameRequests(unittest.TestCase):
    def test_connected_frame_keeps_only_final_source_and_deduplicates(self):
        script = """
            globalThis.testFrame=document.createElement('iframe');
            testFrame.src='/first';
            document.body.appendChild(testFrame);
            testFrame.src='/final?value=1#entry';
            testFrame.setAttribute('src','/final?value=1#entry');
        """
        with closing(Realm(ENGINE, SITE, document(), [("s", script)])) as realm:
            request, = realm.command({"op":"frameRequests"})
            self.assertEqual(request["url"], "https://library.test:8080/final?value=1#entry")
            self.assertEqual(request["generation"], 1)
            self.assertGreater(request["node"], 0)
            self.assertEqual(realm.command({"op":"frameRequests"}), [])

            self.assertTrue(realm.command("testFrame.src='/final?value=1#entry'", "s"))
            self.assertEqual(realm.command({"op":"frameRequests"}), [])

            self.assertTrue(realm.command("testFrame.src='/cancelled';testFrame.removeAttribute('src')", "s"))
            self.assertEqual(realm.command({"op":"frameRequests"}), [])

            self.assertTrue(realm.command("testFrame.src='/removed';testFrame.remove()", "s"))
            self.assertEqual(realm.command({"op":"frameRequests"}), [])

            self.assertTrue(realm.command("testFrame.src='/again';document.body.appendChild(testFrame)", "s"))
            request, = realm.command({"op":"frameRequests"})
            self.assertEqual((request["url"], request["generation"]),
                             ("https://library.test:8080/again", 2))

            self.assertTrue(realm.command("testFrame.src='/temporary';testFrame.src='/again'", "s"))
            self.assertEqual(realm.command({"op":"frameRequests"}), [])

    def test_initial_frame_and_queue_limit(self):
        tree = document('<base href="/fixed/"><body><iframe src="first"></iframe></body>')
        with closing(Realm(ENGINE, SITE, tree, [])) as realm:
            initial, = realm.command({"op":"frameRequests"})
            self.assertEqual(initial["url"], "https://library.test:8080/fixed/first")
            self.assertEqual(initial["generation"], 1)

            self.assertTrue(realm.command("""
                globalThis.more=[];
                for(let i=0;i<10;i++) {
                    const frame=document.createElement('iframe');
                    frame.src='/frame-'+i;
                    document.body.appendChild(frame);
                    more.push(frame);
                }
            """, "s"))
            requests = realm.command({"op":"frameRequests"})
            self.assertEqual(len(requests), 10)
            self.assertEqual([row["url"] for row in requests],
                             ["https://library.test:8080/frame-"+str(i) for i in range(10)])
            self.assertEqual(len({row["node"] for row in requests}), 10)

            self.assertTrue(realm.command("more[8].src='/later'", "s"))
            later, = realm.command({"op":"frameRequests"})
            self.assertEqual(later["url"], "https://library.test:8080/later")

    def test_srcdoc_suppresses_network_source_until_removed(self):
        script = """
            globalThis.inlineFrames=[];
            for(let i=0;i<16;i++) {
                const frame=document.createElement('iframe');
                frame.src='/not-requested-'+i;
                frame.srcdoc='<p>Inline</p>';
                document.body.appendChild(frame);
                inlineFrames.push(frame);
            }
            globalThis.networkFrame=document.createElement('iframe');
            networkFrame.src='/network';
            document.body.appendChild(networkFrame);
        """
        with closing(Realm(ENGINE, SITE, document(), [("s", script)])) as realm:
            network, = realm.command({"op":"frameRequests"})
            self.assertEqual(network["url"], "https://library.test:8080/network")

            self.assertTrue(realm.command("inlineFrames[0].removeAttribute('srcdoc')", "s"))
            activated, = realm.command({"op":"frameRequests"})
            self.assertEqual(activated["url"],
                             "https://library.test:8080/not-requested-0")

    def test_parser_inert_frames_do_not_displace_network_frame(self):
        inline = "".join(
            f'<iframe src="/not-requested-{i}" srcdoc="Inline"></iframe>'
            for i in range(16))
        hidden = "".join(
            f'<iframe src="/hidden-{i}"></iframe>' for i in range(16))
        tree = document(
            f'<body>{inline}<template>{hidden}</template>'
            '<iframe src="/network"></iframe></body>')
        with closing(Realm(ENGINE, SITE, tree, [])) as realm:
            network, = realm.command({"op":"frameRequests"})
            self.assertEqual(network["url"], "https://library.test:8080/network")


if __name__ == "__main__":
    unittest.main()
