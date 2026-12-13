"""Generate offline frames for AppKit using the same bundled host and layout as a user."""
from contextlib import closing
import json
from pathlib import Path
import sys
from unittest.mock import patch

bundle = Path(sys.argv[1]).resolve()
sys.path.insert(0,str(bundle/"host"))
from browser import Session
from transport import Reply

address = "https://library.test/"
html = """<form>
    <p>Visa träffar</p>
    <label><input name=open type=checkbox>Öppet nu</label>
    <label><input type=checkbox disabled checked>Alla språk</label>
    <p>Avdelning</p>
    <label><input name=area type=radio value=all checked>Alla</label>
    <label><input name=area type=radio value=kids>Barn</label>
    </form>"""

with patch("browser.fetch",return_value=Reply(html,address,"text/html","","","")) as send, \
        closing(Session(address,"compatible",bundle/"hive-page")) as session:
    frames = [session.render()]
    controls = [r for r in frames[0]["runs"] if r["kind"]=="toggle"]
    for row in (controls[0],controls[3]):
        frames.append(session.click(row["target"]))
    send.assert_called_once()
    print(json.dumps(frames))
