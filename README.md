# Queen’s Hive

En experimentell webbläsare för macOS. Kommandopaletten är skriven i Bee. Skriv en adress, sök bland öppna flikar med `@namn` eller filtrera kommandon med `:kommando`. Flikarna ligger som ikoner i vänsterkanten. Öppna en adress med **⌘K**, byt flik med **Ctrl-Tab** och justera storleken med **⌘+ / ⌘−**. Sök i sidan med **⌘F**, återöppna en stängd flik med **⌘⇧T** och kopiera sidans adress med **⌘⇧C**. Sidhuvudet visar webbplatsens värdnamn och den faktiska TLS-anslutningen. Flikarnas historik och anslutningsläge lever i minnet.

## Kör på Mac

Hämta [Queen’s Hive för Apple Silicon](https://github.com/Jtensetti/queens-hive/releases/latest/download/QueensHive-mac-arm64.zip) eller [Intel](https://github.com/Jtensetti/queens-hive/releases/latest/download/QueensHive-mac-x86_64.zip). Packa upp **en** zip-fil och öppna **QueensHive.app**. Python, OpenSSL, Bee och QuickJS medföljer. Bygget är ad hoc-signerat och saknar Apple-notarisering.

## Arbetsytan i 0.3

Sidan fyller fönstret. För pekaren till vänsterkanten för flikarna eller till överkanten för navigeringen. **⌘⌥S** fäster flikfältet. Menyn **Arbetsyta** och kommandon som **:profil** och **:skript** ger åtkomst från tangentbordet.

| Funktion | Användning |
| --- | --- |
| **⌘⌥P** Profiler | Skapa en lokal profil eller öppna den med Touch ID eller Mac-lösenordet. Vid omstart börjar appen i Gäst. Profilbyte och låsning avslutar den tidigare sessionen. |
| **⌘⌥V** Lösenordsvalv | Spara, välj, fyll i och ta bort konton. Lösenorden finns i macOS-nyckelringen per profil och HTTPS-ursprung. Sparande kräver bekräftelse. |
| **⌘⌥J** Skript och sidstil | Kör JavaScript en gång eller spara JavaScript och CSS till den aktuella webbplatsen i profilen. Sidskripten körs i Crownboards begränsade dokumentprocess. Dokument med CSP behåller skriptspärren. |
| **Utseende** | Välj profilens accentfärg. Zoom styrs per flik med ⌘+ och ⌘−. |

Vanliga HTML-formulär kan skicka GET eller URL-kodad POST till samma HTTPS-ursprung. Lösenordsfält är maskerade. Cookies hanteras per ursprung och sökväg i den aktiva profilen och töms vid låsning, profilbyte och avslut. Profiler och valv är lokala. Enhetssynk och inloggning med Google eller Bitwarden ingår ännu inte.

**Från källkod** på macOS 14 eller senare med Xcode Command Line Tools, Git, Go och Python 3.15 med OpenSSL 3.5 eller senare:

```sh
git clone https://github.com/Jtensetti/queens-hive.git
cd queens-hive
brew install go python@3.15
sh scripts/build-mac
open .build/QueensHive.app
```

Bygget hämtar låsta revisioner av Bee och QuickJS. Ett befintligt kompatibelt `bvm` kan anges med absolut sökväg i `BVM`. Endast utvecklarbygget söker efter en extern Python-installation. Ange vid behov `QH_PYTHON` när du startar appens körbara fil från terminalen.

## Crownboard

**Crownboard** är Queen’s Hives egen webbläsarmotor. Namnet kommer från täckbrädan i en bikupa. Öppna **hive:engine** med ⌘K och prova räknaren.

Bee 0.38 beräknar CSS-kaskaden, arv, synlighet, länkträffarnas mål och hur elementen fördelas över rader och kolumner. Swift och Core Text mäter och ritar texten och hanterar fönstrets inmatning. Pythons HTML-tokenisering matar en begränsad trädbyggare. En privat QuickJS-process per skriptande dokument kör sidans JavaScript. Crownboards DOM är skrivet i JavaScript och kopplar dokumentets ändringar och händelser till Bee och ritytan.

| Fungerar i 0.2 | Omfattning |
| --- | --- |
| JavaScript | Klassiska inline-skript, skript från samma ursprung, fristående moduler samt Promise-jobb. Efter HTML-inläsningen körs vanliga skript först och därefter uppskjutna skript före DOMContentLoaded. |
| DOM och interaktion | Söka element, skapa och flytta noder, ändra text, attribut, klasser och stil. Klick med händelsebubbling, fångstfas och avbruten länknavigering. Ändringar i text- och sökfält lämnas till sidan vid nästa aktivering av ett klickmål. |
| CSS | Tagg-, klass-, id- och universalselektorer, sammansatta selektorer och två led med mellanslag eller barnkombinator. Begränsat stöd för textstil, synlighet och blockflöde. |
| Grid och flex | Explicita positiva heltal i fr-spår, även repeat med ett fast antal. Flexrad med positiva heltalsvikter eller lika breda kolumner, samt flexkolumn. Nästlade layouter och mellanrum i px. |
| Dokument och resurser | HTTPS, omdirigeringar, text, länkar, rubriker, listor och PNG/JPEG/GIF/WebP. Upp till 1 MiB per dokument. Externa stilmallar, bilder och skript hämtas från sidans eget HTTPS-ursprung under flikens TLS-profil. |
| Flikar | Separat historik, zoom och TLS-läge i minnet. Varje navigation skapar ett nytt dokument. |

QuickJS körs med minnes-, stack- och tidsgränser i en separat process med macOS-sandlåda eller Linux seccomp. Dokument som anger Content Security Policy öppnas med skripten avstängda tills Crownboard kan tolka direktiven. Skript med integritetskrav hoppas över. [QuickJS](https://bellard.org/quickjs/)

För bredare vardagsbruk återstår bland annat federerad inloggning, beständiga sessionscookies, filer och flerdelade formulär, fetch, timers, modulimport, HTML-standardens felåterhämtning, CSS-boxmodellen, mediefrågor, fullständig flex/grid, ljud och video. Textfälten och händelserna räcker redan för att prova MDN:s interaktiva inköpslista.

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
python3.15 tests/real_sites.py --report .build/live-sites.json
```

De deterministiska testerna kör riktig Bee och QuickJS samt en lokal TLS-server. Sajttestet öppnar publika sidor i strikt läge, hybridläge och kompatibelt läge och redovisar varje utfall separat i JSON. På Mac provar byggkörningen också riktiga klick i det öppna appfönstret, mäter rutnätets två kolumner och försöker lägga till och ta bort en vara på MDN:s publika sida.

Prestandaprovet **python3.15 tests/bench_layout.py .build/hive-page** mäter arbetet från JSON-dokument till ritkommandon. Med två motorbinärer kontrollerar provet att ritkommandona blir identiska och varvar mätningarna mellan versionerna.
