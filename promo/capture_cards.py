"""Draw scenario.json with the server's own approval page and save the cards for the video.

    python3 capture_cards.py            # writes cards.json
    python3 capture_cards.py page.png   # also saves the whole page as a picture

The film shows the real page, not a mock-up: this seeds a throwaway state directory the way
tools/page_preview.py does, serves it with the real ApprovalServer, and lets snapshot.mjs
click through it and keep each card's HTML.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import page_preview as preview  # noqa: E402
from planning.approval import ApprovalServer, ApprovalStore  # noqa: E402

PORT = 8812


def main() -> int:
    fixtures = preview.load_fixtures(path=HERE / "scenario.json")
    for item in fixtures["requests"]:
        if item["summary"] == "@halt":
            item["summary"] = ("같은 호출이 3회 연속 반복되었습니다.\n"
                               "에이전트의 마지막 생각: 잠깐, 다시 생각해 보면…")
    with tempfile.TemporaryDirectory(prefix="promo-cards-") as tmp:
        store = ApprovalStore(Path(tmp))
        preview.seed(store.state_dir, fixtures)
        server = ApprovalServer(store, port=PORT, open_browser=False)
        if not server.start() or not server.owns_page:
            print(f"Port {PORT} is taken.", file=sys.stderr)
            return 1
        try:
            return subprocess.call(["node", str(HERE / "snapshot.mjs"), server.url, *sys.argv[1:]])
        finally:
            server.shutdown()


if __name__ == "__main__":
    sys.exit(main())
