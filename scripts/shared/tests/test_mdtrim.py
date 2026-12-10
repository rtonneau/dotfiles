import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest

SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SHARED))
import mdtrim  # noqa: E402


def body(n):
    return [f"Body paragraph {i} with enough words." for i in range(n)]


class TrimTests(unittest.TestCase):
    def test_cuts_back_matter_but_keeps_appendix(self):
        lines = ["# Title", *body(20), "## References", "[1] A. Author, J. Phys. 2020.",
                 "## Appendix A", "Appendix text."]
        out, _, cut = mdtrim.trim("\n".join(lines))
        self.assertNotIn("A. Author", out)
        self.assertIn("Appendix text.", out)
        self.assertEqual(cut, ["## References"])

    def test_keeps_early_references_heading(self):
        lines = ["## References to prior work", *body(20)]
        out, _, cut = mdtrim.trim("\n".join(lines))
        self.assertIn("References to prior work", out)
        self.assertEqual(cut, [])

    def test_drops_running_lines_and_page_counters(self):
        header = "Journal of Applied Things, Vol. 3"
        lines = []
        for page in range(1, 5):
            lines += [header, f"Page {page} of 4", *body(3)]
        out, removed, _ = mdtrim.trim("\n".join(lines))
        self.assertNotIn(header, out)
        self.assertNotIn("Page 2 of 4", out)
        self.assertEqual(removed[header], 4)

    def test_keeps_repeated_equations_and_tables(self):
        lines = ["$E = mc^2$ is the relation"] * 5 + ["| a | b |"] * 5
        out, _, _ = mdtrim.trim("\n".join(lines))
        self.assertEqual(out.count("$E = mc^2$"), 5)
        self.assertEqual(out.count("| a | b |"), 5)


class WrapperTests(unittest.TestCase):
    def test_writes_lite_file(self):
        spec = importlib.util.spec_from_file_location("trimcli", SHARED / "mistral-trim-md.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "paper.md"
            src.write_text("\n".join(["# T", *body(20), "## Funding", "Grant 42."]), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                module.main([str(src)])
            lite = (Path(tmp) / "paper_lite.md").read_text(encoding="utf-8")
        self.assertNotIn("Grant 42", lite)
        self.assertIn("% smaller", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
