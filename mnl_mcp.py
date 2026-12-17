#!/usr/bin/env python3
"""Magyar Családfakutató MCP, stdio transport."""

import base64
from datetime import date
import html
from http.client import HTTPException
from itertools import islice, product
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from gazetteer import Gazetteer


HOST = "adatbazisokonline.mnl.gov.hu"
BASE_URL = f"https://{HOST}"
VERSION = "0.2.0"
USER_AGENT = f"Magyar-Csaladfakutato-MCP/{VERSION} (+https://github.com/fecz0/magyar-csaladfakutato-mcp)"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
DOCS_DB = "allami-anyakonyvek-docs"
# Upper bound on alternative-reading combinations tried per HTR row.
MAX_COMBINATIONS = 10_000
SLUG = r"[a-zA-Z0-9_-]+"
DOC_ID = r"[0-9A-Fa-f]+"
PAGE_PATH = re.compile(rf"/hwrview/({SLUG})/({DOC_ID})/?")
JS_STRING = r"'((?:\\.|[^'\\])*)'"
IMAGE_URL = re.compile(
    r"""(?:(?:https?:)?//[^/"'\s<>]+)?/static/[^"'\s<>]+?\.jpe?g(?=$|["'\s<>?#])""",
    re.I,
)
JS_ESCAPE = re.compile(r"\\(?:u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|.)", re.S)
JS_SIMPLE = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
             "v": "\v", "\r": "", "\n": "", "\r\n": ""}


def checked_url(url):
    if re.search(r"[\s\\\x00-\x1f\x7f]", url):
        raise ValueError("Érvénytelen URL.")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc.lower() != HOST:
        raise ValueError(f"Csak a https://{HOST} hoszt engedélyezett.")
    return parts


class MNLRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        checked_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class HTTP:
    def __init__(self, fixture_dir=None):
        self.fixture_dir = Path(fixture_dir) if fixture_dir else None
        self.opener = build_opener(MNLRedirectHandler())

    def get(self, url):
        parts = checked_url(url)
        if self.fixture_dir is not None:
            return self.fixture(parts)
        request = Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with self.opener.open(request, timeout=60) as response:
                return response.read()
        except HTTPException as error:
            raise OSError(f"Hibás HTTP-válasz: {error}") from error

    def fixture(self, parts):
        page = PAGE_PATH.fullmatch(parts.path)
        if page:
            filename = f"hwrview-{page[2].upper()}.html"
        elif parts.path.startswith("/static/") and re.fullmatch(
            rf"{DOC_ID}\.jpe?g", parts.path.rsplit("/", 1)[-1]
        ):
            filename = parts.path.rsplit("/", 1)[-1]
        else:
            search_url = (self.fixture_dir / "search-url.txt").read_text(
                encoding="utf-8"
            ).strip()
            captured = checked_url(search_url)
            query = parse_qs(parts.query)
            query.pop("L", None)
            expected = parse_qs(captured.query)
            expected.pop("L", None)
            if parts.path != captured.path or query != expected:
                raise FileNotFoundError(f"Nincs offline minta ehhez: {parts.path}")
            filename = "search.html"
        return (self.fixture_dir / filename).read_bytes()


def js_unescape(value):
    def replace(match):
        escape = match[0][1:]
        if escape[0] in "ux" and len(escape) > 1:
            return chr(int(escape[1:], 16))
        return JS_SIMPLE.get(escape, escape)

    return JS_ESCAPE.sub(replace, value)


