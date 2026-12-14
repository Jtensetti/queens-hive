# Queen’s Hive och Crownboard • 14 december 2026

[Senaste lokala prov](results/frame-navigation-8967b4f.json) på [8967b4f](https://github.com/Jtensetti/queens-hive/commit/8967b4fd72d85e65f764001a66364fb5577ca749), [föregående prov](results/history-10fb4f3.json) och [tidigare bedömning](results/status-05ee629.md). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | [Mac-bilder i bygge 125](results/root-css-cd378d9.json) visar full bredd och 140 träffar på Apple Silicon och Intel. Hopplänkar, menyrad och kort avviker. Blind jämförelse saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | [Bygge 126](results/history-10fb4f3.json) tog 5,98 s till första resultat och 5,71 s för Bakåt i Trelleborg på Linux. Båda blev långsammare än i 125. Tid till användbar vy i appen saknas. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | [Linuxprov 126](results/history-10fb4f3.json) klarade 3/5 kommunflöden. Malmö och Lund misslyckades. 28 lokala steg i dokumenthistoriken lyckas i 10fb4f3. Verifiera alla 80 sökningar i appen. |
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
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | [Första ramdokumentbegäran](results/frame-navigation-8967b4f.json) når exakt TodoMVC-adress i den låsta Speedometer-starten. Svaret kastas ännu; barn-DOM, Realm, `load`, målning, Lund och Test262 återstår. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | Det lokala ramprovet kontrollerar HTTPS, omdirigeringar, CSP, `frame-ancestors`, XFO, `srcdoc` och hårda resursgränser före exponering. Processisolering, kakor och jämförelser mot samma motparter saknas. |
| C5 Media | Ö | Ö | U | Ö | Ö | Ö | [Linuxprovet](results/benchmark-aa73f75.json) saknar MediaSource och videometoder i sidans DOM. Mät även HLS, spår och hårdvaruavkodning. |
| C6 Prestanda | Ö | Ö | U | Ö | Ö | Ö | Startprovet når nu första arbetslastens dokumentbegäran men laddar inte arbetslasten och har ingen Speedometer-poäng. Ett 61-pars diagnostiskt initprov fann ingen regression; hela sviter och 20 sidor saknas. |
| C7 Resurser | Ö | Ö | Ö | Ö | Ö | Ö | [Sparad söksida](results/equal-10fb4f3.json) gav 216 respektive 132 KiB lägre median för värdprocessens minnestopp. CPU-medianen ökade i båda serierna. Mät hela processträdet och energi. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | 663 lokala tester och 115/115 låsta URL-fall passerar, inklusive ramkö, policy, budget, IDN, `srcdoc` och statiska ramar. Två WPT-ramfiler är fortfarande uteslutna och långprovet saknas. |

[Försöksserier och kontrollsummor för 05ee629](results/structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.

### Nästa sökprov

I en lokal återspelning av Lund uppgick skriptkoden till 1 441 805 byte fram till och med den tjugoförsta externa skripttaggen, före de sista inställningarna. Skriptbudgeten var 1 048 576 byte. Att hoppa över en stor källa gav fortfarande noll träffar. Ett diagnostiskt urval på 1 044 685 byte kom till en CORS-förfrågan med OPTIONS men uteslöt andra bibliotek. Det sparade underlaget saknade svar på OPTIONS. Urvalet har inte införts. Mät nästa försök med ordinarie behörighetskontroller, alla beroenden och två öppnade artiklar. Behåll Mojeek som förval och byt bara när användaren väljer det.
