# Queen’s Hive och Crownboard • 15 december 2026

[CI 162](https://github.com/Jtensetti/queens-hive/actions/runs/49516964077) och [dess fullständiga protokoll](results/navigation-search-0bd345a.json) gäller [0bd345a](https://github.com/Jtensetti/queens-hive/commit/0bd345a17fe821c1d2c5d11a3de9723fc265c167). Tidigare bild- och säkerhetsprov finns i [d6981f4](results/video-posters-d6981f4.json) och [4b6ef5e](results/frame-csp-wire-4b6ef5e.json). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | Bildprov 54 fångade 84/100 sidor mot 85/100 i prov 52. 0/82 par mot Chrome nådde 98 % likhet. Blind jämförelse av appens gränssnitt saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | [e8c2f30](results/frame-pipe-e8c2f30.json) tar bort värdens tillfälliga executortråd och minskar ramens syntetiska kalla tilläggstid med 32,68–47,38 % mot föregående väg i två omvända 101-parsserier; p95 minskar 30,66–54,76 %. Provet saknar native-vy, verklig sajt och produktreferens; tid till användbar vy är fortfarande omätt. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | CI 162 klarade hela resan i Trelleborg, Lund, Helsingborg och Ystad (4/5). Lund gav 9 dynamiska träffar, artikel, Bakåt, 6 träffar för nästa fråga och en annan artikel; den andra frågan loggade fyra lyssnarfel. Malmö fick timeout före TLS. DuckDuckGo klarade leverantörsflödet. Mojeek är förvalt men gav 403; Qwant och Google gav inga verifierade träffar. |
| Q5 Säkerhet | Ö | Ö | Ö | Ö | Ö | Ö | [0bd345a](results/navigation-search-0bd345a.json) binder dynamisk andrasökning till exakt verifierat fält och begränsar automatisk dokumentnavigation till synkrona värdklick med ny HTTPS- och credentialskontroll. Uppstart, timer och Promise får ingen klickrättighet. Tidigare CSP-skydd kvarstår. Extern helhetsgranskning och oberoende omprov saknas. |
| Q6 Integritet | Ö | Ö | Ö | Ö | Ö | Ö | Jämför registrerad trafik, profiler, privat läge och radering. |
| Q7 Minne och energi | Ö | Ö | Ö | Ö | Ö | Ö | [Det skärpta procfs-provet](results/frame-pipe-e8c2f30.json) visar att summerad RSS dubbelräknade delade programsidor: kall PSS-kostnad är 4 474 KiB och 2 629 KiB över den sekventiella baslinjen, inte RSS-skillnaden 7 056 KiB. Den nya vägen löser alltså inte minnestoppen. Hela processträdet för 1, 10 och 50 flikar samt energi saknas. |
| Q8 Funktioner och media | Ö | Ö | Ö | Ö | Ö | Ö | CI 162 på Apple Silicon och Intel-Mac klarade MP4 i helskärm, paus, ±10 s, ljud av, Escape och 21 bilder per arkitektur. YouTube och Vimeo saknar verifierad uppspelning. Textning, spår, bild-i-bild och återgång återstår. |
| Q9 Tillgänglighet | Ö | Ö | Ö | Ö | Ö | Ö | Verifiera fokus och förstoring med användare av respektive hjälpmedel. |
| Q10 Plattformar | Ö | U | U | U | U | U | [CI 162](https://github.com/Jtensetti/queens-hive/actions/runs/49516964077) gav gröna Intel- och Apple-Silicon-paket med 781 tester vardera. Windows, Linux, iOS, Android och F-Droid saknar motsvarande aktuell produktkandidat och fysiska prov. |
| Q11 Stabilitet | Ö | Ö | Ö | Ö | Ö | Ö | Kör 24 timmar, 1 000 flikbyten, avbruten uppdatering och profilåterställning. |

Mät mot bästa tillgängliga produkt på samma enhet. På Mac och iOS ingår Safari, på Windows Edge och på Android en särskild mätning med Vanadium på GrapheneOS. Ta med Chrome och Firefox per plattform. Varken dessa kompletta jämförelser eller jämförelser med övriga relevanta produkter i ELVA finns för de här byggena. Undvik att räkna en startbild från simulator som ett fysiskt prov.

## Crownboard

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 HTML och DOM | Ö | Ö | U | Ö | Ö | Ö | [Linux f1caed5](results/parsed-f1caed5.json) klarar 147/155 registrerade selektorfall mot tidigare 145/155. Referenserna klarar 166/166. Två fall med dubbla ID:n fungerar med DOMParser. XML, namnrymder och skuggträd återstår. |
| C2 Layout och grafik | U | Ö | Ö | Ö | Ö | Ö | Bildprov 54 nådde 98 % i 0/82 par mot Chrome, 0/77 mot Chromium, 0/83 mot Firefox och 0/81 mot WebKit. Trelleborg låg på 4,55 % mot Chrome. [Begränsningarna för ramar och CSS](results/frame-csp-wire-4b6ef5e.json) kvarstår. |
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | Kandidaten stöder parserns `currentScript`, `insertAdjacentElement`, `compareDocumentPosition`, privatbegränsad `screen` samt `location.href`, `assign`, `window.location` och `document.location`. Lunds Cludo-flöde fungerar, men andra frågan ger fyra lyssnarfel. Full Speedometer, Test262 och WPT saknas. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | Värden återvaliderar URL, HTTPS, credentials och längd efter sidans tilldelning; asynkron kod kan inte ärva klickauktoritet. CSP-skydden från 4b6ef5e kvarstår. Kompatibelt TLS-läge klarade 8/8, hybrid 6/8 och strikt 0/8; oberoende helhetsgranskning saknas. |
| C5 Media | Ö | Ö | U | Ö | Ö | Ö | Crownboard återgav förhandsbilden, dolde reservtexten och skickade ingen filmbegäran före klick i MDN-provet. [MediaSource och videometoder i sidans DOM](results/benchmark-aa73f75.json) saknas. Prova även HLS, spår och hårdvaruavkodning. |
| C6 Prestanda | Ö | Ö | U | Ö | Ö | Ö | CI 162 var 28,1 % snabbare än låst referens för feed och 24,2 % för Hacker News med samma renderhash. MDN Grid var 27,1 % långsammare och använde 14,8 % mer toppminne. DOM-ID tog 380,5 ns mot Chrome 158:s 75,0 ns, alltså 5,07 gånger längre. |
| C7 Resurser | Ö | Ö | U | Ö | Ö | Ö | MDN-provet gav +1 600 KiB i median för värdprocessens högsta RSS. [Tidigare mätning av hela processträdet](results/frame-pipe-e8c2f30.json) visar 2 629 KiB högre kall PSS än sekventiell baslinje. Upprepa för 1, 10 och 50 flikar och mät energi. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | CI 162 klarade 781/781 tester på Linux, Intel-Mac och Apple Silicon, 115/115 låsta URL-fall samt jQuery. Dynamisk formsökning har negativa fall för POST, annat ursprung, dubbla fält och same-name-lockbete. Full WPT, långprov och övriga målplattformar återstår. |

[Försöksserier och kontrollsummor för 05ee629](results/structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.

### Nästa sökprov

CI 162 körde Lunds ordinarie beroendekedja och sidans egna formulär utan domänregel: 9 dynamiska träffar, öppnad artikel, Bakåt, 6 säkra träffar för nästa fråga och en annan artikel. Första frågan gav noll fel; den andra gav fyra lyssnarfel och förblir en kompatibilitetslucka. Malmö återstår efter timeout i anslutningsfasen. Behåll Mojeek som förval och byt bara när användaren väljer det; leverantörens 403 får inte kringgås.