def plain_text(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", "", value)).split())


def search_url(db, query, limit):
    if not re.fullmatch(SLUG, db):
        raise ValueError("Érvénytelen adatbázisnév.")
    term = base64.b64encode(
        json.dumps({"q": query, "fq": {}, "sort": "score"}).encode("utf-8")
    ).decode("ascii")
    params = urlencode({"search": query, "term": term, "L": limit})
    return f"{BASE_URL}/adatbazis/{db}/kereses?{params}"


def parse_search(source, limit, title_filter):
    count = re.search(
        r"""class=["']resNum["'][^>]*>(.*?)(?:<span\b|</(?:span|div|p)>|$)""",
        source, re.S | re.I,
    )
    count_text = plain_text(count[1]) if count else ""
    number = re.match(r"[0-9]+(?:[ .][0-9]{3})*", count_text)
    marker = re.search(r"\bvar\s+searchResults\s*=\s*(?=\[)", source)
    total = int(re.sub(r"\D", "", number[0])) if number else None
    if not marker:
        if total == 0:
            return {"total": 0, "results": []}
        raise ValueError("A keresőoldalon hiányzik a találatlista.")
    items, _ = json.JSONDecoder().raw_decode(source, marker.end())
    results = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Ismeretlen találati adatformátum.")
        title = plain_text(item.get("title") or "")
        if title_filter is not None and title_filter.casefold() not in title.casefold():
            continue
        page = re.search(r"\b(\d+)\.\s*oldal\b", title, re.I)
        link = item.get("docSRC") or item.get("datasheetURL")
        url = doc_id = None
        if link:
            parts = checked_url(urljoin(BASE_URL, html.unescape(link).split("?", 1)[0]))
            url = BASE_URL + parts.path
            view = PAGE_PATH.fullmatch(parts.path)
            doc_id = view[2] if view else None
        n = item.get("currSorszam")
        attributes = re.sub(r"<[^>]*>", " ", item.get("itemAttribute") or "")
        results.append({
            "n": int(n) if n is not None else None,
            "title": title,
            "page": int(page[1]) if page else None,
            "attributes": plain_text(attributes),
            "doc_id": doc_id,
            "url": url,
        })
        if len(results) == limit:
            break
    return {"total": total, "results": results}


def page_url(url_or_id, docs_db=DOCS_DB):
    if re.fullmatch(DOC_ID, url_or_id):
        if not re.fullmatch(SLUG, docs_db):
            raise ValueError("Érvénytelen lapadatbázis-név.")
        return f"{BASE_URL}/hwrview/{docs_db}/{url_or_id.upper()}/"
    parts = checked_url(url_or_id)
    if not PAGE_PATH.fullmatch(parts.path):
        raise ValueError("A lapnézethez /hwrview/<db>/<ID>/ URL szükséges.")
    return parts._replace(fragment="").geturl()


def htr_rows(source):
    marker = re.search(r"\bconst\s+o\s*=\s*JSON\.parse\(\s*" + JS_STRING, source)
    if marker is None:
        return []
    raw = marker[1]
    try:
        words = json.loads(raw)
    except json.JSONDecodeError:
        words = json.loads(js_unescape(raw))
    if words == []:
        return []
    if not isinstance(words, dict):
        raise ValueError("Ismeretlen HTR-adatformátum.")

    positioned = []
    for position, readings in words.items():
        if not readings:
            continue
        if not isinstance(readings, dict):
            raise ValueError("Ismeretlen HTR-olvasatformátum.")
        row, column, _, _ = map(int, position.split("-"))
        alternatives = tuple(dict.fromkeys(
            text for _, text in sorted(
                readings.items(), key=lambda reading: float(reading[0]), reverse=True
            )
        ))
        positioned.append((row, column, alternatives))
    positioned.sort(key=lambda word: word[0])

    rows = []
    for row, column, alternatives in positioned:
        if not rows or row - rows[-1][0] > 25:
            rows.append((row, []))
        rows[-1][1].append((column, alternatives))
    return [
        [alternatives for _, alternatives in sorted(words, key=lambda word: word[0])]
        for _, words in rows
    ]


def htr_lines(source, pattern=None):
    lines = []
    for row in htr_rows(source):
        best = [readings[0] for readings in row]
        line = " ".join(best)
        if pattern is None or pattern.search(line):
            lines.append(line)
            continue
        word_match = next(
            ((index, reading)
             for index, readings in enumerate(row)
             for reading in readings if pattern.search(reading)),
            None,
        )
        if word_match is not None:
            index, reading = word_match
            best[index] = reading
            lines.append(" ".join(best))
            continue
        matching_line = next(
            (candidate for candidate in map(" ".join, islice(product(*row), MAX_COMBINATIONS))
             if pattern.search(candidate)),
            None,
        )
        if matching_line is not None:
            lines.append(matching_line)
    return lines


def image_urls(source):
    urls = set()
    for match in IMAGE_URL.finditer(source):
        url = urljoin(BASE_URL, html.unescape(match[0]))
        try:
            checked_url(url)
        except ValueError:
            continue
        urls.add(url)
    return sorted(urls)


def parse_page(source, pattern=None):
    title = re.search(r"\bconst\s+title\s*=\s*" + JS_STRING, source)
    images = image_urls(source)
    if title is None and not images and not re.search(r"\bconst\s+o\s*=", source):
        raise ValueError("A válasz nem felismerhető MNL-lapnézet.")
    return {
        "title": html.unescape(js_unescape(title[1])).strip() if title else "",
        "image_url": images[0] if images else None,
        "lines": htr_lines(source, pattern),
    }


class MNL:
    def __init__(self, get=None, archive_root=None):
        self.get = get if get is not None else HTTP(os.environ.get("MNL_FIXTURE_DIR")).get
        root = archive_root or os.environ.get("MNL_ARCHIVE_ROOT")
        self.archive_root = Path(root).expanduser().resolve() if root else None

    def text(self, url):
        checked_url(url)
        return self.get(url).decode("utf-8")

    def search(self, db, query, limit=50, title_filter=None):
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("A limit 1 és 50 közötti egész szám.")
        request_limit = 50 if title_filter is not None else limit
        return parse_search(self.text(search_url(db, query, request_limit)), limit, title_filter)

    def page(self, url_or_id, pattern=None, docs_db=DOCS_DB):
        regex = re.compile(pattern, re.I) if pattern is not None else None
        return parse_page(self.text(page_url(url_or_id, docs_db)), regex)

    def search_lines(self, db, query, pattern, limit=20, title_filter=None):
        regex = re.compile(pattern, re.I)
        found = self.search(db, query, limit, title_filter)
        for hit in found["results"]:
            try:
                if not hit["url"]:
                    raise ValueError("Hiányzik a lap URL-je.")
                source = self.text(page_url(hit["url"]))
                page = parse_page(source, regex)
                hit.update(image_url=page["image_url"], lines=page["lines"])
            except (OSError, ValueError, TypeError) as error:
                hit["error"] = str(error)
        return found

    def save(self, url, persons="", note=""):
        page = PAGE_PATH.fullmatch(checked_url(url).path)
        if page is None:
            raise ValueError("A mentéshez teljes /hwrview/<db>/<ID>/ URL szükséges.")
        people = [person.strip() for person in persons.split(",") if person.strip()]
        if any(not re.fullmatch(SLUG, person) for person in people):
            raise ValueError("A persons mező vesszővel elválasztott azonosítókat vár.")
        if self.archive_root is None:
            raise ValueError("A mentéshez állítsd be az MNL_ARCHIVE_ROOT környezeti változót.")
        db, identifier = page.groups()
        doc_id = identifier.upper()
        url = page_url(doc_id, db)
        relative = Path("sources") / "mnl" / db
        directory = self.archive_root / relative
        jpg = directory / f"{doc_id}.jpg"
        md = directory / f"{doc_id}.md"
        paths = {"jpg": str(jpg), "md": str(md)}
        existing = saved_pair(jpg, md)
        if existing:
            return {**paths, "status": "exists"}

        source = self.text(url)
        parsed = parse_page(source)
        image_url = parsed["image_url"]
        if image_url is None:
            raise ValueError("A lapnézetben nincs menthető MNL-kép.")
        metadata = (
            f"---\narchive: mnl\ndb: {db}\nid: {doc_id}\nurl: {url}\n"
            f"image_url: {json.dumps(image_url, ensure_ascii=False)}\n"
            f"title: {json.dumps(parsed['title'], ensure_ascii=False)}\n"
            f"persons: [{', '.join(people)}]\nfetched: {date.today().isoformat()}\n"
            "transcription: htr-only\n---\n\n"
        )
        if note:
            metadata += f"{note}\n\n"
        metadata += "## Átírás\n\n_(még nincs ellenőrzött átírás)_\n\n"
        htr = "\n".join(parsed["lines"])
        fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", htr)), default=0))
        metadata += f"## MNL HTR (gépi, nem forrás)\n\n{fence}\n{htr}\n{fence}\n"

        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".mnl-save-", dir=directory) as staging:
            staged = Path(staging)
            (staged / jpg.name).write_bytes(self.get(image_url))
            (staged / md.name).write_text(metadata, encoding="utf-8")
            try:
                os.link(staged / jpg.name, jpg)
            except FileExistsError:
                if saved_pair(jpg, md):
                    return {**paths, "status": "exists"}
                raise
            try:
                os.link(staged / md.name, md)
            except OSError:
                jpg.unlink()
                raise
        return {**paths, "status": "saved"}


