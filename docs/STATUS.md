# Queen’s Hive och Crownboard • 14 december 2026

[Senaste lokala prov](results/parsed-f1caed5.json) på [f1caed5](https://github.com/Jtensetti/queens-hive/commit/f1caed5abdf41a6b8cfbdab8f6fe1142900c1e34) och [tidigare bedömning](results/status-05ee629.md). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | [Mac-bilder i bygge 125](results/root-css-cd378d9.json) visar full bredd och 140 träffar på Apple Silicon och Intel. Hopplänkar, menyrad och kort avviker. Blind jämförelse saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | [Bygge 125](results/root-css-cd378d9.json) tog 5,15 s till första resultat och 4,97 s för Bakåt i Trelleborgs flikprov på Linux. Tid till användbar vy i appen och jämförbara referenser saknas. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | [Linuxprov 125](results/root-css-cd378d9.json) klarade 3/5 kommunflöden. Malmö och Lund misslyckades. Bara DuckDuckGo klarade första frågan med artikel och Bakåt utan skript. Verifiera alla 80 i appen. |
| Q5 Säkerhet | Ö | Ö | Ö | Ö | Ö | Ö | Extern granskning, rättningar och oberoende omprov saknas. |
| Q6 Integritet | Ö | Ö | Ö | Ö | Ö | Ö | Jämför registrerad trafik, profiler, privat läge och radering. |
| Q7 Minne och energi | Ö | Ö | Ö | Ö | Ö | Ö | Saknar hela processträdet för 1, 10 och 50 flikar. |
| Q8 Funktioner och media | Ö | Ö | Ö | Ö | Ö | Ö | Lokala Mac-prov täcker delar av videouppspelningen. Mät även textning, spår, bild-i-bild och återgång. |
| Q9 Tillgänglighet | Ö | Ö | Ö | Ö | Ö | Ö | Verifiera fokus och förstoring med användare av respektive hjälpmedel. |
| Q10 Plattformar | Ö | U | U | U | U | U | [Datorer och Android](https://github.com/Jtensetti/queens-hive/actions/runs/49340702993) och [iOS](https://github.com/Jtensetti/queens-hive/actions/runs/49340415849) har läsarläge. Full motoranslutning och fysiska prov saknas. F-Droid saknar godkänd licens. |
| Q11 Stabilitet | Ö | Ö | Ö | Ö | Ö | Ö | Kör 24 timmar, 1 000 flikbyten, avbruten uppdatering och profilåterställning. |

Mät mot bästa tillgängliga produkt på samma enhet. På Mac och iOS ingår Safari, på Windows Edge och på Android en särskild mätning med Vanadium på GrapheneOS. Ta med Chrome och Firefox per plattform. Varken dessa kompletta jämförelser eller jämförelser med övriga relevanta produkter i ELVA finns för de här byggena. Undvik att räkna en startbild från simulator som ett fysiskt prov.

## Crownboard

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 HTML och DOM | Ö | Ö | U | Ö | Ö | Ö | [Linux f1caed5](results/parsed-f1caed5.json) klarar 147/155 registrerade selektorfall mot tidigare 145/155. Referenserna klarar 166/166. Två fall med dubbla ID:n fungerar med DOMParser. XML, namnrymder och skuggträd återstår. |
| C2 Layout och grafik | U | Ö | Ö | Ö | Ö | Ö | [Åtta CSS-prov](results/root-css-cd378d9.json) går från 0 till 8 godkända. Hovring återstår. [Mac-bildprov 44](results/visual-746b3bc.json) når 98 % på 0/84 par mot Chrome, 0/80 mot Chromium, 0/85 mot Firefox och 0/84 mot WebKit. |
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | [Sökning med separat HTML-svar](results/parsed-f1caed5.json) visar samma länk i fyra motorer. 6/12 API-prov passerar. Speedometer stannar efter klick. Följ upp historik, ramar, modulstart, Lund och Test262. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | Kontrollera protokoll, isolering, policyer och avvisade anslutningar mot samma motparter. |
| C5 Media | Ö | Ö | U | Ö | Ö | Ö | [Linuxprovet](results/benchmark-aa73f75.json) saknar MediaSource och videometoder i sidans DOM. Mät även HLS, spår och hårdvaruavkodning. |
| C6 Prestanda | Ö | Ö | U | Ö | Ö | Ö | [Startprov f1caed5](results/parsed-f1caed5.json) saknar giltig Speedometer-poäng. [Bygge 125](results/root-css-cd378d9.json) mätte ID-uppslag till 358,2 ns mot Chromes 74,6 ns. Hela sviter och 20 sidor saknas. |
| C7 Resurser | Ö | Ö | Ö | Ö | Ö | Ö | [CSS-provet](results/replay-cd378d9.json) gav 14 KiB lägre median för värdprocessens minnestopp utan fördröjning och 20 KiB högre med fördröjning. Mät hela processträdet, energi och bildavkodning. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | Fyra filer i DOM-provet avbryts. Två ramfiler utesluts från alla fyra motorer. Genomför även långprovet med kontrollerade avbrott. |

[Försöksserier och kontrollsummor för 05ee629](results/structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.

### Nästa sökprov

I en lokal återspelning av Lund uppgick skriptkoden till 1 441 805 byte fram till och med den tjugoförsta externa skripttaggen, före de sista inställningarna. Skriptbudgeten var 1 048 576 byte. Att hoppa över en stor källa gav fortfarande noll träffar. Ett diagnostiskt urval på 1 044 685 byte kom till en CORS-förfrågan med OPTIONS men uteslöt andra bibliotek. Det sparade underlaget saknade svar på OPTIONS. Urvalet har inte införts. Mät nästa försök med ordinarie behörighetskontroller, alla beroenden och två öppnade artiklar. Behåll Mojeek som förval och byt bara när användaren väljer det.
