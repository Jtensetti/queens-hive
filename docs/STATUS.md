# Queen’s Hive och Crownboard • 15 december 2026

[Senaste lokala provet och CI 137](results/frame-parallel-993ae21.json) på [993ae21](https://github.com/Jtensetti/queens-hive/commit/993ae214a1d8421a633f74373ea0658c10b75f03), [föregående ramprov](results/frame-paint-70c4d9d.json) och [tidigare bedömning](results/status-05ee629.md). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | [Mac-bilder i bygge 125](results/root-css-cd378d9.json) visar full bredd och 140 träffar på Apple Silicon och Intel. Hopplänkar, menyrad och kort avviker. Blind jämförelse saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | [993ae21](results/frame-parallel-993ae21.json) minskar ett syntetiskt kallt enbarnsfall med 40,95–46,31 % och ramens tilläggstid med 76,25–82,09 %. Provet saknar native-vy, verklig sajt och produktreferens; tid till användbar vy är fortfarande omätt. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | [CI 132:s markerade och senast jämförbara serie](results/frame-context-6272c58.json) klarade 3/5 kommunflöden. CI 137:s omärkta serie fullföljde bara Ystad med två skilda artiklar, Bakåt och ändrad sökning; Trelleborg gav resultat men ingen verifierad artikel. Serierna är inte direkt jämförbara. Båda Mac-arkitekturerna fullföljde det paketerade Trelleborgsflödet. Mojeek är fortsatt förval. |
| Q5 Säkerhet | Ö | Ö | Ö | Ö | Ö | Ö | Extern granskning, rättningar och oberoende omprov saknas. |
| Q6 Integritet | Ö | Ö | Ö | Ö | Ö | Ö | Jämför registrerad trafik, profiler, privat läge och radering. |
| Q7 Minne och energi | Ö | Ö | Ö | Ö | Ö | Ö | [Det separata procfs-provet](results/frame-parallel-993ae21.json) visar oförändrad stadig ramkostnad inom mätbrus men en 7 284 KiB större kort kall topp än baslinjen. Saknar hela processträdet för 1, 10 och 50 flikar samt energi. |
| Q8 Funktioner och media | Ö | Ö | Ö | Ö | Ö | Ö | CI 137 på Apple Silicon och Intel-Mac klarar lokal MP4, helskärm, paus, ±10 s, ljud, Escape, felstädning och publik MDN-video. Mät även textning, spår, bild-i-bild, återgång och övriga plattformar. |
| Q9 Tillgänglighet | Ö | Ö | Ö | Ö | Ö | Ö | Verifiera fokus och förstoring med användare av respektive hjälpmedel. |
| Q10 Plattformar | Ö | U | U | U | U | U | [CI 137](https://github.com/Jtensetti/queens-hive/actions/runs/49453282733) ger gröna körbara paket och bildartefakter för både Apple Silicon och Intel-Mac. Full motoranslutning och fysiska prov saknas på samtliga mål; Windows-, Linux-, iOS-, Android- och F-Droid-paket är inte verifierade. |
| Q11 Stabilitet | Ö | Ö | Ö | Ö | Ö | Ö | Kör 24 timmar, 1 000 flikbyten, avbruten uppdatering och profilåterställning. |

Mät mot bästa tillgängliga produkt på samma enhet. På Mac och iOS ingår Safari, på Windows Edge och på Android en särskild mätning med Vanadium på GrapheneOS. Ta med Chrome och Firefox per plattform. Varken dessa kompletta jämförelser eller jämförelser med övriga relevanta produkter i ELVA finns för de här byggena. Undvik att räkna en startbild från simulator som ett fysiskt prov.

## Crownboard

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 HTML och DOM | Ö | Ö | U | Ö | Ö | Ö | [Linux f1caed5](results/parsed-f1caed5.json) klarar 147/155 registrerade selektorfall mot tidigare 145/155. Referenserna klarar 166/166. Två fall med dubbla ID:n fungerar med DOMParser. XML, namnrymder och skuggträd återstår. |
| C2 Layout och grafik | U | Ö | Ö | Ö | Ö | Ö | [993ae21](results/frame-parallel-993ae21.json) överlappar kalla separata Bee-layouter för förälder och barn utan delad DOM, Realm, CSP eller nodnamnrymd. Mac-provet kontrollerar exakt 80 × 40 punkter, klippning och fortsatt föräldrainnehåll. Barnet är inert och CSS-beräknade ramdimensioner saknas. Bildprov 50 når 98 % på 0/81 par mot Chrome, 0/78 mot Chromium, 0/80 mot Firefox och 0/82 mot WebKit. |
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | [70c4d9d](results/frame-paint-70c4d9d.json) kör barnets initiala DOM och inline-JavaScript, målar resultatet och ordnar barnets `load` före förälderns `load`. Händelser, fokus, länkar, formulär, externa resurser och same-origin-API:er är avstängda. API-diagnostiken är 6/12; full Speedometer och Test262 saknas. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | Barnet återanvänder ett policygodkänt svar utan dubbel GET, har egen process, inga kakor eller WebStorage och monotont CSP. [993ae21](results/frame-parallel-993ae21.json) publicerar ingen spekulativ barnyta före godkänt föräldraresultat; dold paint- och föräldralayoutfel lämnar ingen exponerad delyta och kan återhämta sig. Externa barnresurser förblir blockerade. Oberoende granskning och jämförelser mot aktuella motparter saknas. |
| C5 Media | Ö | Ö | U | Ö | Ö | Ö | [Linuxprovet](results/benchmark-aa73f75.json) saknar MediaSource och videometoder i sidans DOM. Mät även HLS, spår och hårdvaruavkodning. |
| C6 Prestanda | Ö | Ö | U | Ö | Ö | Ö | Två omvända [frusna 31-parsserier](results/frame-parallel-993ae21.json) visar identisk utdata, 40,95–46,31 % lägre kall enbarnstid och 76,25–82,09 % lägre tilläggstid. Provet omfattar inte AppKit och är inget BrowserBench-prov. CI 137:s smala ID-uppslag var samtidigt 5,21× långsammare än Chrome 158, något sämre än föregående 4,87×. |
| C7 Resurser | Ö | Ö | U | Ö | Ö | Ö | [Det separata 31-parsprovet](results/frame-parallel-993ae21.json) ger 3 656 KiB stadig ramtilläggskostnad mot baslinjens 3 644 KiB, men kall topp ökar till 10 980 KiB mot 3 696 KiB: en regression på 7 284 KiB. RSS kan dubbelräkna delade sidor. Hela processträdet för 1, 10 och 50 flikar samt energi saknas. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | [993ae21](results/frame-parallel-993ae21.json) klarar 686/686 lokala tester, 37/37 riktade animations-, ram- och navigeringsprov, 115/115 låsta URL-fall och jQuery 3.7.1. CI 137 upprepar 686/686, WPT och jQuery på Linux samt native ram-, video-, sök- och navigeringsprov på både Apple Silicon och Intel-Mac. Två WPT-ramfiler, långprov och övriga målplattformar saknas. |

[Försöksserier och kontrollsummor för 05ee629](results/structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.

### Nästa sökprov

I en lokal återspelning av Lund uppgick skriptkoden till 1 441 805 byte fram till och med den tjugoförsta externa skripttaggen, före de sista inställningarna. Skriptbudgeten var 1 048 576 byte. Att hoppa över en stor källa gav fortfarande noll träffar. Ett diagnostiskt urval på 1 044 685 byte kom till en CORS-förfrågan med OPTIONS men uteslöt andra bibliotek. Det sparade underlaget saknade svar på OPTIONS. Urvalet har inte införts. Mät nästa försök med ordinarie behörighetskontroller, alla beroenden och två öppnade artiklar. Behåll Mojeek som förval och byt bara när användaren väljer det.
