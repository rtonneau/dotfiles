import base64
import contextlib
import importlib.util
import io
import json
import os
import shutil
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "mistral-ocr.py"
PNG = b"\x89PNG\r\n\x1a\nfake"


def page(index, markdown, images=(), **extra):
    return {"index": index, "markdown": markdown, "images": list(images), "dimensions": None, **extra}


def image(image_id, data=PNG, prefix=True):
    b64 = base64.b64encode(data).decode()
    return {"id": image_id, "image_base64": f"data:image/png;base64,{b64}" if prefix else b64}


def sample_doc():
    body = "\n\n".join(f"Paragraph {i} of the body text." for i in range(12))
    return {"model": "mistral-ocr-test", "pages": [
        page(0, "# A Paper\n\nWe build on [1] and [2-3], see also [1, 3].\n\n"
                "The interval $[1,2]$ stays and so does [link](http://x).\n\n"
                "![img-0.jpeg](img-0.jpeg)\n\nFigure 1: A figure.\n\n"
                "| a | b |\n| --- | --- |\n| 1 | 2 |\n\n" + body,
             [image("img-0.jpeg")]),
        page(1, "More text with $$E = mc^2$$ and [4].\n\n![img-0.jpeg](img-0.jpeg)\n\n"
                "## Acknowledgements\n\nThanks to the funder.\n\n"
                "## References\n\n[1] A. Author, J. Phys. 1 (2020) 1.\n"
                "[2] B. Author, Title two,\ncontinued line.\n[3] C. Author, Nature 3 (2021).\n\n"
                "## Appendix A\n\nAppendix text.",
             [image("img-0.jpeg", b"second", prefix=False)]),
    ]}


class Base(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("mistral_ocr", SCRIPT)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pdf = self.root / "my paper.pdf"
        self.pdf.write_bytes(b"%PDF-1.7 fake")
        self.out = self.root / "my paper"
        self.client = Mock()
        self.client.files.upload.return_value = SimpleNamespace(id="file-123")
        self.client.ocr.process.return_value = SimpleNamespace(
            model_dump_json=lambda **kw: json.dumps(sample_doc()))
        self.addCleanup(patch.stopall)
        patch.dict(sys.modules, {"mistralai.client": SimpleNamespace(
            Mistral=Mock(return_value=self.client))}).start()
        patch.dict(os.environ, {"MISTRAL_API_KEY": "test-secret"}).start()

    def run_cli(self, *args, resolve=False):
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        extra = [] if resolve else ["--no-resolve"]
        with contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
            return self.module.main([str(self.pdf), "--no-color", *extra, *args])

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")


class ConvertTests(Base):
    def test_full_conversion(self):
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        kwargs = self.client.ocr.process.call_args.kwargs
        self.assertEqual(kwargs["model"], "mistral-ocr-latest")
        self.assertEqual(kwargs["document"], {"type": "file", "file_id": "file-123"})
        self.assertTrue(kwargs["include_image_base64"] and kwargs["extract_header"] and kwargs["extract_footer"])
        self.assertNotIn("table_format", kwargs)
        self.client.files.delete.assert_called_once_with(file_id="file-123")

        self.assertFalse(self.pdf.exists())  # the original is kept in not_to_use/
        self.assertEqual((self.out / "not_to_use/my paper.pdf").read_bytes(), b"%PDF-1.7 fake")
        self.assertFalse((self.out / "my paper.md").exists())
        md = self.read("not_to_use/my paper.md")
        self.assertIn("![img-0.jpeg](../assets/img-0.jpeg)", md)
        self.assertIn("![img-0.jpeg](../assets/p1-img-0.jpeg)", md)
        self.assertIn("](assets/img-0.jpeg)", self.read("my paper.lite.md"))
        self.assertEqual((self.out / "assets/img-0.jpeg").read_bytes(), PNG)
        self.assertEqual((self.out / "assets/p1-img-0.jpeg").read_bytes(), b"second")
        self.assertIn("[[1](../assets/references.md#ref-1)]", md)
        self.assertIn("[[2](../assets/references.md#ref-2)-[3](../assets/references.md#ref-3)]", md)
        self.assertIn("$[1,2]$", md)
        self.assertIn("[link](http://x)", md)
        self.assertIn("[4].", md)  # unknown reference number stays plain
        self.assertIn("| 1 | 2 |", md)
        self.assertIn("$$E = mc^2$$", md)
        self.assertNotIn("A. Author", md)
        self.assertIn("3 entries, see [assets/references.md](../assets/references.md)", md)
        self.assertIn("Appendix text.", md)

        refs = self.read("assets/references.md")
        self.assertIn('<a id="ref-2"></a>**[2]** B. Author, Title two, continued line.', refs)
        self.assertEqual(json.loads(self.read("assets/ocr.json"))["model"], "mistral-ocr-test")
        self.assertTrue((self.out / "my paper.lite.md").exists())
        self.assertIn("Citations linked", self.stdout.getvalue())
        self.assertIn("my paper.lite.md", self.stdout.getvalue())

    def test_lite_is_default_and_flag_still_accepted(self):
        for args in [(), ("--lite",)]:
            with self.subTest(args=args):
                if self.out.exists():
                    shutil.rmtree(self.out)
                    self.pdf.write_bytes(b"%PDF-1.7 fake")
                self.assertEqual(self.run_cli(*args), 0, self.stderr.getvalue())
                lite = self.read("my paper.lite.md")
                self.assertNotIn("Thanks to the funder", lite)
                self.assertIn("Appendix text.", lite)
                self.assertIn("Thanks to the funder", self.read("not_to_use/my paper.md"))

    def test_no_lite(self):
        self.assertEqual(self.run_cli("--no-lite"), 0, self.stderr.getvalue())
        self.assertTrue((self.out / "my paper.md").exists())
        self.assertFalse((self.out / "my paper.lite.md").exists())
        self.assertNotIn("lite.md", self.stdout.getvalue())
        self.assertIn("](assets/img-0.jpeg)", self.read("my paper.md"))  # the only text stays at the root
        self.assertEqual(sorted(p.name for p in (self.out / "not_to_use").iterdir()), ["my paper.pdf"])

    def test_pages_passed_and_validated(self):
        self.assertEqual(self.run_cli("--pages", "0-1"), 0)
        self.assertEqual(self.client.ocr.process.call_args.kwargs["pages"], "0-1")
        self.out.rename(self.root / "other")
        self.pdf.write_bytes(b"%PDF-1.7 fake")
        self.assertEqual(self.run_cli("--pages", "one"), 1)
        self.assertIn("Bad --pages", self.stderr.getvalue())

    def test_existing_output_refused_then_forced(self):
        self.out.mkdir()
        (self.out / "keep.txt").write_text("old", encoding="utf-8")
        self.assertEqual(self.run_cli(), 1)
        self.assertIn("--force", self.stderr.getvalue())
        self.client.ocr.process.assert_not_called()
        self.assertEqual(self.run_cli("--force"), 0, self.stderr.getvalue())
        backups = list(self.root.glob("my paper.bak.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "keep.txt").read_text(encoding="utf-8"), "old")
        self.assertTrue((self.out / "not_to_use/my paper.md").exists())

    def test_from_json_skips_mistral(self):
        self.assertEqual(self.run_cli(), 0)
        self.client.reset_mock()
        with patch.dict(os.environ, {"MISTRAL_API_KEY": ""}), patch.dict(sys.modules, {"keyring": None}):
            self.assertEqual(self.run_cli("--from-json", "--force"), 0, self.stderr.getvalue())
        self.client.files.upload.assert_not_called()
        self.assertTrue((self.out / "my paper.lite.md").exists())
        self.assertTrue((self.out / "assets/ocr.json").exists())

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.run_cli("--dry-run"), 0)
        self.client.files.upload.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertIn("Would write:", self.stdout.getvalue())
        self.assertIn("my paper.lite.md", self.stdout.getvalue())
        self.assertIn(f"Would write: {self.out / 'not_to_use' / 'my paper.md'}", self.stdout.getvalue())
        self.assertIn(f"Would move my paper.pdf to {self.out / 'not_to_use'}", self.stdout.getvalue())
        self.assertTrue(self.pdf.exists())

    def test_missing_key_and_bad_input(self):
        with patch.dict(os.environ, {"MISTRAL_API_KEY": ""}), patch.dict(sys.modules, {"keyring": None}):
            self.assertEqual(self.run_cli(), 1)
        self.assertIn("MISTRAL_API_KEY", self.stderr.getvalue())
        self.pdf.unlink()
        self.assertEqual(self.run_cli(), 1)
        self.assertIn("does not exist", self.stderr.getvalue())
        self.assertFalse(self.out.exists())

    def test_sdk_failure_hides_details_and_cleans_up(self):
        self.client.ocr.process.side_effect = RuntimeError("secret body test-secret")
        self.assertEqual(self.run_cli(), 1)
        self.assertNotIn("test-secret", self.stderr.getvalue())
        self.assertIn("Mistral OCR failed", self.stderr.getvalue())
        self.client.files.delete.assert_called_once()
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.root.glob(".my paper.partial-*")), [])


