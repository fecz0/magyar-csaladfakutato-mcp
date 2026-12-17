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

## Történeti helységkereső

A `helyseg_kereses` magyar, mai és más névváltozatokra keres. Például a `{"nev":"Oborin","ev":1900}` kéréshez az Abara–Oborín névpárt és az 1913-as KSH-kötet megfelelő oldalát adja vissza. A pontos névalak előrébb kerül a részleges egyezésnél. Az ékezet- és kisbetű-normalizálás mellett az eredeti névalakok is megmaradnak. A különböző településeket a kereső akkor is önálló találatként kezeli, ha a nevük hasonló.

- **KSH.** A csomagolt minta a lapképen ellenőrzött rekordokat tartalmaz. Minden rekord mellé visszakereshető PDF-oldal jár. Az `ev` a kutatás évét jelzi, a találat a kiadás évét és a forrásban olvasható állapotot adja vissza.
- **Sebők.** Az ellenőrzött minta hálózat nélkül is használható. Az `elo_sebok: true` a megadott településnevet elküldi a nyilvános keresőűrlapra is. A válasz hozzáadja a forrás rekordjait és jelzi, ha csak a helyi minta volt elérhető. A webes űrlap egyes mai nevekre, például az Oborín névre, nem ad találatot. Az ellenőrzött mintában szereplő mai nevekre működik a visszakeresés. Az országkódok és a megyei rövidítések a szótár alakját követik.

### Keresés a teljes 1913-as KSH-kötet szövegében

Töltsd le a [KSH Könyvtár 1913-as PDF-jét](https://www.kshkonyvtar.hu/helysegnevtar/1913/helysegnevtar-1913.pdf). A Poppler `pdftotext` eszközével egyszer állítsd elő a helyi keresőszöveget a repo mappájában.

```sh
mkdir -p local-data
pdftotext -layout /eleresi/ut/helysegnevtar-1913.pdf local-data/ksh-1913.txt
```

Másik helyről az `MNL_KSH_1913_TEXT` változóval adható meg a szövegfájl. A PDF és a kivonata helyi adat. A szerver az oldaltörésekből állapítja meg a PDF-oldalszámot. Az `ocr_candidates` mező szövegemlítéseket ad az eredeti lapra mutató linkkel. Az OCR eltéveszthet betűket vagy oszlopokat, így ezeket a találatokat a képen kell ellenőrizni. A digitalizált kötet hibás szövegrétege miatt az üres eredmény önmagában nem igazolja egy település hiányát.

A következő bővítéshez a KSH közigazgatási és betűrendes részeit oldalsablononként érdemes feldolgozni, a többhasábos sorokat külön ellenőrizve. Egy bővebb Sebők-indexhez az Adatbank strukturált adatexportja lenne megbízható kiindulópont. A jelenlegi prototípus a mintát és az egyedi webes keresést használja.

[KSH helységnévtárak](https://www.kshkonyvtar.hu/article/56/959/helysegnevtarak) · [Sebők helynévszótára](https://sebok2.adatbank.ro/)
