"""Offline regression tests for the MNL MCP tools and stdio transport."""

import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import mnl_mcp as mcp


WORK = Path(__file__).resolve().parent.parent
FIXTURES = WORK / "tests" / "fixtures"
DB = "allami-anyakonyvek-kezirasfelismeressel"
QUERY = '"Minta Ádám" AND halotti AND Mintafalu'
P116 = "A116"
P163 = "B163"


class MNLTests(unittest.TestCase):
    def setUp(self):
        self.http = mcp.HTTP(FIXTURES)
        self.mnl = mcp.MNL(self.http.get)

    def test_search_request_and_results(self):
        url = mcp.search_url(DB, QUERY, 50)
        self.assertEqual(url, (FIXTURES / "search-url.txt").read_text().strip())
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(json.loads(base64.b64decode(params["term"][0])),
                         {"q": QUERY, "fq": {}, "sort": "score"})
        found = self.mnl.search(DB, QUERY, limit=2)
        self.assertEqual(found["total"], 15)
        self.assertEqual([hit["n"] for hit in found["results"]], [1, 2])
        self.assertEqual(found["results"][0]["page"], 251)
        self.assertIn("Település: Mintafalu", found["results"][0]["attributes"])
        self.assertNotIn("<em", found["results"][0]["title"])
        self.assertNotIn("?", found["results"][0]["url"])

    def test_search_filter_before_limit(self):
        found = self.mnl.search(DB, QUERY, limit=1, title_filter="MINTAFALU, HALOTTI")
        self.assertEqual(found["results"][0]["n"], 1)
        found = self.mnl.search(DB, QUERY, limit=1, title_filter="116. OLDAL")
        self.assertEqual(found["results"][0]["n"], 13)
        self.assertEqual(found["results"][0]["doc_id"], P116)
        self.assertEqual(found["total"], 15)
        self.assertEqual(self.mnl.search(DB, QUERY, title_filter="<em")["results"], [])

    def test_search_empty_and_unrecognizable(self):
        self.assertEqual(mcp.parse_search('<div class="resNum">0 oldal</div>', 2, None),
                         {"total": 0, "results": []})
        with self.assertRaises(ValueError):
            mcp.parse_search("<html>Másik oldal</html>", 2, None)
        with self.assertRaises(FileNotFoundError):
            self.mnl.search(DB, "offline próba")

    def test_page_best_and_alternative(self):
        page = self.mnl.page(P116.lower())
        self.assertTrue(page["title"].endswith("116. oldal"))
        self.assertTrue(page["image_url"].endswith(f"/{P116}.jpg"))
        self.assertGreater(len(page["lines"]), 10)
        self.assertFalse(any("Minta Ádám" in line for line in page["lines"]))
        filtered = self.mnl.page(P116, r"^minta\s+ádám$")
        self.assertEqual(len(filtered["lines"]), 1)
        self.assertIn("Minta Ádám", filtered["lines"][0])
        self.assertEqual(self.mnl.page(P116, "Zzzzz")["lines"], [])

    def test_second_page_accepts_url_and_multitoken_pattern(self):
        page = self.mnl.page(mcp.page_url(P163), r"1937\s+példa béla")
        self.assertTrue(page["title"].endswith("163. oldal"))
        self.assertEqual(len(page["lines"]), 1)
        self.assertIn("Példa Béla", page["lines"][0])

    def test_page_javascript_strings_and_relative_image(self):
        source = r"""const title = 'Árvíz &amp; d\'Árpád';
        const o = JSON.parse('{"12-40-7-8":{"9":"d\'Árpád"}}');
        <img src="/static/archive/A1.jpg">
        <img src="https://example.org/static/archive/A0.jpg">"""
        page = mcp.parse_page(source)
        self.assertEqual(page["title"], "Árvíz & d'Árpád")
        self.assertEqual(page["lines"], ["d'Árpád"])
        self.assertEqual(page["image_url"], mcp.BASE_URL + "/static/archive/A1.jpg")
        self.assertEqual(mcp.parse_page("const o = JSON.parse('[]');")["lines"], [])

    def test_page_matches_phrase_with_multiple_alternative_readings(self):
        source = """const o = JSON.parse('{
            "12-20-10-10":{"9":"Felsö","1":"Felső"},
            "12-40-10-10":{"9":"utcza","1":"utca"}
        }');"""
        self.assertEqual(mcp.htr_lines(source, re.compile("felső utca", re.I)),
                         ["Felső utca"])

    def test_many_alternative_readings_do_not_explode(self):
        # 20 words x 24 readings would be 24**20 combinations without a cap.
        words = {f"10-{column}-10-10": {str(score): f"w{column}r{score}" for score in range(24)}
                 for column in range(0, 400, 20)}
        source = "const o = JSON.parse('" + json.dumps(words) + "');"
        self.assertEqual(mcp.htr_lines(source, re.compile("nincs ilyen")), [])

    def test_combined_search_and_partial_failure(self):
        found = self.mnl.search_lines(DB, QUERY, "minta ádám", limit=1,
                                      title_filter="116. oldal")
        hit = found["results"][0]
        self.assertEqual(hit["doc_id"], P116)
        self.assertIn("Minta Ádám", hit["lines"][0])
        missing = self.mnl.search_lines(DB, QUERY, "néhai", limit=1)["results"][0]
        self.assertIn("error", missing)
        self.assertNotIn("lines", missing)

    def test_host_allowlist_before_io_and_on_redirect(self):
        calls = []
        server = mcp.MNL(lambda url: calls.append(url))
        for url in (
            "https://example.org/hwrview/db/ABCD/",
            "https://adatbazisokonline.mnl.gov.hu.example.org/hwrview/db/ABCD/",
            "https://adatbazisokonline.mnl.gov.hu@example.org/hwrview/db/ABCD/",
            "http://adatbazisokonline.mnl.gov.hu/hwrview/db/ABCD/",
            mcp.BASE_URL + r"/hwrview/db/ABCD/\@example.org",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                server.page(url)
            with self.assertRaises(ValueError):
                server.save(url)
        self.assertEqual(calls, [])
        request = Request(mcp.page_url(P116))
        redirect = mcp.MNLRedirectHandler()
        with self.assertRaises(ValueError):
            redirect.redirect_request(request, None, 302, "", {}, "https://example.org/")
        self.assertEqual(
            redirect.redirect_request(request, None, 302, "", {}, mcp.page_url(P163)).full_url,
            mcp.page_url(P163),
        )

    def test_save_preserves_existing_pair(self):
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            expected_image = b"offline image fixture"
            calls = []

            def get(url):
                calls.append(url)
                if url.endswith(".jpg"):
                    return expected_image
                return self.http.get(url)

            server = mcp.MNL(get, tmp)
            saved = server.save(mcp.page_url(P116), persons="XXXX-XXX", note="Tesztjegyzet.")
            self.assertEqual(saved["status"], "saved")
            jpg, md = Path(saved["jpg"]), Path(saved["md"])
            self.assertEqual(jpg.read_bytes(), expected_image)
            metadata = md.read_text(encoding="utf-8")
            self.assertIn("persons: [XXXX-XXX]", metadata)
            self.assertIn("Tesztjegyzet.", metadata)
            self.assertIn("transcription: htr-only", metadata)
            self.assertEqual(len(calls), 2)
            self.assertEqual(server.save(mcp.page_url(P116), note="másik")["status"], "exists")
            self.assertEqual(md.read_text(encoding="utf-8"), metadata)
            self.assertEqual(len(calls), 2)
            md.unlink()
            with self.assertRaises(FileExistsError):
                server.save(mcp.page_url(P116))
            self.assertEqual(jpg.read_bytes(), expected_image)

    def test_failed_image_download_leaves_no_files_and_can_retry(self):
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            server = mcp.MNL(self.http.get, tmp)
            with self.assertRaises(FileNotFoundError):
                server.save(mcp.page_url(P116))
            self.assertEqual(list(Path(tmp).rglob("*.jpg")), [])
            self.assertEqual(list(Path(tmp).rglob("*.md")), [])
            self.assertEqual(list(Path(tmp).rglob(".mnl-save-*")), [])

            def get(url):
                if url.endswith(".jpg"):
                    return b"offline image fixture"
                return self.http.get(url)

            self.assertEqual(mcp.MNL(get, tmp).save(mcp.page_url(P116))["status"], "saved")


class StdioTests(unittest.TestCase):
    def test_initialize_list_and_call(self):
        def message(method, params=None, request_id=None):
            data = {"jsonrpc": "2.0", "method": method}
            if params is not None:
                data["params"] = params
            if request_id is not None:
                data["id"] = request_id
            return json.dumps(data)

        batch = [
            message("initialize", {"protocolVersion": "future", "capabilities": {}, "clientInfo": {"name": "tests", "version": "1"}}, 1),
            message("notifications/initialized"),
            message("tools/list", request_id=2),
            message("tools/call", {"name": "mnl_search_lines", "arguments": {
                "db": DB, "query": QUERY, "pattern": "minta ádám",
                "limit": 1, "title_filter": "116. oldal",
            }}, 3),
            message("tools/call", {"name": "mnl_page", "arguments": {
                "url_or_id": P116, "pattern": "[",
            }}, 4),
            message("tools/call", {"name": "mnl_search", "arguments": {
                "db": DB, "query": QUERY, "limit": True,
            }}, 5),
            "{",
            message("initialize", {"protocolVersion": "2025-11-25"}, 6),
            message("tools/call", {"name": "place_search", "arguments": {
                "name": "Oborin", "year": 1900, "live_sebok": False,
            }}, 7),
        ]
        run = subprocess.run(
            [sys.executable, "-B", str(WORK / "mnl_mcp.py")], cwd=WORK,
            input="\n".join(batch) + "\n", encoding="utf-8",
            env={**os.environ, "MNL_FIXTURE_DIR": str(FIXTURES)},
            capture_output=True, timeout=15, check=True,
        )
        self.assertEqual(run.stderr, "")
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 2, 3, 4, 5, None, 6, 7])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(replies[6]["error"]["code"], -32600)
        tools = replies[1]["result"]["tools"]
        self.assertEqual({tool["name"] for tool in tools},
                         {"mnl_search", "mnl_page", "mnl_search_lines", "mnl_save", "place_search"})
        self.assertTrue(all(tool["inputSchema"]["type"] == "object" for tool in tools))
        result = replies[2]["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])
        self.assertEqual(result["structuredContent"]["results"][0]["doc_id"], P116)
        self.assertTrue(replies[3]["result"]["isError"])
        self.assertTrue(replies[4]["result"]["isError"])
        self.assertEqual(replies[5]["error"]["code"], -32700)
        places = replies[7]["result"]["structuredContent"]
        self.assertEqual({row["source"] for row in places["results"]}, {"ksh", "sebok"})
        self.assertEqual(places["requested_year"], 1900)


if __name__ == "__main__":
    unittest.main()
