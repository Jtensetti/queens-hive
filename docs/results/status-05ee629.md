# Queen’s Hive och Crownboard • 14 december 2026

Utvecklingsprov till och med [05ee629](https://github.com/Jtensetti/queens-hive/commit/05ee62954777e226f322b8abef690abd1707c8b1). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](../ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | [Intel i helskärm](https://github.com/Jtensetti/queens-hive/actions/runs/49342281835/artifacts/16785712578) visar full bredd men avvikelser i sidhuvudet. Blind jämförelse saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | Ta tid till synlig och användbar träff även vid Bakåt. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | [Linuxprov 118](structural-05ee629.json) i motorvärden klarade 3/5 kommunflöden. Det blockerar produktkravet. 80 skarpa leverantörsfrågor återstår att verifiera i appen. |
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
| C1 HTML och DOM | Ö | Ö | U | Ö | Ö | Ö | [Linux 05ee629](structural-05ee629.json) klarar 140 registrerade standardfall. Varje referens klarar 166. Undersök DOMParser, fragment och namnrymder. |
| C2 Layout och grafik | U | Ö | Ö | Ö | Ö | Ö | [Mac 8638050, bildprov 42](selectors-dc3fc26.json) når 98 % på 0/84 par mot Chrome, 0/79 mot Chromium, 0/83 mot Firefox och 0/84 mot WebKit. Komplettera med låsta resurser och stabilitetskontroller. |
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | DOM-API:er saknas i standardproven. Kontrollera även varför Lund aldrig hämtar sökdata och kör Test262. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | Kontrollera protokoll, isolering, policyer och avvisade anslutningar mot samma motparter. |
| C5 Media | Ö | Ö | Ö | Ö | Ö | Ö | Prova HLS, MSE, spår och hårdvaruavkodning och redovisa plattformens bidrag. |
| C6 Prestanda | Ö | Ö | Ö | Ö | Ö | Ö | [30 parade skriptprov](structural-05ee629.json) täcker en uppgift. De tre kompletta sviterna och 20 sidor saknas. |
| C7 Resurser | Ö | Ö | Ö | Ö | Ö | Ö | Skriptprocessens minnestopp ökade. Upprepa med bildavkodning och hela processträdet. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | Fyra filer i DOM-provet avbryts. Två ramfiler utesluts från alla fyra motorer. Genomför även långprovet med kontrollerade avbrott. |

[Försöksserier och kontrollsummor för 05ee629](structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.
