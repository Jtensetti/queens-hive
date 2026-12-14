# Queen’s Hive och Crownboard • 14 december 2026

[Senaste lokala prov](results/benchmark-aa73f75.json) på [aa73f75](https://github.com/Jtensetti/queens-hive/commit/aa73f75beb01367f3753b0e32288046fe622652a) och [tidigare bedömning](results/status-05ee629.md). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | [Apple Silicon i bygge 121](https://github.com/Jtensetti/queens-hive/actions/runs/49353675253/artifacts/16794650280) visar full bredd men synliga hopplänkar. Blind jämförelse saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | [Bygge 123](results/benchmark-aa73f75.json) tog 4,57 s till Trelleborgs första resultat och 4,34 s vid Bakåt i Linuxprovet. Tid till användbar vy i appen och jämförbara referenser saknas. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | [Linuxprov 123](https://github.com/Jtensetti/queens-hive/actions/runs/49362796484/artifacts/16795189475) klarade 2/5 kommunflöden mot tidigare 3/5. Helsingborg fick timeout. Se även [första frågan per tjänst](results/network-e88b061.json). Verifiera alla 80 i appen. |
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
| C1 HTML och DOM | Ö | Ö | U | Ö | Ö | Ö | [Linux 2cd0557](results/paragraphs-2cd0557.json) klarar 145/155 registrerade selektorfall. Referenserna klarar 166/166. Alla 56 riktade styckeprov matchar. DOMParser, fragment och namnrymder återstår. |
| C2 Layout och grafik | U | Ö | Ö | Ö | Ö | Ö | [Mac 8638050, bildprov 42](results/selectors-dc3fc26.json) når 98 % på 0/84 par mot Chrome, 0/79 mot Chromium, 0/83 mot Firefox och 0/84 mot WebKit. Komplettera med låsta resurser och stabilitetskontroller. |
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | [15 tidskontroller](results/benchmark-aa73f75.json) matchar alla tre referenser. Sju av tolv API-prov faller. Lund gör inga dataanrop. Ett skript för sökresultat ryms inte i den aktuella skriptbudgeten. Verifiera även modulordning, Fetch och Test262. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | Kontrollera protokoll, isolering, policyer och avvisade anslutningar mot samma motparter. |
| C5 Media | Ö | Ö | U | Ö | Ö | Ö | [Linuxprovet](results/benchmark-aa73f75.json) saknar MediaSource och videometoder i sidans DOM. Mät även HLS, spår och hårdvaruavkodning. |
| C6 Prestanda | Ö | Ö | U | Ö | Ö | Ö | [Bygge 123](results/benchmark-aa73f75.json) mätte ID-uppslag till 232,1 ns mot Chromes 50,4 ns. Det är en förlust i ett delprov. Hela sviter och 20 sidor saknas. |
| C7 Resurser | Ö | Ö | Ö | Ö | Ö | Ö | [Skriptprocessens minnestopp](results/geometry-5fe5af8.json) sjönk i layoutprovet men [ökade i fragmentprovet](results/fragments-047bcb4.json). Mät hela processträdet, energi och bildavkodning. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | Fyra filer i DOM-provet avbryts. Två ramfiler utesluts från alla fyra motorer. Genomför även långprovet med kontrollerade avbrott. |

[Försöksserier och kontrollsummor för 05ee629](results/structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.

### Nästa sökprov

I en lokal återspelning av Lund uppgick skriptkoden till 1 441 805 byte fram till och med den tjugoförsta externa skripttaggen, före de sista inställningarna. Skriptbudgeten var 1 048 576 byte. Att hoppa över en stor källa gav fortfarande noll träffar. Ett diagnostiskt urval på 1 044 685 byte kom till en CORS-förfrågan med OPTIONS men uteslöt andra bibliotek. Det sparade underlaget saknade svar på OPTIONS. Urvalet har inte införts. Mät nästa försök med ordinarie behörighetskontroller, alla beroenden och två öppnade artiklar. Behåll Mojeek som förval och byt bara när användaren väljer det.
