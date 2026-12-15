"""Node document-order comparisons follow the DOM bitmask contract."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))

from document import Document
from script import Realm


ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
URL = "https://library.test/"


class CompareDocumentPositionTests(unittest.TestCase):
    def setUp(self):
        tree = Document(URL)
        tree.feed(
            '<main id="root"><section id="first"><b id="child"></b></section>'
            '<section id="second"></section><section id="third"></section></main>'
        )
        tree.close()
        self.page = Realm(ENGINE, URL, tree, [], restricted=True)
        self.addCleanup(self.page.close)

    def js(self, source):
        result = self.page.command(
            """
            const check=ok=>{if (!ok) throw Error("check failed")};
            const root=document.getElementById("root");
            const first=document.getElementById("first");
            const second=document.getElementById("second");
            const third=document.getElementById("third");
            const child=document.getElementById("child");
            """ + source,
            "s",
        )
        self.assertIs(result, True)

    def test_constants_identity_siblings_and_ancestors(self):
        self.js(
            """
            check(Node.DOCUMENT_POSITION_DISCONNECTED===1);
            check(Node.DOCUMENT_POSITION_PRECEDING===2);
            check(Node.DOCUMENT_POSITION_FOLLOWING===4);
            check(Node.DOCUMENT_POSITION_CONTAINS===8);
            check(Node.DOCUMENT_POSITION_CONTAINED_BY===16);
            check(Node.DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC===32);
            check(first.DOCUMENT_POSITION_FOLLOWING===4);
            check(Node.prototype.compareDocumentPosition.length===1);
            check(first.compareDocumentPosition(first)===0);
            check(first.compareDocumentPosition(second)===Node.DOCUMENT_POSITION_FOLLOWING);
            check(second.compareDocumentPosition(first)===Node.DOCUMENT_POSITION_PRECEDING);
            check(first.compareDocumentPosition(child)===(
                Node.DOCUMENT_POSITION_FOLLOWING|Node.DOCUMENT_POSITION_CONTAINED_BY));
            check(child.compareDocumentPosition(first)===(
                Node.DOCUMENT_POSITION_PRECEDING|Node.DOCUMENT_POSITION_CONTAINS));
            check(document.compareDocumentPosition(child)===(
                Node.DOCUMENT_POSITION_FOLLOWING|Node.DOCUMENT_POSITION_CONTAINED_BY));
            """
        )

    def test_fragment_and_disconnected_order_is_stable_and_reversible(self):
        self.js(
            """
            const fragment=document.createDocumentFragment();
            const a=document.createElement("i"), b=document.createElement("u");
            fragment.append(a,b);
            check(fragment.compareDocumentPosition(a)===(
                Node.DOCUMENT_POSITION_FOLLOWING|Node.DOCUMENT_POSITION_CONTAINED_BY));
            check(a.compareDocumentPosition(b)===Node.DOCUMENT_POSITION_FOLLOWING);

            const left=document.createElement("aside"), right=document.createElement("nav");
            const lr=left.compareDocumentPosition(right), rl=right.compareDocumentPosition(left);
            const common=Node.DOCUMENT_POSITION_DISCONNECTED|
                Node.DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC;
            check((lr&common)===common && (rl&common)===common);
            check(Boolean(lr&Node.DOCUMENT_POSITION_FOLLOWING)!==
                  Boolean(rl&Node.DOCUMENT_POSITION_FOLLOWING));
            check(Boolean(lr&Node.DOCUMENT_POSITION_PRECEDING)!==
                  Boolean(rl&Node.DOCUMENT_POSITION_PRECEDING));
            check(left.compareDocumentPosition(right)===lr);
            check(right.compareDocumentPosition(left)===rl);
            """
        )

    def test_validation_and_cludo_document_order_sort(self):
        self.js(
            """
            const expectTypeError=run=>{let name="none";try{run()}catch(e){name=e.name}check(name==="TypeError")};
            expectTypeError(()=>first.compareDocumentPosition(null));
            expectTypeError(()=>first.compareDocumentPosition({}));
            expectTypeError(()=>Node.prototype.compareDocumentPosition.call({},first));

            const nodes=[third,first,second];
            nodes.sort((e,t)=>e.compareDocumentPosition(t)&Node.DOCUMENT_POSITION_FOLLOWING?-1:1);
            check(nodes.map(node=>node.id).join() === "first,second,third");
            """
        )


if __name__ == "__main__":
    unittest.main()