class OriginalsTests(Base):
    """The PDF and the full markdown are kept in DIR/not_to_use/."""

    def kept(self):
        return self.out / "not_to_use" / "my paper.pdf"

    def test_pdf_given_inside_not_to_use_uses_its_dir(self):
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.pdf = self.kept()
        self.client.reset_mock()
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertIn(f"Already converted: {self.out}", self.stdout.getvalue())
        self.client.files.upload.assert_not_called()
        self.assertFalse((self.out / "not_to_use" / "my paper").exists())

    def test_force_from_not_to_use_carries_the_pdf_over(self):
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.pdf = self.kept()
        self.assertEqual(self.run_cli("--force"), 0, self.stderr.getvalue())
        self.assertEqual(self.client.files.upload.call_count, 2)
        self.assertEqual(self.kept().read_bytes(), b"%PDF-1.7 fake")
        backups = list(self.root.glob("my paper.bak.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(list(backups[0].rglob("*.pdf")), [])
        self.assertEqual(list(self.root.rglob("*.ocr-*.json")), [])  # the paid copy is cleared
        moved = [line for line in self.stdout.getvalue().splitlines() if "Moved:" in line]
        self.assertEqual(len(moved), 1)
        self.assertIn(backups[0].name, moved[0])  # taken out of the backup of the old DIR

    def test_move_to_another_drive_copies(self):
        src, dst = self.root / "a.pdf", self.root / "b.pdf"
        src.write_bytes(b"x")
        patch.object(self.module, "rename", Mock(side_effect=OSError(self.module.errno.EXDEV, "cross-device"))).start()
        self.module.move(src, dst)
        self.assertFalse(src.exists())
        self.assertEqual(dst.read_bytes(), b"x")

    def test_move_never_overwrites(self):
        src, dst = self.root / "a.pdf", self.root / "b.pdf"
        src.write_bytes(b"x")
        dst.write_bytes(b"y")
        with self.assertRaises(FileExistsError):
            self.module.move(src, dst)
        self.assertEqual(dst.read_bytes(), b"y")
        self.assertTrue(src.exists())


class TidyTests(Base):
    """A re-run on a paper converted before not_to_use/ moves its files there, for free."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.run_cli("--no-rename"), 0, self.stderr.getvalue())
        self.kept = self.out / "not_to_use"
        self.client.reset_mock()

    def old_layout(self):
        """Put the PDF back next to DIR and the full markdown back at DIR's root."""
        (self.kept / "my paper.pdf").rename(self.pdf)
        full = self.kept / "my paper.md"
        text = full.read_text(encoding="utf-8").replace("](../assets/", "](assets/")
        (self.out / "my paper.md").write_text(text, encoding="utf-8")
        full.unlink()
        self.kept.rmdir()

    def assert_free(self):
        self.client.models.list.assert_not_called()
        self.client.files.upload.assert_not_called()
        self.client.ocr.process.assert_not_called()

    def test_old_layout_is_tidied(self):
        self.old_layout()
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assert_free()
        self.assertFalse(self.pdf.exists())
        self.assertFalse((self.out / "my paper.md").exists())
        self.assertEqual((self.kept / "my paper.pdf").read_bytes(), b"%PDF-1.7 fake")
        full = self.read("not_to_use/my paper.md")
        self.assertIn("](../assets/", full)
        self.assertNotIn("](assets/", full)
        out = self.stdout.getvalue()
        self.assertIn(f"Already converted: {self.out}", out)
        self.assertIn("Fixed links:", out)
        self.assertNotIn("Nothing to do", out)
        # Tidy now: the next run has nothing left to do.
        self.pdf = self.kept / "my paper.pdf"
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertIn("Nothing to do", self.stdout.getvalue())

    def test_hand_moved_markdown_gets_its_links_fixed(self):
        full = self.kept / "my paper.md"
        full.write_text(full.read_text(encoding="utf-8").replace("](../assets/", "](assets/"),
                        encoding="utf-8")
        self.pdf = self.kept / "my paper.pdf"
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertNotIn("](assets/", self.read("not_to_use/my paper.md"))

    def test_existing_target_is_never_replaced(self):
        self.old_layout()
        self.kept.mkdir()
        (self.kept / "my paper.pdf").write_bytes(b"other")
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertEqual((self.kept / "my paper.pdf").read_bytes(), b"other")
        self.assertTrue(self.pdf.exists())
        self.assertIn("already exists", self.stderr.getvalue() + self.stdout.getvalue())
        self.assertTrue((self.kept / "my paper.md").exists())  # the markdown still moves

    def test_no_lite_keeps_the_markdown_at_the_root(self):
        self.old_layout()
        (self.out / "my paper.lite.md").unlink()
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertTrue((self.out / "my paper.md").exists())
        self.assertIn("](assets/", self.read("my paper.md"))
        self.assertTrue((self.kept / "my paper.pdf").exists())

    def test_dry_run_changes_nothing(self):
        self.old_layout()
        before = sorted(p.relative_to(self.root) for p in self.root.rglob("*"))
        self.assertEqual(self.run_cli("--dry-run"), 0, self.stderr.getvalue())
        self.assertEqual(sorted(p.relative_to(self.root) for p in self.root.rglob("*")), before)
        out = self.stdout.getvalue()
        self.assertIn(f"Would move: {self.pdf} -> {self.kept / 'my paper.pdf'}", out)
        self.assertIn(f"Would move: {self.out / 'my paper.md'} -> {self.kept / 'my paper.md'}", out)
        self.assertIn("Would fix links:", out)
        self.assert_free()

    def test_batch_counts_tidied_papers_as_already_done(self):
        self.old_layout()
        other = self.root / "other.pdf"
        other.write_bytes(b"%PDF-1.7 fake")
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
            code = self.module.main([str(self.pdf), str(other), "--no-color", "--no-resolve", "--no-rename"])
        self.assertEqual(code, 0, self.stderr.getvalue())
        self.assertIn("1 converted, 1 already done", self.stdout.getvalue())
        self.assertIn("already done: tidied", self.stdout.getvalue())


BIB = "@article{Author_2020, title={One}, doi={%s}}"


class CrossrefTests(Base):
    def setUp(self):
        super().setUp()
        self.calls = []
        patch.object(self.module.time, "sleep").start()
        doc = sample_doc()
        doc["pages"][1]["markdown"] = doc["pages"][1]["markdown"].replace(
            "J. Phys. 1 (2020) 1.", "J. Phys. 1 (2020) 1, doi:10.1000/ONE.").replace(
            "continued line.", "continued line. Phys. Rev. 12 (2019) 345.")
        self.client.ocr.process.return_value = SimpleNamespace(model_dump_json=lambda **kw: json.dumps(doc))

    def fake_http(self, responses):
        def http_get(url, accept):
            self.calls.append(url)
            for needle, answer in responses:
                if needle in url:
                    if isinstance(answer, Exception):
                        raise answer
                    return answer
            raise self.module.urllib.error.HTTPError(url, 404, "nf", {}, None)
        patch.object(self.module, "http_get", http_get).start()

    def search(self, doi, title, year=2019, volume="12", page="345-350", family="Author"):
        return json.dumps({"message": {"items": [
            {"DOI": "10.1000/DECOY", "title": [title], "issued": {"date-parts": [[1990]]}},
            {"DOI": doi, "title": [title], "issued": {"date-parts": [[year]]}, "volume": volume,
             "page": page, "author": [{"family": family}]}]}})

    def test_resolves_by_doi_and_search(self):
        self.fake_http([
            ("10.1000/ONE/transform", BIB % "10.1000/ONE"),
            ("10.1000/TWO/transform", BIB % "10.1000/TWO"),
            ("query.bibliographic=B.", self.search("10.1000/TWO", "Title two continued")),
            ("query.bibliographic=C.", self.search("10.1000/X", "Something unrelated entirely")),
        ])
        self.assertEqual(self.run_cli(resolve=True), 0, self.stderr.getvalue())
        bib = self.read("assets/references.bib")
        self.assertIn("@article{Author_2020,", bib)
        self.assertIn("@article{Author_2020a,", bib)  # duplicate key made unique
        self.assertIn("% [3] UNRESOLVED\n@misc{ref3,", bib)
        self.assertIn("1 of 3 references not resolved", self.stdout.getvalue())
        self.assertIn("2/3 resolved", self.stdout.getvalue())
        refs = self.read("assets/references.md")
        self.assertIn("[doi:10.1000/TWO](https://doi.org/10.1000/TWO)", refs)
        self.assertEqual(refs.count("doi.org/10.1000/ONE"), 0)  # DOI already in the text
        self.assertTrue(all(c.startswith("https://api.crossref.org/works") for c in self.calls))

    def test_title_only_match_is_rejected(self):
        self.fake_http([("query.bibliographic=B.", self.search("10.1000/TWO", "Title two continued",
                                                              year=1990, volume="9", page="1", family="Zed"))])
        self.assertEqual(self.run_cli(resolve=True), 0, self.stderr.getvalue())
        self.assertIn("% [2] UNRESOLVED", self.read("assets/references.bib"))

    def test_network_down_stops_lookups(self):
        self.fake_http([("", self.module.urllib.error.URLError("offline"))])
        self.assertEqual(self.run_cli(resolve=True), 0, self.stderr.getvalue())
        self.assertEqual(len(self.calls), 1)
        self.assertIn("unreachable", self.stdout.getvalue())
        self.assertEqual(self.read("assets/references.bib").count("@misc{"), 3)

    def test_no_resolve_and_dry_run_make_no_calls(self):
        self.fake_http([])
        self.assertEqual(self.run_cli("--dry-run", resolve=True), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.run_cli(), 0)
        self.assertEqual(self.calls, [])
        self.assertFalse((self.out / "assets/references.bib").exists())
        self.assertIn("skipped (--no-resolve)", self.stdout.getvalue())

    def test_raw_entry_is_valid_bibtex(self):
        self.assertEqual(self.module.raw_entry(7, "A {weird} \\ text"),
                         "@misc{ref7,\n  note = {A weird  text}\n}")


class PaperNameTests(Base):
    def test_stem_cleaning(self):
        stem = self.module.paper_stem
        self.assertEqual(stem('Track-structure (TS) codes, revisited: H₂O "radiolysis" in Monte Carlo', 2021),
                         "2021_Track-structure_TS_codes_revisited_H2O")
        self.assertEqual(stem("Geant4-DNA: new physics models", 2018, "Incerti"),
                         "2018_Incerti_Geant4-DNA_physics_models")
        self.assertEqual(stem("Radiolyse de l'eau : étude <i>in situ</i>", 2020, "Le Caër"),
                         "2020_LeCaer_Radiolyse_eau_etude_situ")
        self.assertEqual(stem(r"Yields of $\mathrm{H}_2\mathrm{O}_2$ — a **review**", 2019),
                         "2019_Yields_H2O2_review")
        self.assertEqual(stem('A/B? x* <b>y</b> | "z" snake_case &amp; more.', 2000, keywords=12),
                         "2000_B_x_y_z_snake_case_more")
        self.assertEqual(stem("The of and", 2001), "2001_The_of_and")  # only filler words: keep them

    def test_keywords_max(self):
        title = "Monte Carlo simulation of the impact on free radical yields under ultra-high dose rate"
        self.assertEqual(self.module.paper_stem(title, 2026, "Dupont"),
                         "2026_Dupont_Monte_Carlo_simulation_impact_free")
        self.assertEqual(self.module.paper_stem(title, 2026, "Dupont", keywords=2), "2026_Dupont_Monte_Carlo")

    def test_stem_cap_on_word_boundary(self):
        stem = self.module.paper_stem("radiolysis " * 30, 2021, keywords=12)
        self.assertLessEqual(len(stem), 60)
        self.assertTrue(stem.endswith("_radiolysis"), stem)
        self.assertEqual(len(self.module.paper_stem("x" * 200, 2021)), 60)

    def test_ocr_author(self):
        author = self.module.ocr_author
        self.assertEqual(author("\nJane A. Dupont ${ }^{a, *}$, Paul Martin ${ }^{b}$\n"), "Dupont")
        self.assertEqual(author("Marie Curie<sup>1</sup> and Pierre Curie<sup>2</sup>"), "Curie")
        self.assertEqual(author("J.-P. Van Damme*, A. Smith"), "Damme")
        self.assertIsNone(author("Published 2021."))
        self.assertIsNone(author("## Abstract"))
        self.assertIsNone(author("We study the radiolysis of water at high dose rates."))
        self.assertIsNone(author("J. Smith."))

    def doc(self, markdown, **extra):
        return {"pages": [page(0, markdown, **extra), page(1, "Body. 1999 is a later year.")]}

    def test_identity_from_own_doi(self):
        calls = []

        def http_get(url, accept):
            calls.append(url)
            return json.dumps({"message": {"title": ["The <i>real</i> title of this paper"],
                                           "issued": {"date-parts": [[2017, 5]]}}})
        patch.object(self.module, "http_get", http_get).start()
        doc = self.doc("# Journal of Things\n\nThe real title of this paper\n\nReceived 2016.",
                       header="https://doi.org/10.1016/j.x.2017.01.002")
        self.assertEqual(self.module.paper_identity(doc), ("The real title of this paper", 2017, None))
        self.assertEqual(calls, ["https://api.crossref.org/works/10.1016/j.x.2017.01.002"])
        calls.clear()
        self.assertEqual(self.module.paper_identity(doc, online=False), ("Journal of Things", 2016, None))
        self.assertEqual(calls, [])

    def test_cited_doi_falls_back_to_ocr(self):
        patch.object(self.module, "http_get", lambda url, accept: json.dumps(
            {"message": {"title": ["Something else entirely different"], "issued": {"date-parts": [[1990]]}}})).start()
        doc = self.doc("## Abstract\n\n# Water radiolysis at high dose rate\n\nPublished 2022, "
                       "see doi:10.1000/CITED.\n\n## References\n\n[1] 2005 paper, doi:10.1000/LATER")
        self.assertEqual(self.module.paper_identity(doc), ("Water radiolysis at high dose rate", 2022, None))

    def test_network_error_falls_back(self):
        patch.object(self.module, "http_get", Mock(side_effect=self.module.urllib.error.URLError("x"))).start()
        doc = self.doc("# Water radiolysis models\n\ndoi:10.1000/OWN (2015)")
        self.assertEqual(self.module.paper_identity(doc), ("Water radiolysis models", 2015, None))

    def test_author_from_crossref_or_page(self):
        reply = {"message": {"title": ["The real title of this paper"], "issued": {"date-parts": [[2017]]},
                             "author": [{"given": "B", "family": "Second", "sequence": "additional"},
                                        {"given": "A", "family": "Crossréf", "sequence": "first"}]}}
        patch.object(self.module, "http_get", lambda url, accept: json.dumps(reply)).start()
        doc = self.doc("# The real title of this paper\n\nAnna Page, Bob Other\n\nReceived 2016.",
                       header="doi:10.1016/j.x.2017.01.002")
        self.assertEqual(self.module.paper_identity(doc), ("The real title of this paper", 2017, "Crossréf"))
        del reply["message"]["author"]
        self.assertEqual(self.module.paper_identity(doc)[2], "Page")
        self.assertEqual(self.module.paper_identity(doc, online=False),
                         ("The real title of this paper", 2016, "Page"))

    def test_missing_title_or_year(self):
        self.assertIsNone(self.module.paper_identity(self.doc("# Water radiolysis models\n\nNo year here.")))
        self.assertIsNone(self.module.paper_identity(self.doc("Plain text from 2015, no heading.")))
        self.assertIsNone(self.module.paper_identity(sample_doc()))


NEW = "2021_Water_radiolysis_high_dose_rate"


class RenameTests(Base):
    def setUp(self):
        super().setUp()
        doc = sample_doc()
        doc["pages"][0]["markdown"] = doc["pages"][0]["markdown"].replace(
            "# A Paper", "# Water radiolysis: at high dose rate\n\nPublished 2021.")
        self.client.ocr.process.return_value = SimpleNamespace(model_dump_json=lambda **kw: json.dumps(doc))
        self.new_out = self.root / NEW
        self.new_pdf = self.new_out / "not_to_use" / f"{NEW}.pdf"

    def test_default_renames_pdf_folder_and_markdown(self):
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertFalse(self.pdf.exists())
        self.assertEqual(self.new_pdf.read_bytes(), b"%PDF-1.7 fake")
        self.assertFalse(self.out.exists())
        self.assertTrue((self.new_out / "not_to_use" / f"{NEW}.md").exists())
        self.assertTrue((self.new_out / f"{NEW}.lite.md").exists())
        self.assertFalse((self.root / f"{NEW}.pdf").exists())
        self.assertIn(f"{NEW}.pdf", (self.new_out / "assets/references.md").read_text(encoding="utf-8"))
        self.assertIn(f"Moved: {self.pdf} -> {self.new_pdf}", self.stdout.getvalue())

    def test_output_is_a_parent_folder_that_follows_the_rename(self):
        target = self.root / "notes" / "papers"  # created on demand
        self.assertEqual(self.run_cli("-o", str(target)), 0, self.stderr.getvalue())
        self.assertTrue((target / NEW / "not_to_use" / f"{NEW}.md").exists())
        self.assertEqual((target / NEW / "not_to_use" / f"{NEW}.pdf").read_bytes(), b"%PDF-1.7 fake")
        self.assertFalse(self.pdf.exists())  # -o too: the PDF leaves its folder
        self.assertFalse(self.new_out.exists())
        self.assertFalse((target / "my paper").exists())
        self.assertIn(f"Created folder: {target}", self.stdout.getvalue())

    def test_no_rename_keeps_names(self):
        self.assertEqual(self.run_cli("--no-rename"), 0, self.stderr.getvalue())
        self.assertFalse(self.pdf.exists())
        self.assertTrue((self.out / "not_to_use/my paper.pdf").exists())
        self.assertTrue((self.out / "not_to_use/my paper.md").exists())
        self.assertFalse(self.new_out.exists())
        self.assertNotIn("Renamed", self.stdout.getvalue())

    def test_root_pdf_with_the_new_name_is_left_alone(self):
        other = self.root / f"{NEW}.pdf"
        other.write_bytes(b"other")
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertEqual(other.read_bytes(), b"other")
        self.assertEqual(self.new_pdf.read_bytes(), b"%PDF-1.7 fake")

    def test_existing_new_folder_needs_force(self):
        self.new_out.mkdir()
        (self.new_out / "keep.txt").write_text("old", encoding="utf-8")
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertTrue((self.out / "not_to_use/my paper.pdf").exists())
        self.assertTrue((self.out / "not_to_use/my paper.md").exists())
        self.assertEqual((self.new_out / "keep.txt").read_text(encoding="utf-8"), "old")
        self.assertIn("pass --force", self.stdout.getvalue())

    def test_missing_title_keeps_names(self):
        self.client.ocr.process.return_value = SimpleNamespace(model_dump_json=lambda **kw: json.dumps(sample_doc()))
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertTrue((self.out / "not_to_use/my paper.md").exists())
        self.assertIn("Title or year not found", self.stdout.getvalue())

    def test_pdf_move_failure_is_a_warning(self):
        original = Path.rename
        patch.object(self.module.time, "sleep").start()

        def rename(path, target):
            if Path(path).suffix == ".pdf":
                raise PermissionError("in use")  # e.g. the PDF is open in a viewer on Windows
            return original(path, target)
        patch.object(self.module.Path, "rename", rename).start()
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertTrue(self.pdf.exists())
        self.assertTrue((self.new_out / "not_to_use" / f"{NEW}.md").exists())
        self.assertIn(f"Could not move my paper.pdf to {self.new_pdf}", self.stdout.getvalue())
        self.assertIn("Converted my paper.pdf", self.stdout.getvalue())

    def test_dry_run(self):
        self.assertEqual(self.run_cli("--dry-run"), 0)
        self.assertIn("Would move my paper.pdf to", self.stdout.getvalue())
        self.assertIn("and rename it", self.stdout.getvalue())
        self.assertTrue(self.pdf.exists())
        out = self.run_and_get("--dry-run", "--no-rename")
        self.assertNotIn("rename it", out)
        self.assertIn(f"Would move: {self.pdf} -> {self.out / 'not_to_use' / 'my paper.pdf'}", out)

    def run_and_get(self, *args):
        self.run_cli(*args)
        return self.stdout.getvalue()

    def test_from_json_renames_and_backs_up_old_folder(self):
        self.assertEqual(self.run_cli("--no-rename"), 0, self.stderr.getvalue())
        self.client.reset_mock()
        out = self.run_and_get("--from-json", "--dry-run")
        kept = self.out / "not_to_use" / "my paper.pdf"
        self.assertIn(f"Would move: {kept} (from the backup) -> {self.new_pdf}", out)
        self.assertIn(f"Would write: {self.new_out / (NEW + '.lite.md')}", out)
        self.assertIn("Would refuse:", out)
        self.assertEqual(self.run_cli("--from-json", "--force"), 0, self.stderr.getvalue())
        self.client.files.upload.assert_not_called()
        self.assertTrue((self.new_out / "assets/ocr.json").exists())
        self.assertEqual(self.new_pdf.read_bytes(), b"%PDF-1.7 fake")
        self.assertFalse(self.out.exists())
        backups = list(self.root.glob("my paper.bak.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(list(backups[0].rglob("*.pdf")), [])  # the PDF left the backup


    # A second run on the same paper

    def snapshot(self):
        return sorted((str(p.relative_to(self.root)), p.stat().st_mtime_ns) for p in self.root.rglob("*"))

    def test_second_run_does_nothing(self):
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertIn(f"Name: {NEW}", self.stdout.getvalue())
        before = self.snapshot()
        self.client.reset_mock()
        self.pdf = self.new_pdf  # the PDF now has its new name
        self.assertEqual(self.run_cli(), 0, self.stderr.getvalue())
        self.assertIn(f"Already converted: {self.new_out}", self.stdout.getvalue())
        self.client.models.list.assert_not_called()
        self.client.files.upload.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_name_line_when_unchanged_and_in_dry_run(self):
        self.assertEqual(self.run_cli("--no-rename"), 0, self.stderr.getvalue())
        self.assertIn("Name: my paper (unchanged)", self.stdout.getvalue())
        self.assertEqual(self.run_cli("--from-json", "--dry-run"), 0, self.stderr.getvalue())
        self.assertIn(f"Would name: {NEW}", self.stdout.getvalue())


class ReferenceParsingTests(Base):
    def test_numbered_styles(self):
        for lines in (["1. Smith J. Title. 2020.", "2. Doe A. Other. 2021."],
                      ["- [1] Smith J.", "- [2] Doe A."],
                      ["1 Smith J., Phys. Rev.", "2 Doe A., Nature"]):
            entries, numbered = self.module.parse_references(lines)
            self.assertTrue(numbered, lines)
            self.assertEqual([n for n, _ in entries], [1, 2])

    def test_unnumbered_entries_are_not_linked(self):
        entries, numbered = self.module.parse_references(
            ["Smith, J. (2020). Title.", "", "Doe, A. (2021). Other."])
        self.assertFalse(numbered)
        self.assertEqual(len(entries), 2)

    def test_reference_blocks_fallback(self):
        doc = {"pages": [page(0, "Text cites [1].\n\n[1] A. Author, 2020.", blocks=[
            {"type": "references", "content": "[1] A. Author, 2020."}])]}
        conv = self.module.convert(doc, self.module.UI(color=False))
        self.assertEqual(conv.references, [(1, "A. Author, 2020.")])
        self.assertIn("[[1](assets/references.md#ref-1)]", conv.markdown)
        self.assertNotIn("A. Author", conv.markdown)


class PreflightTests(Base):
    """Nothing billed is called unless every check passes; a paid response is never lost."""

    def assert_not_billed(self):
        self.client.files.upload.assert_not_called()
        self.client.ocr.process.assert_not_called()

    def test_rejected_key_fails_before_upload(self):
        err = Exception("Body: {\"detail\":\"Invalid API Key\"}")
        err.status_code = 401
        self.client.models.list.side_effect = err
        self.assertEqual(self.run_cli(), 1)
        self.assert_not_billed()
        self.assertIn("rejected the API key", self.stderr.getvalue() + self.stdout.getvalue())

    def test_not_a_pdf_or_empty_fails_before_upload(self):
        self.pdf.write_bytes(b"<html>login page</html>")
        self.assertEqual(self.run_cli(), 1)
        self.pdf.write_bytes(b"")
        self.assertEqual(self.run_cli(), 1)
        self.assert_not_billed()
        self.client.models.list.assert_not_called()

    def test_oversized_pdf_fails_before_upload(self):
        patch.object(self.module, "PDF_MAX_BYTES", 4).start()
        self.assertEqual(self.run_cli(), 1)
        self.assert_not_billed()
        self.assertIn("Mistral accepts at most", self.stderr.getvalue() + self.stdout.getvalue())

    def test_unwritable_output_fails_before_upload(self):
        original = Path.write_bytes

        def write_bytes(path, data):
            if ".mistral-ocr-probe-" in str(path):
                raise PermissionError(13, "Access is denied")
            return original(path, data)
        patch.object(self.module.Path, "write_bytes", write_bytes).start()
        self.assertEqual(self.run_cli(), 1)
        self.assert_not_billed()
        self.assertIn("Cannot write the output", self.stderr.getvalue() + self.stdout.getvalue())
        self.assertEqual(list(self.root.glob(".mistral-ocr-probe-*")), [])

    def test_probe_is_removed_and_cache_cleared_on_success(self):
        self.assertEqual(self.run_cli("--no-rename"), 0, self.stderr.getvalue())
        self.assertEqual(list(self.root.glob(".mistral-ocr-probe-*")), [])
        self.assertEqual(list(self.root.glob("*.ocr-*.json")), [])
        self.assertTrue((self.out / "assets/ocr.json").exists())

    def test_failure_after_ocr_keeps_response_and_recovers(self):
        patch.object(self.module, "write_tree", Mock(side_effect=OSError("disk full"))).start()
        self.assertEqual(self.run_cli("--no-rename"), 1)
        caches = list(self.root.glob("my paper.ocr-*.json"))
        self.assertEqual(len(caches), 1)
        output = self.stdout.getvalue() + self.stderr.getvalue()
        self.assertIn("--from-json", output)
        self.assertIn(str(caches[0]), output)
        patch.stopall()
        self.setUp()  # fresh module, real write_tree, same files on disk
        self.client.reset_mock()
        self.assertEqual(self.run_cli("--no-rename", "--from-json", str(caches[0])), 0, self.stderr.getvalue())
        self.assert_not_billed()
        self.assertTrue((self.out / "not_to_use/my paper.md").exists())

    def test_unexpected_bug_after_ocr_keeps_response(self):
        patch.object(self.module, "convert", Mock(side_effect=KeyError("pages"))).start()
        self.assertEqual(self.run_cli(), 1)
        self.assertEqual(len(list(self.root.glob("my paper.ocr-*.json"))), 1)
        self.assertIn("Unexpected error: KeyError", self.stderr.getvalue() + self.stdout.getvalue())

    def test_bad_keywords_value(self):
        self.assertEqual(self.run_cli("--keywords", "0"), 1)
        self.client.models.list.assert_not_called()

    def test_long_path(self):
        long_path = self.module.long_path
        self.assertEqual(long_path(Path("/a/b"), windows=False), Path("/a/b"))
        if os.name == "nt":
            self.assertTrue(str(long_path(Path("C:/x/y"))).startswith(r"\\?\C:\x"))
            self.assertEqual(str(long_path(Path(r"\\server\share\f"))), r"\\?\UNC\server\share\f")
            deep = self.root / ("d" * 120) / ("e" * 120) / ("f" * 60 + ".md")
            target = long_path(deep)
            self.addCleanup(shutil.rmtree, long_path(self.root / ("d" * 120)), True)  # before the temp dir
            target.parent.mkdir(parents=True)
            target.write_text("ok", encoding="utf-8")  # > 260 characters
            self.assertEqual(target.read_text(encoding="utf-8"), "ok")


class BatchTests(Base):
    def setUp(self):
        super().setUp()
        self.second = self.root / "other.pdf"
        self.second.write_bytes(b"%PDF-1.7 other")

    def run_many(self, *args):
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
            return self.module.main([*map(str, args), "--no-color", "--no-resolve"])

    def output(self):
        return self.stdout.getvalue() + self.stderr.getvalue()

    def test_two_files_one_key_check(self):
        self.assertEqual(self.run_many(self.pdf, self.second), 0, self.output())
        self.assertTrue((self.out / "not_to_use/my paper.md").exists())
        self.assertTrue((self.root / "other" / "other.lite.md").exists())
        self.assertEqual(self.client.files.upload.call_count, 2)
        self.client.models.list.assert_called_once()
        out = self.stdout.getvalue()
        self.assertIn("[1/2] my paper.pdf", out)
        self.assertIn("[2/2] other.pdf", out)
        self.assertIn("Batch: 2 converted, 0 failed", out)

    def test_single_pdf_has_no_batch_output(self):
        self.assertEqual(self.run_many(self.pdf), 0, self.output())
        self.assertNotIn("[1/1]", self.stdout.getvalue())
        self.assertNotIn("Batch:", self.stdout.getvalue())

    def test_glob_and_folder_inputs_without_duplicates(self):
        (self.root / "notes.txt").write_text("not a pdf", encoding="utf-8")
        self.assertEqual(self.run_many(self.root / "*.pdf", self.root, self.pdf, "--dry-run"), 0, self.output())
        self.assertEqual(self.stdout.getvalue().count("Would upload"), 2)
        self.assertIn("[2/2] other.pdf", self.stdout.getvalue())
        self.assertNotIn("notes.txt", self.output())
        self.assertFalse(self.out.exists())

    def test_folder_lists_only_its_own_pdfs(self):
        sub = self.root / "sub"
        sub.mkdir()
        (sub / "deep.pdf").write_bytes(b"%PDF-1.7 deep")
        pdfs, failures = self.module.expand_inputs([str(self.root)])
        self.assertEqual([p.name for p in pdfs], ["my paper.pdf", "other.pdf"])
        self.assertEqual(failures, [])

    def test_folder_of_converted_papers_suggests_a_pattern(self):
        papers = self.root / "papers"
        (papers / "a" / "not_to_use").mkdir(parents=True)
        (papers / "a" / "not_to_use" / "a.pdf").write_bytes(b"%PDF-1.7 a")
        pdfs, failures = self.module.expand_inputs([str(papers)])
        self.assertEqual(pdfs, [])
        self.assertIn(str(papers / "*" / "not_to_use" / "*.pdf"), failures[0][1])
        pattern = str(papers / "*" / "not_to_use" / "*.pdf")
        self.assertEqual([p.name for p in self.module.expand_inputs([pattern])[0]], ["a.pdf"])

    def test_help_shows_the_docstring(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), self.assertRaises(SystemExit):
            self.module.main(["--help"])
        text = stdout.getvalue()
        for words in ("not_to_use/<stem>.pdf", "MISTRAL_API_KEY", "Nothing is billed",
                      "A second run", "*/not_to_use/*.pdf"):
            self.assertIn(words, text)
        self.assertNotIn("Usage: mistral-ocr", text)

    def test_failure_is_skipped_and_batch_continues(self):
        self.pdf.write_bytes(b"<html>login page</html>")
        self.assertEqual(self.run_many(self.pdf, self.root / "nothing-*.pdf", self.second), 1)
        self.assertTrue((self.root / "other" / "not_to_use" / "other.md").exists())
        self.assertFalse(self.out.exists())
        out = self.stdout.getvalue()
        self.assertIn("Batch: 1 converted, 2 failed", out)
        self.assertIn("No PDF matches", out)
        self.assertIn("no %PDF header", out)

    def test_already_converted_counts_as_done(self):
        self.assertEqual(self.run_many(self.pdf), 0, self.output())
        self.client.reset_mock()
        self.assertEqual(self.run_many(self.pdf, self.second), 0, self.output())
        self.assertEqual(self.client.files.upload.call_count, 1)
        self.assertIn("Batch: 1 converted, 1 already done, 0 failed", self.stdout.getvalue())

    def test_rejected_key_is_checked_once(self):
        err = Exception("bad key")
        err.status_code = 401
        self.client.models.list.side_effect = err
        self.assertEqual(self.run_many(self.pdf, self.second), 1)
        self.client.models.list.assert_called_once()
        self.client.files.upload.assert_not_called()
        self.assertIn("Batch: 0 converted, 2 failed", self.stdout.getvalue())

    def test_output_parent_for_two_pdfs(self):
        target = self.root / "notes"
        self.assertEqual(self.run_many(self.pdf, self.second, "-o", target), 0, self.output())
        self.assertTrue((target / "my paper" / "not_to_use" / "my paper.pdf").exists())
        self.assertTrue((target / "other" / "not_to_use" / "other.pdf").exists())
        self.assertEqual(list(self.root.glob("*.pdf")), [])

    def test_from_json_path_needs_one_pdf(self):
        self.assertEqual(self.run_many(self.pdf, self.second, "--from-json", self.root / "x.json"), 2)
        self.assertIn("single PDF", self.stderr.getvalue())
        self.client.files.upload.assert_not_called()

    def test_interrupt_stops_the_batch(self):
        self.client.ocr.process.side_effect = KeyboardInterrupt
        self.assertEqual(self.run_many(self.pdf, self.second), 130)
        self.assertEqual(self.client.files.upload.call_count, 1)
        self.assertIn("Batch stopped: 1 PDF(s) not converted", self.stderr.getvalue())


class RetryTests(Base):
    def test_crossref_429_waits_and_retries(self):
        err = self.module.urllib.error.HTTPError("u", 429, "Too Many", {"Retry-After": "3"}, None)
        ok = Mock()
        ok.__enter__ = Mock(return_value=Mock(read=Mock(return_value=b"done")))
        ok.__exit__ = Mock(return_value=False)
        urlopen = patch.object(self.module.urllib.request, "urlopen", Mock(side_effect=[err, ok])).start()
        sleep = patch.object(self.module.time, "sleep").start()
        self.assertEqual(self.module.http_get("http://x", "text/plain"), "done")
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(3.0)

    def test_crossref_404_is_not_retried(self):
        err = self.module.urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        patch.object(self.module.urllib.request, "urlopen", Mock(side_effect=err)).start()
        with self.assertRaises(self.module.urllib.error.HTTPError):
            self.module.http_get("http://x", "text/plain")

    def test_locked_folder_rename_is_retried(self):
        patch.object(self.module.os, "name", "nt").start()
        sleep = patch.object(self.module.time, "sleep").start()
        src = Mock()
        src.rename.side_effect = [PermissionError(5, "Access is denied"), None]
        self.module.rename(src, "dst")
        self.assertEqual(src.rename.call_count, 2)
        sleep.assert_called_once()
        src.rename.side_effect = PermissionError(5, "Access is denied")
        with self.assertRaises(PermissionError):
            self.module.rename(src, "dst", tries=3)


class UploadErrorTests(Base):
    def test_messages_use_status_not_body(self):
        err = Exception("Body: secret-ish detail")
        err.status_code = 401
        self.assertIn("rejected the API key", self.module.api_error(err))
        err.status_code = 503
        self.assertEqual(self.module.api_error(err), "Upload to Mistral failed (HTTP 503).")
        self.assertIn("connectivity", self.module.api_error(Exception("offline")))
        self.assertNotIn("secret", self.module.api_error(err))


if __name__ == "__main__":
    unittest.main()
