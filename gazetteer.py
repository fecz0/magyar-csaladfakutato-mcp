"""Historical place-name lookup using a checked sample and the original sources."""

from functools import cached_property
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


KSH_PDF = "https://www.kshkonyvtar.hu/helysegnevtar/1913/helysegnevtar-1913.pdf"
SEBOK_URL = "https://sebok2.adatbank.ro/index.php"
KSH_EDITION = 1913
USER_AGENT = "Magyar-Csaladfakutato-MCP (+https://github.com/fecz0/magyar-csaladfakutato-mcp)"
SEED = Path(__file__).with_name("data") / "helysegek.json"
DEFAULT_KSH_TEXT = Path(__file__).with_name("local-data") / "ksh-1913.txt"
WORDS = re.compile(r"[^\W_]+", re.UNICODE)


def normalize(text):
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(WORDS.findall("".join(
        char for char in decomposed if not unicodedata.combining(char)
    )))


def sebok_link(name):
    return f"{SEBOK_URL}?{urlencode({'action': 'lasd_ma', 'szo': name})}"


def names_of(row):
    return [row["name"], row.get("modern_name", ""), *row.get("aliases", [])]


def rank(names, query):
    ranks = []
    for name in names:
        key = normalize(name)
        if key == query:
            ranks.append(0)
        elif key.startswith(query):
            ranks.append(1)
        elif f" {query} " in f" {key} " or query in key:
            ranks.append(2)
    return min(ranks, default=3)


class SebokTable(HTMLParser):
    """Read the public detailed result table, ignoring navigation tables."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = []
        self.cell = None
        self.empty_result = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag == "td" and dict(attrs).get("class") == "szurke":
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
        if "Nincs találat." in data:
            self.empty_result = True

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        if tag == "tr" and len(self.row) == 8:
            self.rows.append(self.row)
            self.row = []


def parse_sebok(html):
    parser = SebokTable()
    parser.feed(html)
    parser.close()
    if not parser.rows and not parser.empty_result:
        raise ValueError("A Sebők-kereső válasza nem felismerhető.")

    results = []
    for modern, foreign, region, name, hungarian, county, note, country in parser.rows:
        if not name or not modern:
            continue
        aliases = [alias.strip() for value in (foreign, hungarian)
                   for alias in value.strip("()").split(",") if alias.strip()]
        results.append({
            "source": "sebok", "name": name, "modern_name": modern,
            "aliases": aliases, "modern_region": region.strip("[] "),
            "county": county.strip("[] "), "country_code": country.strip("[] "),
            "note": note, "source_url": sebok_link(name), "evidence": "sebok_record",
        })
    return results


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def search_sebok(name):
    payload = urlencode({"szo": name, "mutato": "mindenben"}).encode("ascii")
    request = Request(f"{SEBOK_URL}?action=keres", data=payload,
                      headers={"User-Agent": USER_AGENT})
    with build_opener(NoRedirect()).open(request, timeout=8) as response:
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("A Sebők-kereső válasza túl nagy.")
        return parse_sebok(raw.decode(response.headers.get_content_charset() or "utf-8"))


def source_record(row):
    if row["source"] == "ksh":
        return {**row, "edition_year": KSH_EDITION,
                "source_url": f"{KSH_PDF}#page={row['pdf_page']}",
                "evidence": "checked_page"}
    return {**row, "source_url": sebok_link(row["name"]), "evidence": "sebok_record"}


def ocr_candidates(pages, queries, limit, checked_pages):
    name_pattern = r"(?<!\w)(?:" + "|".join(map(re.escape, queries)) + r")(?!\w)"
    mention = re.compile(name_pattern)
    entry = re.compile(name_pattern + r" *(?:kk|nk|rtv|tjv)\b")
    results = []
    for page, (normalized, original) in enumerate(pages, 1):
        if page in checked_pages:
            continue
        best = None
        for key, line in zip(normalized, original):
            if entry.search(key):
                best = (0, line)
                break
            if best is None and mention.search(key):
                best = (1, line)
        if best is not None:
            priority, line = best
            results.append((priority, page, line))
    return [
        {"source": "ksh", "edition_year": KSH_EDITION, "pdf_page": page,
         "source_url": f"{KSH_PDF}#page={page}", "snippet": line[:260],
         "evidence": "ocr_mention"}
        for _, page, line in sorted(results)[:limit]
    ]


def record_key(row):
    if row["source"] == "ksh":
        return ("ksh", row["name"], row.get("county"), row.get("district"), row["pdf_page"])
    return ("sebok", row["name"], row["modern_name"], row.get("country_code"))


class Gazetteer:
    def __init__(self, ksh_text=None, sebok_search=search_sebok):
        self.ksh_text = ksh_text
        self.sebok_search = sebok_search
        self.seed = [source_record(row) for row in json.loads(SEED.read_text(encoding="utf-8"))]

    @classmethod
    def from_environment(cls):
        configured = os.environ.get("KSH_1913_TEXT")
        if configured:
            return cls(configured)
        return cls(DEFAULT_KSH_TEXT if DEFAULT_KSH_TEXT.is_file() else None)

    @cached_property
    def ocr_pages(self):
        text = Path(self.ksh_text).expanduser().read_text(encoding="utf-8")
        if not text.strip() or "\f" not in text:
            raise ValueError("A KSH szövegéből hiányoznak az oldaltörések. Használd a pdftotext -layout parancsot.")
        pages = []
        for page in text.split("\f"):
            lines = [" ".join(line.split()) for line in page.splitlines() if line.strip()]
            pages.append((list(map(normalize, lines)), lines))
        return pages

    def search(self, name, year=None, limit=10, live_sebok=False):
        name = " ".join(name.split())
        query = normalize(name)
        if len(query) < 2 or len(name) > 120:
            raise ValueError("A helynév 2–120 karakter hosszú lehet.")
        selected = {}
        sources = {"ksh": "checked_sample", "sebok": "checked_sample"}
        for row in self.seed:
            if rank(names_of(row), query) < 3:
                selected[record_key(row)] = row
        if live_sebok:
            try:
                for row in self.sebok_search(name):
                    selected[record_key(row)] = row
                sources["sebok"] = "live_and_sample"
            except (OSError, ValueError, LookupError):
                sources["sebok"] = "live_unavailable_sample_used"

        # A modern/alternate name can lead to the historical spelling in the KSH edition.
        aliases = {query}
        aliases.update(normalize(row["name"]) for row in selected.values()
                       if row["source"] == "sebok" and rank(names_of(row), query) == 0)
        for row in self.seed:
            if row["source"] == "ksh" and normalize(row["name"]) in aliases:
                selected[record_key(row)] = row

        results = sorted(
            selected.values(),
            key=lambda row: (min(rank(names_of(row), alias) for alias in aliases), row["name"], row["source"]),
        )
        ocr = []
        if self.ksh_text and len(results) < limit:
            checked_pages = {row["pdf_page"] for row in results if row["source"] == "ksh"}
            try:
                ocr = ocr_candidates(self.ocr_pages, sorted(aliases),
                                     limit - len(results), checked_pages)
                sources["ksh"] = "checked_sample_and_ocr"
            except (OSError, ValueError):
                sources["ksh"] = "ocr_unavailable_sample_used"

        response = {
            "query": name, "requested_year": year, "ksh_edition_year": KSH_EDITION,
            "sources": sources, "results": results[:limit], "ocr_candidates": ocr,
        }
        if year is not None and year != KSH_EDITION:
            response["year_note"] = "A KSH-találat az 1913-as kiadás állapotát közli."
        return response
