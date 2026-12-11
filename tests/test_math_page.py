"""Math in the plan text, drawn by the bundled katex.js (math.js).

What math() draws is checked under node, with and without katex.js loaded; that the
browser lays the MathML out was checked in a real browser (wiki 07).
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pagejs import needs_node, page, math_page, parse  # noqa: E402
from planning import approval  # noqa: E402
from planning.approval import ApprovalServer, ApprovalStore  # noqa: E402

has_katex = unittest.skipUnless(approval.KATEX_FILE.exists(), "vendor/katex not fetched")


def drawn(text: str) -> str:
    return math_page().call("math", text)


def formulas(text: str) -> list[str]:
    """The source of each formula math() drew, from its tooltip."""
    return [n.attrs["title"] for n in parse(drawn(text)).find_all("span", cls="math")]


class TestThePage(unittest.TestCase):
    def test_katex_is_loaded_only_when_the_server_has_it(self):
        self.assertNotIn('src="vendor/katex.js"', approval.page_html())
        page_ = approval.page_html(math=True)
        self.assertEqual(page_.count('<script src="vendor/katex.js"></script>'), 1)
        self.assertLess(page_.index("vendor/katex.js"), page_.index("planning-mcp/state.js"))
        self.assertLess(page_.index("planning-mcp/html.js"), page_.index("planning-mcp/math.js"))
        self.assertNotIn("planning-mcp:katex", approval.page_html(math=True, workflow=True))
        self.assertNotIn("planning-mcp:katex", approval.page_html())

    def test_the_manifest_pins_what_is_on_disk(self):
        manifest = json.loads((approval.VENDOR_DIR / "manifest.json").read_text(encoding="utf-8"))
        for item in manifest["katex"]["files"]:
            path = approval.VENDOR_DIR.parent / item["path"]
            if path.exists():
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), item["sha256"])


class TestServing(unittest.TestCase):
    def serve(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ui = ApprovalServer(ApprovalStore(Path(tmp.name)), port=0, open_browser=False)
        self.assertTrue(ui.start())
        self.addCleanup(ui.shutdown)
        return ui

    def get(self, ui, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{ui._httpd.server_address[1]}{path}", timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as exc:
            return exc.code, b""

    @has_katex
    def test_the_bundle_is_served_and_the_page_loads_it(self):
        ui = self.serve()
        status, body = self.get(ui, approval.KATEX_ROUTE)
        self.assertEqual(status, 200)
        self.assertEqual(body, approval.KATEX_FILE.read_bytes())
        self.assertIn('src="vendor/katex.js"', self.get(ui, "/")[1].decode("utf-8"))

    def test_a_file_that_is_not_the_pinned_one_is_not_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "katex.min.js"
            fake.write_bytes(b"alert(1)")
            with mock.patch.object(approval, "KATEX_FILE", fake):
                self.assertIn("sha256", approval.load_katex()[1])
                ui = self.serve()
                self.assertIsNone(ui.katex)
                self.assertEqual(self.get(ui, approval.KATEX_ROUTE)[0], 404)
                self.assertNotIn("vendor/katex.js", self.get(ui, "/")[1].decode("utf-8"))
            with mock.patch.object(approval, "KATEX_FILE", Path(tmp) / "none.js"):
                self.assertIn("missing", approval.load_katex()[1])


@needs_node
class TestWithoutKatex(unittest.TestCase):
    """No katex.js (a --no-vendor package): the text exactly as the model wrote it."""

    def test_text_is_escaped_and_nothing_else(self):
        for text in ("$x^2$ <b>", "\\(a\\)", "plain", ""):
            self.assertEqual(page().call("math", text), page().call("esc", text))
        self.assertEqual(page().call("math", None), "")


@needs_node
@has_katex
class TestMath(unittest.TestCase):
    def test_text_without_math_is_what_escaping_puts_in(self):
        for text in ("plain <b>&", "C:\\temp\\new", "a $ b", ""):
            self.assertEqual(drawn(text), page().call("esc", text))

    def test_each_delimiter(self):
        self.assertEqual(formulas("$x^2$ 이다"), ["x^2"])
        self.assertEqual(formulas("\\(a\\) 와 \\[b\\]"), ["a", "b"])
        node = parse(drawn("$$\\sum_i x_i$$"))
        self.assertTrue(node.has("span", cls="math block"))
        self.assertTrue(node.has("math"))
        self.assertIn("이다", parse(drawn("$x^2$ 이다")).text())

    def test_a_dollar_that_is_not_math_stays_text(self):
        for text in ("$HOME/bin 과 $PATH", "US$5 and US$10", "costs $5, $10",
                     "a$x$", "$x$5", "$ x$", "\\$ 5 \\$", "$5, $10 정도 ($HOME 경로)"):
            self.assertEqual(formulas(text), [], text)

    def test_json_escapes_are_put_back_inside_a_formula(self):
        # "\frac", "\times", "\beta", "\rho", "\neq" written in JSON with one backslash.
        self.assertEqual(formulas("$\x0crac{a}{b}$"), ["\\frac{a}{b}"])
        self.assertEqual(formulas("$a\times b$"), ["a\\times b"])
        self.assertEqual(formulas("$\x08eta + \rho$"), ["\\beta + \\rho"])
        self.assertEqual(formulas("$a \neq b$"), ["a \\neq b"])
        # A line break that is a line break stays one, and is not math.
        self.assertEqual(formulas("e.g. line\neq x"), [])
        self.assertIn("\n", parse(drawn("$$a\nb$$")).one("span", cls="math block").attrs["title"])

    def test_a_formula_that_does_not_parse_is_shown_as_written(self):
        self.assertEqual(drawn("$\\frac{a$ 끝"), page().call("esc", "$\\frac{a$ 끝"))

    def test_markup_in_a_formula_cannot_reach_the_page(self):
        node = parse(drawn("$\\text{<img src=x onerror=alert(1)>}$ <script>"))
        self.assertFalse(node.has("img") or node.has("script"))
        node = parse(drawn("$\\href{javascript:alert(1)}{x}$"))
        self.assertFalse(node.has("a"))

    def test_the_card_draws_the_goal_and_titles_with_math(self):
        d = {"id": "r1", "plan_id": "plan_1", "goal": "$E=mc^2$ 검증", "summary": "",
             "phase": "PLAN", "version": "9.9.9", "decided": None, "agent_waiting": True,
             "tasks": [{"task_id": 1, "title": "$\\int_0^1 x\\,dx$ 계산", "status": "PENDING",
                        "done_when": "$x>0$ 확인"}]}
        card = parse(math_page().call("requestCard", d))
        self.assertEqual([n.attrs["title"] for n in card.find_all("span", cls="math")],
                         ["E=mc^2", "\\int_0^1 x\\,dx", "x>0"])
        # The criterion's field keeps the source, so editing it edits what was written.
        self.assertEqual(card.one("input", cls="dwi").attrs["value"], "$x>0$ 확인")


if __name__ == "__main__":
    unittest.main()
