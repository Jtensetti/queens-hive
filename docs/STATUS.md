# Queen’s Hive och Crownboard • 15 december 2026

[CI 144 och bildprov 54](results/video-posters-d6981f4.json) på [d6981f4](https://github.com/Jtensetti/queens-hive/commit/d6981f461f2f27fe2fff17068bfc5451a433c524), [CI 142 och bildprov 52](results/frame-csp-wire-4b6ef5e.json) på [4b6ef5e](https://github.com/Jtensetti/queens-hive/commit/4b6ef5e7098624394dd048e5032dc385e7cdb239) samt [föregående prestandaprov](results/frame-pipe-e8c2f30.json). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | Bildprov 54 fångade 84/100 sidor mot 85/100 i prov 52. 0/82 par mot Chrome nådde 98 % likhet. Blind jämförelse av appens gränssnitt saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | [e8c2f30](results/frame-pipe-e8c2f30.json) tar bort värdens tillfälliga executortråd och minskar ramens syntetiska kalla tilläggstid med 32,68–47,38 % mot föregående väg i två omvända 101-parsserier; p95 minskar 30,66–54,76 %. Provet saknar native-vy, verklig sajt och produktreferens; tid till användbar vy är fortfarande omätt. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | CI 144 med flikhistorik klarade Trelleborg, Helsingborg och Ystad (3/5). Malmö fick timeout i första provet. Lund nådde skriptgränsen. Lokala frågeprov i läsläget gick igenom för alla fyra leverantörer. Mojeek är förvalt. Liveprovet i [CI 142](results/frame-csp-wire-4b6ef5e.json) gav 403 för Mojeek. |
| Q5 Säkerhet | Ö | Ö | Ö | Ö | Ö | Ö | [4b6ef5e](results/frame-csp-wire-4b6ef5e.json) gör barnets CSP-logg monoton och prototypoberoende, kräver exakt nodidentitet för CSS och stänger förbjuden stil före sidkod och geometri. Två adversariala granskningar stängde nio gränsfel. Extern helhetsgranskning och oberoende omprov saknas. |
| Q6 Integritet | Ö | Ö | Ö | Ö | Ö | Ö | Jämför registrerad trafik, profiler, privat läge och radering. |
| Q7 Minne och energi | Ö | Ö | Ö | Ö | Ö | Ö | [Det skärpta procfs-provet](results/frame-pipe-e8c2f30.json) visar att summerad RSS dubbelräknade delade programsidor: kall PSS-kostnad är 4 474 KiB och 2 629 KiB över den sekventiella baslinjen, inte RSS-skillnaden 7 056 KiB. Den nya vägen löser alltså inte minnestoppen. Hela processträdet för 1, 10 och 50 flikar samt energi saknas. |
| Q8 Funktioner och media | Ö | Ö | Ö | Ö | Ö | Ö | CI 144 på Apple Silicon och Intel-Mac klarade MP4 i helskärm, paus, ±10 s i ett längre klipp och klick på förhandsbild med ett tabbstopp per video. YouTube och Vimeo saknar verifierad uppspelning. Textning, spår, bild-i-bild och återgång återstår. |
| Q9 Tillgänglighet | Ö | Ö | Ö | Ö | Ö | Ö | Verifiera fokus och förstoring med användare av respektive hjälpmedel. |
| Q10 Plattformar | Ö | U | U | U | U | U | [CI 144](https://github.com/Jtensetti/queens-hive/actions/runs/49484282297) gav båda Mac-paketen. [Windows, Linux och Android](https://github.com/Jtensetti/queens-hive/actions/runs/49340702993) samt [iOS](https://github.com/Jtensetti/queens-hive/actions/runs/49340415849) har äldre läslägen. Full motor, fysiska prov och oberoende F-Droid-bygge saknas där. |
| Q11 Stabilitet | Ö | Ö | Ö | Ö | Ö | Ö | Kör 24 timmar, 1 000 flikbyten, avbruten uppdatering och profilåterställning. |

Mät mot bästa tillgängliga produkt på samma enhet. På Mac och iOS ingår Safari, på Windows Edge och på Android en särskild mätning med Vanadium på GrapheneOS. Ta med Chrome och Firefox per plattform. Varken dessa kompletta jämförelser eller jämförelser med övriga relevanta produkter i ELVA finns för de här byggena. Undvik att räkna en startbild från simulator som ett fysiskt prov.

## Crownboard

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 HTML och DOM | Ö | Ö | U | Ö | Ö | Ö | [Linux f1caed5](results/parsed-f1caed5.json) klarar 147/155 registrerade selektorfall mot tidigare 145/155. Referenserna klarar 166/166. Två fall med dubbla ID:n fungerar med DOMParser. XML, namnrymder och skuggträd återstår. |
| C2 Layout och grafik | U | Ö | Ö | Ö | Ö | Ö | Bildprov 54 nådde 98 % i 0/82 par mot Chrome, 0/77 mot Chromium, 0/83 mot Firefox och 0/81 mot WebKit. Trelleborg låg på 4,55 % mot Chrome. [Begränsningarna för ramar och CSS](results/frame-csp-wire-4b6ef5e.json) kvarstår. |
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | Snapshot och CSP-logg kan inte längre förfalskas via sidans objekt- och arrayprototyper. Scriptade barn förblir helt ostylade; händelser, fokus, externa skript, bilder och same-origin-API:er är stängda. API-diagnostiken är 6/12; full Speedometer och Test262 saknas. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | [4b6ef5e](results/frame-csp-wire-4b6ef5e.json) validerar ett exakt monotont CSP-prefix och binder en CSS-kropp till exakt parsernod. Tillfällig `frame-src 'none'` och samtliga aktiva stilpolicyer förblir verksamma. Externa barnskript, bilder, underresurser och nästlade ramar är blockerade. Oberoende helhetsgranskning saknas. |
| C5 Media | Ö | Ö | U | Ö | Ö | Ö | Crownboard återgav förhandsbilden, dolde reservtexten och skickade ingen filmbegäran före klick i MDN-provet. [MediaSource och videometoder i sidans DOM](results/benchmark-aa73f75.json) saknas. Prova även HLS, spår och hårdvaruavkodning. |
| C6 Prestanda | Ö | Ö | U | Ö | Ö | Ö | I 30 lokala MDN-par ökade medianen till första ritdata från 14,55 till 16,77 ms med en bild till. CI 144 mätte 374,8 ns per DOM-ID-uppslag mot Chrome 158:s 73,4 ns (5,11 gånger så lång tid). [Äldre mätningar](results/frame-csp-wire-4b6ef5e.json) gäller andra jobb. |
| C7 Resurser | Ö | Ö | U | Ö | Ö | Ö | MDN-provet gav +1 600 KiB i median för värdprocessens högsta RSS. [Tidigare mätning av hela processträdet](results/frame-pipe-e8c2f30.json) visar 2 629 KiB högre kall PSS än sekventiell baslinje. Upprepa för 1, 10 och 50 flikar och mät energi. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | CI 144 och Linux lokalt klarade 739/739 tester inklusive åtta nya prov för förhandsbilder. CI klarade 115/115 låsta URL-fall, jQuery och båda Mac-jobben. Full WPT, långprov och övriga målplattformar återstår. |

[Försöksserier och kontrollsummor för 05ee629](results/structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.

### Nästa sökprov

I en lokal återspelning av Lund uppgick skriptkoden till 1 441 805 byte fram till och med den tjugoförsta externa skripttaggen, före de sista inställningarna. Skriptbudgeten var 1 048 576 byte. Att hoppa över en stor källa gav fortfarande noll träffar. Ett diagnostiskt urval på 1 044 685 byte kom till en CORS-förfrågan med OPTIONS men uteslöt andra bibliotek. Det sparade underlaget saknade svar på OPTIONS. Urvalet har inte införts. Mät nästa försök med ordinarie behörighetskontroller, alla beroenden och två öppnade artiklar. Behåll Mojeek som förval och byt bara när användaren väljer det.
