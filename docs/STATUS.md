# Queen’s Hive och Crownboard • 15 december 2026

[Senaste lokala provet och CI 141](results/frame-static-css-25a9709.json) på [25a9709](https://github.com/Jtensetti/queens-hive/commit/25a97099ad6aa0f9b68b116b8082645d16e98b22), [senaste fasta bild-CI](results/frame-static-css-25a9709.json) på föräldern 84d0048 och [föregående prestandaprov](results/frame-pipe-e8c2f30.json). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | Bild-CI 51 fullföljde korpusen men styrker en stor förlust: exempelvis nådde Trelleborg 4,55 % likhet mot Chrome. En grön körning är alltså inte visuell paritet. Blind UI-jämförelse saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | [e8c2f30](results/frame-pipe-e8c2f30.json) tar bort värdens tillfälliga executortråd och minskar ramens syntetiska kalla tilläggstid med 32,68–47,38 % mot föregående väg i två omvända 101-parsserier; p95 minskar 30,66–54,76 %. Provet saknar native-vy, verklig sajt och produktreferens; tid till användbar vy är fortfarande omätt. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | [CI 132:s markerade och senast jämförbara serie](results/frame-context-6272c58.json) klarade 3/5 kommunflöden. CI 140 fullföljde Macens paketerade Trelleborgsflöde på båda arkitekturerna, men Linuxprovet öppnade inget verifierat resultat i Lund eller Helsingborg. Mojeek är fortsatt förval. |
| Q5 Säkerhet | Ö | Ö | Ö | Ö | Ö | Ö | [25a9709](results/frame-static-css-25a9709.json) håller statisk barn-CSS credentialless, CSP-bunden, utan redirect och inom dokumentets tak. Granskningen fann och rättade inert `base`-, meta-CSP- och inline-style-auktoritet. Extern helhetsgranskning och oberoende omprov saknas. |
| Q6 Integritet | Ö | Ö | Ö | Ö | Ö | Ö | Jämför registrerad trafik, profiler, privat läge och radering. |
| Q7 Minne och energi | Ö | Ö | Ö | Ö | Ö | Ö | [Det skärpta procfs-provet](results/frame-pipe-e8c2f30.json) visar att summerad RSS dubbelräknade delade programsidor: kall PSS-kostnad är 4 474 KiB och 2 629 KiB över den sekventiella baslinjen, inte RSS-skillnaden 7 056 KiB. Den nya vägen löser alltså inte minnestoppen. Hela processträdet för 1, 10 och 50 flikar samt energi saknas. |
| Q8 Funktioner och media | Ö | Ö | Ö | Ö | Ö | Ö | CI 137 på Apple Silicon och Intel-Mac klarar lokal MP4, helskärm, paus, ±10 s, ljud, Escape, felstädning och publik MDN-video. Mät även textning, spår, bild-i-bild, återgång och övriga plattformar. |
| Q9 Tillgänglighet | Ö | Ö | Ö | Ö | Ö | Ö | Verifiera fokus och förstoring med användare av respektive hjälpmedel. |
| Q10 Plattformar | Ö | U | U | U | U | U | [CI 141](results/frame-static-css-25a9709.json) gav gröna körbara paket och helskärmsartefakter för både Apple Silicon och Intel-Mac. Full motoranslutning och fysiska prov saknas på samtliga mål; Windows-, Linux-, iOS-, Android- och F-Droid-paket är inte verifierade. |
| Q11 Stabilitet | Ö | Ö | Ö | Ö | Ö | Ö | Kör 24 timmar, 1 000 flikbyten, avbruten uppdatering och profilåterställning. |

Mät mot bästa tillgängliga produkt på samma enhet. På Mac och iOS ingår Safari, på Windows Edge och på Android en särskild mätning med Vanadium på GrapheneOS. Ta med Chrome och Firefox per plattform. Varken dessa kompletta jämförelser eller jämförelser med övriga relevanta produkter i ELVA finns för de här byggena. Undvik att räkna en startbild från simulator som ett fysiskt prov.

## Crownboard

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 HTML och DOM | Ö | Ö | U | Ö | Ö | Ö | [Linux f1caed5](results/parsed-f1caed5.json) klarar 147/155 registrerade selektorfall mot tidigare 145/155. Referenserna klarar 166/166. Två fall med dubbla ID:n fungerar med DOMParser. XML, namnrymder och skuggträd återstår. |
| C2 Layout och grafik | U | Ö | Ö | Ö | Ö | Ö | [25a9709](results/frame-static-css-25a9709.json) målar aktiv inline- och extern CSS i det första statiska barnet med isolerad, klippt layout. Scriptade barn är avsiktligt ostylade. Bild-CI 51 är fortsatt en tydlig förlust; Trelleborg nådde 4,55 % likhet mot Chrome. |
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | Statiska barn kan nu använda aktiv CSS, men varje barn med inline-JavaScript eller handler förlorar all stilauktoritet före körning. Händelser, fokus, länkar, formulär, externa skript, bilder och same-origin-API:er är avstängda. API-diagnostiken är 6/12; full Speedometer och Test262 saknas. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | [25a9709](results/frame-static-css-25a9709.json) använder credentialless same-origin-HTTPS, CSP, ingen redirect, `text/css` och samma 16-anrops-, 1 MiB- och tvåsekunderstak som ramdokumentet. Inert `base`, meta-CSP och inline-style saknar auktoritet. Externa barnskript, bilder, underresurser och nästlade ramar förblir blockerade. Oberoende helhetsgranskning saknas. |
| C5 Media | Ö | Ö | U | Ö | Ö | Ö | [Linuxprovet](results/benchmark-aa73f75.json) saknar MediaSource och videometoder i sidans DOM. Mät även HLS, spår och hårdvaruavkodning. |
| C6 Prestanda | Ö | Ö | U | Ö | Ö | Ö | [e8c2f30](results/frame-pipe-e8c2f30.json) minskade föregående vägs syntetiska kalla ramtillägg. [25a9709 mot 84d0048](results/frame-static-css-25a9709.json) byter tecken med körordningen: möjlig försämring +14,50 % median/+7,75 % p95, omvänd serie −28,17/−30,02 %. Ingen förändring är styrkt. CI 140:s smala ID-uppslag var 5,08× långsammare än Chrome 158. |
| C7 Resurser | Ö | Ö | U | Ö | Ö | Ö | [25a9709:s 31-parsprov](results/frame-static-css-25a9709.json) gav oförändrad stadig PSS/USS mot 84d0048 och +20 KiB kall PSS, medan RSS/USS sjönk. Ingen förändring är styrkt. Den direkta rörvägens kalla PSS ligger fortfarande 2 629 KiB över sekventiell baslinje. Hela processträdet för 1, 10 och 50 flikar samt energi saknas. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | [25a9709](results/frame-static-css-25a9709.json) klarar 706/706 lokala tester och 53/53 fokuserade ram-, stil-, navigerings- och förfrågningsprov. CI 141 upprepar 706/706, 115/115 URL-fall, jQuery och båda Mac-jobben. Två WPT-ramfiler, långprov och övriga målplattformar återstår. |

[Försöksserier och kontrollsummor för 05ee629](results/structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.

### Nästa sökprov

I en lokal återspelning av Lund uppgick skriptkoden till 1 441 805 byte fram till och med den tjugoförsta externa skripttaggen, före de sista inställningarna. Skriptbudgeten var 1 048 576 byte. Att hoppa över en stor källa gav fortfarande noll träffar. Ett diagnostiskt urval på 1 044 685 byte kom till en CORS-förfrågan med OPTIONS men uteslöt andra bibliotek. Det sparade underlaget saknade svar på OPTIONS. Urvalet har inte införts. Mät nästa försök med ordinarie behörighetskontroller, alla beroenden och två öppnade artiklar. Behåll Mojeek som förval och byt bara när användaren väljer det.