def saved_pair(jpg, md):
    present = [os.path.lexists(path) for path in (jpg, md)]
    if not any(present):
        return False
    if all(present) and all(path.is_file() and not path.is_symlink() for path in (jpg, md)):
        return True
    raise FileExistsError("A kép és a mellékfájl célútvonalán hiányos vagy érvénytelen pár áll.")


def tool(tool_name, description, required, /, **properties):
    return {
        "name": tool_name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


STRING = {"type": "string"}
OPTIONAL_STRING = {"type": ["string", "null"], "default": None}


def limit_schema(default):
    return {"type": "integer", "minimum": 1, "maximum": 50, "default": default}


TOOLS = [
    tool("mnl_search", "Keresés az MNL Adatbázisok Online-ban.",
         ["db", "query"], db=STRING, query=STRING, limit=limit_schema(50),
         title_filter=OPTIONAL_STRING),
    tool("mnl_page", "Egy MNL-lap gépi szövege és kép-URL-je.",
         ["url_or_id"], url_or_id=STRING, pattern=OPTIONAL_STRING,
         docs_db={**STRING, "default": DOCS_DB}),
    tool("mnl_search_lines", "Keresés és a mintára illeszkedő HTR-sorok laponként.",
         ["db", "query", "pattern"], db=STRING, query=STRING, pattern=STRING,
         limit=limit_schema(20), title_filter=OPTIONAL_STRING),
    tool("place_search",
         "Történeti helynév keresése a KSH 1913-as helységnévtárában és Sebők László "
         "Határon túli magyar helységnévszótárában.",
         ["name"], name={**STRING, "description": "Egy település neve vagy névváltozata."},
         year={"type": "integer", "minimum": 1, "maximum": 9999,
               "description": "A keresett esemény éve. A KSH kiadásának éve ettől független."},
         limit=limit_schema(10),
         live_sebok={"type": "boolean", "default": False,
                     "description": "Küldje el a településnevet a Sebők-szótár online keresőjének is."}),
    tool("mnl_save", "Kép és HTR-mellékfájl mentése az archívumba felülírás nélkül.",
         ["url"], url=STRING, persons={**STRING, "default": ""},
         note={**STRING, "default": ""}),
]


def validate_arguments(schema, arguments):
    if not isinstance(arguments, dict):
        raise ValueError("Az arguments mező JSON-objektum.")
    properties = schema["properties"]
    missing = set(schema["required"]) - arguments.keys()
    unexpected = arguments.keys() - properties.keys()
    if missing or unexpected:
        raise ValueError(f"Hiányzó mezők: {sorted(missing)}, ismeretlen mezők: {sorted(unexpected)}")
    for name, value in arguments.items():
        spec = properties[name]
        if spec["type"] == "integer":
            if type(value) is not int or not spec["minimum"] <= value <= spec["maximum"]:
                raise ValueError(f"{name}: {spec['minimum']} és {spec['maximum']} közötti egész szám szükséges.")
        elif spec["type"] == "boolean":
            if type(value) is not bool:
                raise ValueError(f"{name}: logikai érték szükséges.")
        elif not isinstance(value, str) and not (value is None and spec["type"] == ["string", "null"]):
            raise ValueError(f"{name}: szöveg szükséges.")


def rpc_error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class Server:
    def __init__(self, mnl, gazetteer=None):
        self.protocol = None
        self.initialized = False
        places = gazetteer or Gazetteer()
        handlers = {
            "mnl_search": mnl.search,
            "mnl_page": mnl.page,
            "mnl_search_lines": mnl.search_lines,
            "mnl_save": mnl.save,
            "place_search": places.search,
        }
        self.tools = {
            descriptor["name"]: (descriptor["inputSchema"], handlers[descriptor["name"]])
            for descriptor in TOOLS
        }

    def dispatch(self, message):
        if not isinstance(message, dict):
            return rpc_error(None, -32600, "Invalid Request")
        request_id = message.get("id")
        valid_id = "id" not in message or type(request_id) in (str, int)
        method = message.get("method")
        if message.get("jsonrpc") != "2.0" or not isinstance(method, str) or not valid_id:
            return rpc_error(request_id if valid_id else None, -32600, "Invalid Request")
        if "id" not in message:
            if method == "notifications/initialized" and self.protocol is not None:
                self.initialized = True
            return None

        params = message.get("params", {})
        if not isinstance(params, dict):
            return rpc_error(request_id, -32602, "Invalid params")
        if method == "initialize":
            if self.protocol is not None:
                return rpc_error(request_id, -32600, "Already initialized")
            version = params.get("protocolVersion")
            if not isinstance(version, str) or not version:
                return rpc_error(request_id, -32602, "Invalid protocolVersion")
            self.protocol = version if version in PROTOCOLS else PROTOCOLS[0]
            result = {
                "protocolVersion": self.protocol,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "magyar-csaladfakutato-mcp", "version": VERSION},
            }
        elif method == "ping":
            result = {}
        elif not self.initialized:
            return rpc_error(request_id, -32000, "Server not initialized")
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in self.tools:
                return rpc_error(request_id, -32602, "Unknown tool")
            schema, handler = self.tools[name]
            arguments = params.get("arguments", {})
            try:
                validate_arguments(schema, arguments)
                data = handler(**arguments)
                result = {
                    "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                    "isError": False,
                }
                if self.protocol in PROTOCOLS[:2]:
                    result["structuredContent"] = data
            except Exception as error:  # a tool error must not stop the stdio server
                result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
        else:
            return rpc_error(request_id, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main():
    server = Server(MNL(), Gazetteer.from_environment())
    for line in sys.stdin.buffer:
        try:
            message = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            response = rpc_error(None, -32700, "Parse error")
        else:
            response = server.dispatch(message)
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
