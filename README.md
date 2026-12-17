# Magyar Családfakutató MCP

Helyben futó, stdio-alapú MCP-szerver az MNL Adatbázisok Online kutatásához. Python 3.10 vagy újabb kell hozzá. A futtatáshoz elég a Python beépített könyvtára.

Klónozás után a repo mappájában add hozzá a szervert a Claude Code-hoz.

```sh
claude mcp add magyar-csaladfakutato -- python3 "$PWD/mnl_mcp.py"
```

| Eszköz | Eredmény |
| --- | --- |
| `mnl_search` | Találatok egy MNL-adatbázisból. |
| `mnl_page` | Az MNL-lap gépi olvasata és kép-URL-je. |
| `mnl_search_lines` | Keresés és a mintára illeszkedő gépi sorok a találati lapokon. |
| `mnl_save` | Kép és Markdown-mellékfájl az archívumba, felülírás nélkül. |

A mentéshez add meg a kliens környezetében az `MNL_ARCHIVE_ROOT` abszolút útvonalát. A fájlok a `sources/mnl/<lap-adatbázis>/` alkönyvtárba kerülnek. A mentés opcionális `persons` és `note` mezői a helyi mellékfájlba kerülnek.

Az MNL-eszközök a levéltár webes felületét használják. A gépi olvasatot vesd össze az eredeti képpel. A tesztadatok mesterségesek, a tesztek hálózat nélkül futnak.

```sh
python3 -m unittest discover -s tests -v
```

[MCP stdio specifikáció](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
