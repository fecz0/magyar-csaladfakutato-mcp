"""Regression tests for source provenance, matching and partial failures."""

from pathlib import Path
import tempfile
import unittest

from gazetteer import Gazetteer, parse_sebok


def sebok_row(columns):
    return "<tr>" + "".join(f"<td class='szurke'>{field}</td>" for field in columns) + "</tr>"


class GazetteerTests(unittest.TestCase):
    def test_reverse_lookup_preserves_both_sources_and_the_requested_year(self):
        result = Gazetteer().search(" oborín ", year=1898)
        ksh, sebok = result["results"]
        self.assertEqual((ksh["name"], ksh["edition_year"], ksh["pdf_page"]), ("Abara", 1913, 164))
        self.assertTrue(ksh["source_url"].endswith("#page=164"))
        self.assertEqual((sebok["modern_name"], sebok["country_code"]), ("Oborín", "SK"))
        self.assertIn("1913", result["year_note"])

    def test_exact_name_ranks_ahead_of_a_distinct_partial_match(self):
        rows = Gazetteer().search("kolozsvar")["results"]
        self.assertEqual([row["name"] for row in rows], ["Kolozsvár", "Kolozsvár", "Kiskolozsvár"])
        self.assertEqual(Gazetteer().search("Cluj Napoca")["results"][0]["name"], "Kolozsvár")

    def test_ocr_preserves_page_breaks_and_marks_mentions_as_unchecked(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ksh.txt"
            path.write_text("Közútja Azonostanya felé.\f\fAzonostanya nk., Mintavármegye.\fAzonostanyai föld.\f", encoding="utf-8")
            result = Gazetteer(path).search("Azonostanya", limit=1)
        self.assertEqual(result["results"], [])
        self.assertEqual(result["sources"]["ksh"], "checked_sample_and_ocr")
        self.assertEqual(result["ocr_candidates"][0]["evidence"], "ocr_mention")
        self.assertTrue(result["ocr_candidates"][0]["source_url"].endswith("#page=3"))

    def test_live_result_and_partial_source_failures(self):
        markup = "<table>" + sebok_row([
            "Musterort", "(Muster, Beispiel)", "[RÉGI]", "Mintafalva",
            "Példafalva", "[MINTA]", "", "<a>[A]</a>",
        ]) + "</table>"
        result = Gazetteer(sebok_search=lambda name: parse_sebok(markup)).search(
            "Mintafalva", live_sebok=True)
        self.assertEqual(result["results"][0]["aliases"], ["Muster", "Beispiel", "Példafalva"])
        self.assertEqual(result["sources"]["sebok"], "live_and_sample")
        self.assertEqual(parse_sebok("<span>Nincs találat.</span>"), [])
        with self.assertRaises(ValueError):
            parse_sebok("<html>Unable to connect to database</html>")

        def unavailable(name):
            raise OSError("offline")

        with tempfile.TemporaryDirectory() as temp:
            result = Gazetteer(Path(temp) / "missing", unavailable).search("Abara", live_sebok=True)
        self.assertEqual(result["sources"], {
            "ksh": "ocr_unavailable_sample_used", "sebok": "live_unavailable_sample_used",
        })
        self.assertEqual(len(result["results"]), 2)
