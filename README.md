# Queen’s Hive

På en ny flik kan du börja skriva direkt. Tryck på retur för att öppna en webbadress eller söka med Mojeek. Välj Qwant, DuckDuckGo eller Google i adressfältet eller under **Navigering → Välj sökmotor**. Varje Mac-profil sparar sitt val. Sökord skickas först när du bekräftar sökningen. **⌘L** visar fältet mitt i fönstret även när du läser en sida. Tryck på **Esc** för att stänga det.

Om en söktjänst nekar åtkomst eller kräver verifiering, klicka på **Välj en annan sökmotor…** på Mac. Frågan finns kvar för redigering. Du bestämmer om och när den ska skickas igen. Vid omdirigering visar adressfältet adressen till sidan du ser. Bakåt och Framåt skickar inte om en sökning som stoppats av HTTP 403, HTTP 429 eller ett identifierat verifieringskrav.

[Windows, Linux, Android och iOS](ports/README.md) har separata försöksversioner för att läsa text och följa länkar. Mac-appen använder Crownboard och har fler funktioner.

[Queens Hive ska vara bäst – delmål, mätningar och återstående arbete](docs/MAL.md)

**Video på Mac**

Klicka på videon för att spela på sidan. **F** växlar helskärm, mellanslag spelar eller pausar, piltangenterna hoppar tio sekunder och **M** växlar ljudet. **Esc** återgår till sidan eller stänger spelaren. Små videor och direkta MP4-adresser öppnas i helskärm. QH hämtar filen anonymt först vid uppspelning och tar bort den när spelaren stängs. Stödet gäller MP4 upp till 32 MiB från samma ursprung när sidans policy tillåter det. [Prova på MDN](https://mdn.github.io/learning-area/html/multimedia-and-embedding/video-and-audio-content/extra-video-features.html).

![Ny flik i Queen’s Hive](docs/start.png)

## Kör på Mac

För att testa den här grenen, välj processor under [Aktuella testbyggen](ports/README.md#aktuella-testbyggen). Den senaste utgåvan kan vara äldre. Hämta [Queen’s Hive för Apple Silicon](https://github.com/Jtensetti/queens-hive/releases/latest/download/QueensHive-mac-arm64.zip) eller [Intel](https://github.com/Jtensetti/queens-hive/releases/latest/download/QueensHive-mac-x86_64.zip). Packa upp **en** zip-fil och öppna **QueensHive.app**. Python, OpenSSL, Bee och QuickJS medföljer. Bygget är ad hoc-signerat och saknar Apple-notarisering.

## Arbetsytan på Mac

Med **⌘L** kan du skriva en adress direkt. Skriv `@namn` för att söka bland flikar eller `:kommando` för att filtrera verktyg. Under **Navigering** finns kortkommandon och motortest.

På en ny flik syns navigeringen direkt. När du läser en sida fyller den fönstret. För pekaren till vänsterkanten för flikarna eller till överkanten för navigeringen. **⌘⌥S** fäster flikfältet bredvid sidan. Standardstartsidan genereras av Crownboard när appen byggs. Nya flikar delar den lokala sidmodellen utan egna dokumentprocesser tills du navigerar eller kör skript. Egna sparade startstilar och skript använder den vanliga dokumentprocessen. Menyn **Arbetsyta** och kommandon som **:profil** och **:skript** ger åtkomst från tangentbordet.

| Funktion | Användning |
| --- | --- |
| **⌘⌥P** Profiler | Skapa en lokal profil eller öppna den med Touch ID eller Mac-lösenordet. Vid omstart börjar appen i Gäst. Profilbyte och låsning avslutar den tidigare sessionen. |
| **⌘⌥V** Lösenordsvalv | Spara, välj, fyll i och ta bort konton. Lösenorden finns i macOS-nyckelringen per profil och HTTPS-ursprung. Sparande kräver bekräftelse. |
| **⌘⌥J** Skript och sidstil | Kör JavaScript en gång eller spara JavaScript och CSS till den aktuella webbplatsen i profilen. Sidskripten körs i Crownboards begränsade dokumentprocess. Egna skript är spärrade på sidor med CSP. |
| **Ändra utseende** | Välj mellan fem accentfärger, kompakt flikfält och blockering av JavaScript på webben. Blockeringen gäller även egna skript på webbsidor från nästa laddning. Redan öppna dokument behåller sitt läge. Zoom styrs per flik med ⌘+ och ⌘−. |

Vanliga HTML-formulär kan skicka GET eller URL-kodad POST till samma HTTPS-ursprung. Lösenordsfält är maskerade. Cookies hanteras per ursprung och sökväg i den aktiva profilen och töms vid låsning, profilbyte och avslut. Profiler och valv är lokala. Enhetssynk och inloggning med Google eller Bitwarden ingår ännu inte.

Webbplatser kan komma ihåg val i den öppna fliken. Mac-appen håller både `localStorage` och `sessionStorage` i minnet, separat för varje flik och HTTPS-ursprung. Uppgifterna försvinner när du stänger fliken, låser eller byter profil eller avslutar appen. Varje flik kan spara uppgifter för 16 ursprung. När den gränsen passeras rensas uppgifterna för det som varit oanvänt längst.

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

| Fungerar i 0.5 | Omfattning |
| --- | --- |
| JavaScript | Klassiska inline-skript, skript från samma ursprung, fristående moduler, en begränsad closure av statiska relativa modulimporter och Promise-jobb. `AbortController` kan ta bort väntande anrop ur JavaScript-kön och hindra sena svar från att användas. En överföring som redan har lämnats till värdprocessen kan fortsätta. Efter HTML-inläsningen körs vanliga skript först och därefter uppskjutna skript före DOMContentLoaded. `fetch` stöder GET och POST med formulär- eller JSON-sträng. En minimal asynkron `XMLHttpRequest`-fasad stöder samma metoder, text och JSON. Same-origin kan använda profilens kakor. Cross-origin kräver sidans exakta `connect-src`, anonym CORS och vid behov lyckad preflight; kakor och credentialed CORS är stängda. Endast `Accept`, `Authorization` och två avgränsade `Content-Type` tillåts. Gränsen är gemensamt 16 anrop per dokument, 64 KiB per kropp, 256 KiB uppladdning, 256 KiB per svar och 1 MiB svarsdata. |
| Webblagring | Tillfällig lagring med nycklar och värden i strängform. Högst 128 poster och totalt 16 384 UTF-16-kodenheter per lagringsyta och ursprung. Inga händelser mellan flikar. Vid omdirigering till ett annat ursprung får det nya dokumentet tomma ytor som bara gäller i dokumentet. |
| DOM och interaktion | `innerWidth`, `matchMedia` för breddvillkor och händelser för storleksändring. `getElementsByClassName` och `getElementsByTagName` uppdateras när element ändras eller flyttas. `querySelectorAll` ger ett fast resultat. Indexerade id-uppslag, `DocumentFragment`, infogning, flytt och ersättning av noder. `querySelector`, `matches` och `closest` förstår bland annat attribut, selektorlistor, barn, ättlingar, `:scope`, `:not()`, `:is()` och `:where()`. `MutationObserver` kan följa ändringar i barnlistor, text och attribut i dokumentet. Skript kan ändra text, attribut, klasser och stil. Klick med händelsebubbling, fångstfas och avbruten länknavigering. Webbkomponenter kan klona mallar, skriva enkla textfragment med markeringar och rulla till resultat med `scrollIntoView`. Ändringar i text- och sökfält lämnas till sidan vid nästa aktivering av ett klickmål. |
| CSS | `CSS.supports` känner igen en delmängd av deklarationer för CSS-variabler, färger och visningssätt. Tagg-, klass-, id- och universalselektorer, sammansatta selektorer och kedjor med upp till åtta led med mellanslag eller barnkombinator. Enkla breddvillkor i `@media`, regler inuti `@layer` i källordning, enkla rotvariabler och vissa kompilerade Tailwind-klasser. Begränsat stöd för textstil, synlighet och blockflöde. |
| Grid och flex | Spår i hela procent och fasta spår i `px` kan blandas med `fr`, `minmax(0, Nfr)` och fast repetition av ett spårmönster med `repeat`. Spårbredderna använder heltal. Flexrad med positiva heltalsvikter eller lika breda kolumner, samt flexkolumn. Nästlade layouter och mellanrum i px. |
| Dokument och resurser | HTTPS, omdirigeringar, text, länkar, rubriker, listor och PNG/JPEG/GIF/WebP. Upp till 4 MiB per dokument. Mac-appen kan även visa bakgrundsbilder, enkla SVG-banor och bildmasker. Bilder från motsvarande värd med eller utan www kan hämtas anonymt. Externa stilmallar och bilder hämtas från sidans eget HTTPS-ursprung under flikens TLS-profil. Ett klassiskt skript från ett annat ursprung kan hämtas utan kakor endast när varje CSP uttryckligen tillåter dess exakta HTTPS-värd och sökväg. |
| Flikar | Separat historik, zoom och TLS-läge i minnet. Vid `history.replaceState` kan ett dokument uppdatera den aktuella adressen inom samma HTTPS-ursprung. Bakåt och Framåt laddar om sparade adresser. Sidans egna tillståndsobjekt sparas inte vid omladdning. |

QuickJS körs med minnes-, stack- och tidsgränser i en separat process med macOS-sandlåda eller Linux seccomp. På sidor med Content Security Policy (CSP) måste alla mottagna policyer tillåta varje skriptelement. Crownboard stöder två begränsade vägar: samma giltiga nonce eller en uttrycklig källa med `self`, exakt HTTPS-värd och en avgränsad sökväg. Kontrollsumma verifieras när elementet anger SRI. Cross-origin tillåts endast för klassiska skript utan `crossorigin` eller SRI, hämtas utan tredjepartskakor och stoppas av begränsande CORP. Moduler över ursprungsgränsen är stängda. Okända direktiv och CSP i ett meta-element kan stoppa skript. Egna användarskript körs aldrig på sidor med CSP. För godkända skript spärras kodgenerering från strängar och händelseattribut. Sidans egna hämtningar prövas per mål mot varje effektiv `connect-src` eller `default-src`. Cross-origin kräver dessutom korrekt CORS-svar med dokumentets ursprung; JSON och `Authorization` utlöser en credentialless preflight inom samma deadline och budget. Stödet omfattar en delmängd av CSP, Fetch, CORS och XHR. [QuickJS](https://bellard.org/quickjs/)

Före exekvering kan en separat, sandlådad och parse-only QuickJS-process upptäcka direkta statiska literalimporter med `./` eller `../`. Värden hämtar deras transitiva closure i deterministisk bredd-först-ordning, enbart från dokumentets HTTPS-ursprung och bara när alla aktiva CSP-policyer medger adressen. Beroenden följer aldrig omdirigeringar; som andra same-origin-resurser använder de profilens kakburk. Bare imports, absoluta sökvägar, importkartor, importattribut, dynamiska importer, fragment, percentkodning och traversal ovanför ursprungsroten utökar inte grafen. Samtliga godkända beroenden registreras innan någon rotmodul exekveras, men körs inte som egna toppnivåmoduler. Delade beroenden och cykler dedupliceras per dokument.

Closure, vanliga externa skript och rotmoduler delar samma högst 24 adresser och 3 MiB accepterade representationer. Varje adress reserverar 128 KiB. En modul eller ett vanligt externt skript får, i dokumentordning, återanvända tidigare färdiga adressers outnyttjade utrymme upp till 1 MiB per fil. Ett klassiskt SRI-skript behåller 384 KiB och ett klassiskt skript som enbart tillåts av en CSP-källa 128 KiB. Registrerade modulberoenden och exekverad källkod får tillsammans vara högst 1 MiB. För ett oframat svar kan storlekskontrollen läsa en extra valideringsbyte; den accepteras, lagras eller körs aldrig.

Om de sista importerna inte ryms väljer Crownboard mellan breddordningen och två förslag som prioriterar grupper med få kvarvarande beroenden. Fler kompletta grupper av kända importer vinner. Vid lika antal prioriteras redan hämtad kod över grundreservationen, sedan ursprungsordningen. Det kan tränga undan andra moduler. Nya beroenden eller nätfel kan fortfarande hindra körning.

På en sida med CSP kan högst åtta enkla `var`-deklarationer per block läsas som JSON-objekt om varje tillämplig skriptlista uttryckligen medger `'unsafe-inline'` utan nonce, hash eller `'strict-dynamic'`. Hela blocket valideras som data före överföring till skriptprocessen. För sidans egna API-anrop stöds även `X-API-Key` och `X-<namn>-API-Key` med ett enkelt alfanumeriskt namn. Mellan ursprung krävs godkänd CORS-förfrågan i förväg utan kakor eller nyckelvärde. Omdirigeringar med sådana nycklar stoppas även inom samma ursprung.

För bredare vardagsbruk återstår bland annat federerad inloggning, beständiga sessionscookies, filer och flerdelade formulär, credentialed CORS, exponerade svarshuvuden och strömmande Fetch/XHR, dynamiska importer, importkartor, importattribut, HTML-standardens felåterhämtning, CSS-boxmodellen, fler mediefrågor, fullständig flex/grid, strömmad video och undertexter. På MDN:s inköpslista går det att lägga till och ta bort varor. MDN:s superhjältesida kan hämta sin JSON-fil och skapa tre kort i DOM.

## TLS

| Flikläge | Tillåtna nyckelutbyten |
| --- | --- |
| Strikt | Endast SecP384r1MLKEM1024, med TLS_AES_256_GCM_SHA384 |
| Hybrid | Även X25519MLKEM768 |
| Kompatibelt, förvalt på Mac | Även X25519 och secp256r1. Tillåter också TLS 1.2 med ECDHE och AEAD. |

Vid misslyckad förhandling kan du välja **Välj anslutning för fliken** och sedan prova ett annat läge. Knappen visas inte vid certifikatfel. Menyn **Anslutning** byter läge för den aktuella fliken. Under **Arbetsyta → Ändra utseende** kan varje profil välja läge för nya flikar. Ett misslyckat försök ändrar aldrig läget automatiskt. Varje omdirigering kräver HTTPS, certifikatkedja, rätt värdnamn och samma valda profil. PQ-egenskapen gäller nyckelutbytet. Certifikatens signaturer kan vara klassiska. [OpenSSL-grupper](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [Python ssl](https://docs.python.org/3.15/library/ssl.html)

## Testa

```sh
sh scripts/build-engine
python3.15 -m unittest discover -s tests -v
python3.15 tests/real_sites.py --report .build/live-sites.json
```

De deterministiska testerna använder Bee, QuickJS och en lokal TLS-server. Sajttestet öppnar åtta adresser under alla tre TLS-profilerna, däribland Trelleborg med och utan www. I kompatibelt läge måste alla sidkontroller gå igenom. På Mac kontrolleras även kolumngeometri i fönstret, klick i MDN:s inköpslista och de tre korten på MDN:s superhjältesida.

**Prestanda.** Med Git, Python 3.15, `time` och Chrome installerade kör `PYTHON=python3.15 CHROME=google-chrome sh scripts/bench-engine` hela jämförelsen efter `sh scripts/build-engine`. Provet bygger Crownboard 0.3.1 med samma Bee-version. Det varvar elva mätningar per motor på samma indata och redovisar median för layout­tid och CPU-tid samt högsta uppmätta processminne. På flödet med 453 noder ska layouten ta minst 25 procent kortare tid, ge samma ritkommandon och använda högst 5 procent mer toppminne. Tre sidkopior mäts också. Ett separat prov jämför `getElementById` med Chrome på samma maskin. JSON-rapporterna finns i byggkörningens artefakter.

### Kontroll av helskärm och sidåtergivning

Mac-testet öppnar trelleborg.se, växlar till helskärm och jämför skärmens bredd med fönstrets, rullningsvyns och sidans bredd. Det kontrollerar även sökfältets placering och att sidan går att rulla. En webbplats kan själv begränsa bredden på enskilda delar.

Arbetsflödet `visual.yml` jämför 100 adresser vid 1280 × 800 mot Chrome, Chromium, Firefox och WebKit. Referensmotorerna används bara i tester. En synlig sida kan fortfarande sakna funktioner. Mac-vyn tolkar vissa återkommande sidstrukturer, men saknar full CSS-layout och stöd för många JavaScript-komponenter. Ett enkelt GET-formulär kan exempelvis skicka en sökning även när resultatsidan kräver skript som motorn inte klarar.
