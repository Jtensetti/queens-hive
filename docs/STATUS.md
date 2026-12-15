# Queen’s Hive och Crownboard • 15 december 2026

[Senaste lokala provet, CI 142 och bild-CI 52](results/frame-csp-wire-4b6ef5e.json) på [4b6ef5e](https://github.com/Jtensetti/queens-hive/commit/4b6ef5e7098624394dd048e5032dc385e7cdb239) samt [föregående prestandaprov](results/frame-pipe-e8c2f30.json). **Ingen utgåvekandidat är verifierad.** Varje cell bedöms separat mot [kraven](ELVA.md). Ö betyder öppen. U betyder underkänd på ett känt delprov. En saknad jämförelse lämnas öppen även när ett enskilt funktionsprov lyckas. Äldre resultat gäller den angivna versionen och måste upprepas.

## Queen’s Hive

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 Utseende | Ö | Ö | Ö | Ö | Ö | Ö | Bild-CI 52 fångade 85/100 Crownboard-sidor men nådde minst 98 % på 0/83 par mot Chrome; medianen var 3,41 % och Trelleborg 4,55 %. En grön körning är alltså inte visuell paritet. Blind UI-jämförelse saknas. |
| Q2 Komma igång | Ö | Ö | Ö | Ö | Ö | Ö | Mät uppgifter med 30 nya användare per jämförelse och plattform. |
| Q3 Snabbhet | Ö | Ö | Ö | Ö | Ö | Ö | [e8c2f30](results/frame-pipe-e8c2f30.json) tar bort värdens tillfälliga executortråd och minskar ramens syntetiska kalla tilläggstid med 32,68–47,38 % mot föregående väg i två omvända 101-parsserier; p95 minskar 30,66–54,76 %. Provet saknar native-vy, verklig sajt och produktreferens; tid till användbar vy är fortfarande omätt. |
| Q4 Söka och hitta | Ö | Ö | U | Ö | Ö | Ö | [CI 142](results/frame-csp-wire-4b6ef5e.json) klarade hela femstegsflödet i Trelleborg, Helsingborg och Ystad, alltså 3/5. Malmö fick timeout och Lund stannade på skriptbudgeten. DuckDuckGo fungerade; Mojeek gav 403 men är fortsatt förval. |
| Q5 Säkerhet | Ö | Ö | Ö | Ö | Ö | Ö | [4b6ef5e](results/frame-csp-wire-4b6ef5e.json) gör barnets CSP-logg monoton och prototypoberoende, kräver exakt nodidentitet för CSS och stänger förbjuden stil före sidkod och geometri. Två adversariala granskningar stängde nio gränsfel. Extern helhetsgranskning och oberoende omprov saknas. |
| Q6 Integritet | Ö | Ö | Ö | Ö | Ö | Ö | Jämför registrerad trafik, profiler, privat läge och radering. |
| Q7 Minne och energi | Ö | Ö | Ö | Ö | Ö | Ö | [Det skärpta procfs-provet](results/frame-pipe-e8c2f30.json) visar att summerad RSS dubbelräknade delade programsidor: kall PSS-kostnad är 4 474 KiB och 2 629 KiB över den sekventiella baslinjen, inte RSS-skillnaden 7 056 KiB. Den nya vägen löser alltså inte minnestoppen. Hela processträdet för 1, 10 och 50 flikar samt energi saknas. |
| Q8 Funktioner och media | Ö | Ö | Ö | Ö | Ö | Ö | CI 137 på Apple Silicon och Intel-Mac klarar lokal MP4, helskärm, paus, ±10 s, ljud, Escape, felstädning och publik MDN-video. Mät även textning, spår, bild-i-bild, återgång och övriga plattformar. |
| Q9 Tillgänglighet | Ö | Ö | Ö | Ö | Ö | Ö | Verifiera fokus och förstoring med användare av respektive hjälpmedel. |
| Q10 Plattformar | Ö | U | U | U | U | U | [CI 142](results/frame-csp-wire-4b6ef5e.json) gav gröna körbara paket och helskärmsartefakter för både Apple Silicon och Intel-Mac. Full motoranslutning och fysiska prov saknas på samtliga mål; Windows-, Linux-, iOS-, Android- och F-Droid-paket är inte verifierade. |
| Q11 Stabilitet | Ö | Ö | Ö | Ö | Ö | Ö | Kör 24 timmar, 1 000 flikbyten, avbruten uppdatering och profilåterställning. |

Mät mot bästa tillgängliga produkt på samma enhet. På Mac och iOS ingår Safari, på Windows Edge och på Android en särskild mätning med Vanadium på GrapheneOS. Ta med Chrome och Firefox per plattform. Varken dessa kompletta jämförelser eller jämförelser med övriga relevanta produkter i ELVA finns för de här byggena. Undvik att räkna en startbild från simulator som ett fysiskt prov.

## Crownboard

| Krav | Mac | Windows | Linux | iOS | Android | F-Droid | Bevis eller nästa kontroll |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 HTML och DOM | Ö | Ö | U | Ö | Ö | Ö | [Linux f1caed5](results/parsed-f1caed5.json) klarar 147/155 registrerade selektorfall mot tidigare 145/155. Referenserna klarar 166/166. Två fall med dubbla ID:n fungerar med DOMParser. XML, namnrymder och skuggträd återstår. |
| C2 Layout och grafik | U | Ö | Ö | Ö | Ö | Ö | [4b6ef5e](results/frame-csp-wire-4b6ef5e.json) skiljer extern CSS, `<style>` och `style=` och hindrar förbjuden CSS från att påverka JavaScript-geometri. Scriptade barn är avsiktligt ostylade. Bild-CI 52 nådde 0/83 par mot Chrome över 98 %; Trelleborg låg på 4,55 %. |
| C3 JavaScript och webb-API:er | Ö | Ö | U | Ö | Ö | Ö | Snapshot och CSP-logg kan inte längre förfalskas via sidans objekt- och arrayprototyper. Scriptade barn förblir helt ostylade; händelser, fokus, externa skript, bilder och same-origin-API:er är stängda. API-diagnostiken är 6/12; full Speedometer och Test262 saknas. |
| C4 Nät och skydd | Ö | Ö | Ö | Ö | Ö | Ö | [4b6ef5e](results/frame-csp-wire-4b6ef5e.json) validerar ett exakt monotont CSP-prefix och binder en CSS-kropp till exakt parsernod. Tillfällig `frame-src 'none'` och samtliga aktiva stilpolicyer förblir verksamma. Externa barnskript, bilder, underresurser och nästlade ramar är blockerade. Oberoende helhetsgranskning saknas. |
| C5 Media | Ö | Ö | U | Ö | Ö | Ö | [Linuxprovet](results/benchmark-aa73f75.json) saknar MediaSource och videometoder i sidans DOM. Mät även HLS, spår och hårdvaruavkodning. |
| C6 Prestanda | Ö | Ö | U | Ö | Ö | Ö | [4b6ef5e](results/frame-csp-wire-4b6ef5e.json) gav ingen uppmätt DOM-ID-regression efter att en initial 32–42-procentig hotpath-förlust rättats. Två lokala körordningar gav −2,61 och −7,95 % median mot föräldern. CI 142 mätte 264,3 ns mot Chrome 158:s 62,3 ns, 4,24× långsammare. Ramdiagnostiken behåller möjlig +0,402 ms startkostnad. |
| C7 Resurser | Ö | Ö | U | Ö | Ö | Ö | [4b6ef5e:s 31-parsdiagnostik](results/frame-csp-wire-4b6ef5e.json) gav möjlig +40 KiB Realm-RSS och `crownboard-js` växte 8 192 byte; blandade tidsmått styrker ingen regression. Den direkta rörvägens kalla PSS ligger fortfarande 2 629 KiB över sekventiell baslinje. Hela processträdet för 1, 10 och 50 flikar samt energi saknas. |
| C8 Testtäckning | Ö | Ö | U | Ö | Ö | Ö | [4b6ef5e](results/frame-csp-wire-4b6ef5e.json) klarar 731/731 lokalt och i CI 142, 88/88 fokuserade snapshot-, CSP-, ram-, stil- och geometriprov, 115/115 URL-fall samt jQuery. Båda Mac-jobben passerade. Full WPT, långprov och övriga målplattformar återstår. |

[Försöksserier och kontrollsummor för 05ee629](results/structural-05ee629.json) omfattar Chromium 158.0.8127.0, Firefox 153.0 och WebKit 26.5 på Linux x86-64. [Bildprovet](https://github.com/Jtensetti/queens-hive/actions/runs/49338502586/artifacts/16787417525) använder andra versioner på macOS. Inga tider eller resultat flyttas mellan plattformar. Referensmotorerna körs separat.

### Nästa sökprov

I en lokal återspelning av Lund uppgick skriptkoden till 1 441 805 byte fram till och med den tjugoförsta externa skripttaggen, före de sista inställningarna. Skriptbudgeten var 1 048 576 byte. Att hoppa över en stor källa gav fortfarande noll träffar. Ett diagnostiskt urval på 1 044 685 byte kom till en CORS-förfrågan med OPTIONS men uteslöt andra bibliotek. Det sparade underlaget saknade svar på OPTIONS. Urvalet har inte införts. Mät nästa försök med ordinarie behörighetskontroller, alla beroenden och två öppnade artiklar. Behåll Mojeek som förval och byt bara när användaren väljer det.
