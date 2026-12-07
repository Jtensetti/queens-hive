# Queen’s Hive

En experimentell webbläsare för macOS. Kommandopaletten är skriven i Bee. Skriv en adress, sök bland öppna flikar med `@namn` eller filtrera kommandon med `:kommando`. Flikarna ligger som ikoner i vänsterkanten. Öppna en adress med **⌘K**, byt flik med **Ctrl-Tab** och justera storleken med **⌘+ / ⌘−**. Sök i sidan med **⌘F**, återöppna en stängd flik med **⌘⇧T** och kopiera sidans adress med **⌘⇧C**. Sidhuvudet visar webbplatsens värdnamn och den faktiska TLS-anslutningen. Flikarnas historik och anslutningsläge lever i minnet.

## Kör på Mac

Hämta **QueensHive-mac-arm64** för Apple Silicon eller **QueensHive-mac-x86_64** för Intel från den senaste gröna [byggkörningen](https://github.com/Jtensetti/queens-hive/actions/workflows/check.yml). Packa upp den nedladdade artefakten och därefter `QueensHive-mac.zip`. Starta `QueensHive.app`. Bygget innehåller Bee-motorn, Python och OpenSSL. Det är ett ad hoc-signerat utvecklingsbygge för byggmaskinens arkitektur. Apple-notarisering ingår ännu inte.

**Från källkod** på macOS 14 eller senare med Xcode Command Line Tools, Git, Go och Python 3.15 med OpenSSL 3.5 eller senare:

```sh
git clone https://github.com/Jtensetti/queens-hive.git
cd queens-hive
brew install go python@3.15
sh scripts/build-mac
open .build/QueensHive.app
```

Bygget hämtar en låst Bee-revision. Ett befintligt kompatibelt `bvm` kan anges med absolut sökväg i `BVM`. Endast utvecklarbygget söker efter en extern Python-installation. Ange vid behov `QH_PYTHON` när du startar appens körbara fil från terminalen.

## Motor

Queen’s Hive har en egen dokumentpipeline. En begränsad HTML-trädbyggare använder Pythons standardtokenisering och lämnar element, text och stilmallar som data till en separat, kompilerad **Bee 0.38**-process. Bee matchar selektorer, avgör CSS-prioritet och arv, filtrerar osynligt innehåll och skapar renderingskommandon. AppKit sköter fönster, mus och tangentbord. Den egna ritytan bryter rader, positionerar text och hanterar länkträffar med Core Text. Projektet använder ingen WebView eller befintlig webbläsarmotor.

| Fungerar i 0.1 | Avgränsning |
| --- | --- |
| HTTPS, omdirigeringar och UTF-8 eller angiven HTTP-teckenkodning | HTTP/1.1 över TLS 1.3. HTML och ren text, högst 1 MiB per dokument |
| Rubriker, numrerade och nästlade listor, kod, stycken, länkar, fragment, PNG/JPEG/GIF/WebP och alternativtext | Begränsad HTML-trädbyggnad och textlayout |
| Inbäddade och externa stilmallar samt inline-stil | Tagg-, klass-, id- och universalselektorer. Delmängd av display, color, font-size, font-weight, font-style, font-family, text-align och white-space |
| Separat historik, zoom och TLS-läge per flik | Tillståndet gäller den aktuella körningen |

Externa resurser kräver samma HTTPS-ursprung som sidan och samma TLS-profil genom alla omdirigeringar. En sida kan hämta upp till fyra stilmallar och åtta bilder. Bilder visas som block och animerade bildformat visar första bildrutan.

För bred webbkompatibilitet återstår bland annat HTML5-trädbyggnad med standardens felåterhämtning, resurser från andra ursprung, flex/grid, SVG, ljud och video, formulär, JavaScript/DOM, cookies/lagring, tillgänglighetsträd, ursprungsisolering och en OS-sandlåda. Varje ny funktion behöver verifieras med relevanta web-platform-tests. Nätinnehåll i denna utgåva kan visa text och länkar. Sidskript körs inte.

## TLS

| Flikläge | Tillåtna nyckelutbyten |
| --- | --- |
| Strikt, förvalt | Endast SecP384r1MLKEM1024, med TLS_AES_256_GCM_SHA384 |
| Hybrid | Även X25519MLKEM768 |
| Kompatibelt | Även X25519 och secp256r1 |

En misslyckad förhandling visas i fliken. Menyn **Anslutning** låter användaren byta läge för den fliken. Varje omdirigering kräver HTTPS, certifikatkedja, rätt värdnamn och samma valda profil. PQ-egenskapen gäller nyckelutbytet. Certifikatens signaturer kan vara klassiska. [OpenSSL-grupper](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [Python ssl](https://docs.python.org/3.15/library/ssl.html)

## Testa

```sh
sh scripts/build-engine
python3.15 -m unittest discover -s tests -v
```

Testerna använder den kompilerade Bee-motorn och en lokal TLS-server. Det ingår positiva och negativa handskakningar, fel värdnamn, okänd utfärdare och omdirigering till HTTP.
