# Magyar Családfakutató MCP

Helyben futó [MCP](https://modelcontextprotocol.io/)-szerver magyar családfakutatáshoz. Egy MI-asszisztens (például Claude) ezzel kereshet a **Magyar Nemzeti Levéltár** online adatbázisaiban, olvashatja a digitalizált anyakönyvi lapok gépi átiratát, mentheti a lapképeket, és megkeresheti a történeti településneveket.

*English: a local MCP server for Hungarian genealogy research. It searches the online databases of the National Archives of Hungary (MNL), reads the machine transcriptions of digitised civil registers, saves page images, and looks up historical Hungarian place names. Tool output and messages are in Hungarian.*

> **Nem hivatalos eszköz.** A projekt nem kapcsolódik a Magyar Nemzeti Levéltárhoz, a KSH-hoz vagy az Adatbankhoz. A nyilvános webes felületeiket használja, ezért egy oldalváltozás után egyes eszközök hibát adhatnak. Kérlek, mértékkel használd, és tartsd be a források felhasználási feltételeit.

## Források és rövidítések

| Rövidítés | Jelentés |
| --- | --- |
| **MNL** | [Magyar Nemzeti Levéltár](https://mnl.gov.hu/). Az `mnl_*` eszközök az [Adatbázisok Online](https://adatbazisokonline.mnl.gov.hu/) felületén keresnek, például az 1895 utáni állami anyakönyvekben. |
| **HTR** | *Handwritten Text Recognition*, vagyis kézírás-felismerés. Az MNL a kézírásos lapokhoz gépi olvasatot is közöl, gyakran több alternatívával. Ez nem forrás: minden adatot ellenőrizz a lapképen. |
| **KSH 1913** | A [Központi Statisztikai Hivatal](https://www.ksh.hu/) 1913-as helységnévtára, a [KSH Könyvtár digitalizált kiadásában](https://www.kshkonyvtar.hu/article/56/959/helysegnevtarak). A trianoni határváltozások előtti utolsó teljes helységnévtár. |
| **Sebők** | Sebők László *[Határon túli magyar helységnévszótár](https://sebok2.adatbank.ro/)* című munkája. A történeti magyar és a mai hivatalos településneveket kapcsolja össze. |

## Telepítés

Python 3.10 vagy újabb kell hozzá. A szerver csak a standard könyvtárat használja, így nincs mit telepíteni.

```sh
git clone https://github.com/fecz0/magyar-csaladfakutato-mcp.git
cd magyar-csaladfakutato-mcp
```

**Claude Code** (a repo mappájából):

```sh
claude mcp add magyar-csaladfakutato -- python3 "$PWD/mnl_mcp.py"
```

**Claude Desktop és más MCP-kliensek** (`claude_desktop_config.json` vagy a kliens saját beállítása):

```json
{
  "mcpServers": {
    "magyar-csaladfakutato": {
      "command": "python3",
      "args": ["/abszolut/ut/magyar-csaladfakutato-mcp/mnl_mcp.py"],
      "env": {"MNL_ARCHIVE_ROOT": "/abszolut/ut/csaladfa-archivum"}
    }
  }
}
```

## Eszközök

| Eszköz | Mire jó |
| --- | --- |
| `mnl_search` | Keresés egy MNL-adatbázisban, az MNL Boolean-szintaxisával (`"Kiss János" AND halotti AND Üllő`). Az opcionális `title_filter` az első 50 találat címére szűr. |
| `mnl_page` | Egy lap címe, kép-URL-je és HTR-sorai. Az opcionális `pattern` (regex, kisbetű-nagybetű nem számít) a soron belüli alternatív olvasatokra is illeszkedik. |
| `mnl_search_lines` | Az előző kettő együtt: keresés, majd minden találati lapról a mintára illeszkedő sorok. |
| `mnl_save` | A lapkép és egy Markdown-mellékfájl mentése (metaadatok, HTR, jegyzet). Meglévő fájlt nem ír felül. |
| `place_search` | Történeti településnév keresése a KSH 1913 és a Sebők-szótár adataiban, a mai és az idegen nyelvű névváltozatokra is. |

A gyakori MNL-adatbázis a kézírás-felismeréssel kereshető állami anyakönyvek gyűjteménye: `allami-anyakonyvek-kezirasfelismeressel`. A lapnézetek a `allami-anyakonyvek-docs` adatbázisban vannak, ez a `mnl_page` alapértelmezése.

Példa `mnl_search_lines` hívásra:

```json
{
  "db": "allami-anyakonyvek-kezirasfelismeressel",
  "query": "\"Kiss János\" AND halotti AND Üllő",
  "pattern": "kiss\\s+jános",
  "limit": 5
}
```

Példa `place_search` hívásra: a `{"name": "Oborín", "year": 1900}` kérésre a válaszban az Abara–Oborín névpár és a KSH 1913 megfelelő PDF-oldala szerepel.

## Beállítások

| Környezeti változó | Jelentés |
| --- | --- |
| `MNL_ARCHIVE_ROOT` | A `mnl_save` mentési gyökere (abszolút út). A fájlok a `sources/mnl/<adatbázis>/` alá kerülnek. Ha nincs megadva, a mentés le van tiltva. |
| `KSH_1913_TEXT` | A KSH 1913 kötet szövegének helye a teljes szövegű kereséshez (lásd lent). Alapértelmezés: `local-data/ksh-1913.txt`. |

### Teljes szövegű keresés a KSH 1913 kötetben

A csomagolt `data/helysegek.json` csak egy kis, lapképen ellenőrzött mintát tartalmaz. A teljes kötetben így kereshetsz:

1. Töltsd le a [PDF-et](https://www.kshkonyvtar.hu/helysegnevtar/1913/helysegnevtar-1913.pdf) (kb. 140 MB).
2. Alakítsd szöveggé a [Poppler](https://poppler.freedesktop.org/) `pdftotext` eszközével (macOS-en `brew install poppler`):

```sh
mkdir -p local-data
pdftotext -layout helysegnevtar-1913.pdf local-data/ksh-1913.txt
```

Ezután a `place_search` az `ocr_candidates` mezőben a szövegrétegből származó találatokat is visszaadja, mindegyikhez a PDF megfelelő oldalára mutató linkkel. A digitalizált kötet szövegrétege hibás lehet. Az ilyen találatot ezért a lapképen kell ellenőrizni, és üres eredményből nem következik, hogy a település hiányzik a kötetből.

### Élő Sebők-keresés

A `live_sebok: true` paraméterrel a szerver a településnevet a [Sebők-szótár](https://sebok2.adatbank.ro/) nyilvános keresőjének is elküldi. Ha a kereső nem érhető el, a válasz csak a helyi mintát tartalmazza, és a `sources` mező ezt jelzi.

## Fejlesztés

A tesztek mesterséges mintaadatokkal, hálózat nélkül futnak:

```sh
python3 -m unittest discover -s tests -v
```

Továbbfejlesztési ötletek:

- A KSH-kötet közigazgatási és betűrendes részének feldolgozása oldalsablonok szerint.
- Bővebb Sebők-index az Adatbank strukturált exportjából.

## Licenc

Lásd a [LICENSE](LICENSE) fájlt. A forrásadatok (MNL, KSH, Sebők) jogai az eredeti kiadóknál maradnak.
