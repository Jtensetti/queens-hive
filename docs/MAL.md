# Queens Hive ska vara bäst

En person ska kunna använda Queen’s Hive som enda webbläsare för vardagsuppgifter, även på en enklare telefon. En snabb start, ett enstaka prestandaprov eller en välrenderad startsida räcker inte för att nå målet.

## Hur vi bedömer en version

Testa samma uppgift och innehåll på samma hårdvara. Ange version, operativsystem, nät, skärm, antal mätningar, kall eller varm start samt bortfall. Redovisa varje motor för sig. Chrome och Chromium delar Blink och räknas som en motorfamilj. Playwright WebKit ger en indikation på motorn, Safari på en Apple-enhet är ett eget slutprov. Firefox representerar Gecko. Vanadium jämförs på en stödd Android-enhet med motsvarande skydd aktiverade. Referensmotorer ingår bara i tester.

Den egna motorn Crownboard ska klara uppgifterna. Visa separat om en port endast läser text. Besök ska aldrig rapporteras som lyckade för att de gav ett HTTP-svar, en CAPTCHA, en verifieringsruta eller en skärmbild. Arkivera misslyckanden. Frys urvalet före körning, redovisa även svåra sidor och ha en separat kontrollgrupp av webbplatser som inte användes under utvecklingen.

## Delmål i arbetsordning

| Prioritet | Delmål | Nästa godkända prov |
| --- | --- | --- |
| 1 | Söka och byta tjänst | Mojeek vid första start. Qwant, DuckDuckGo och Google kan väljas. 20 svenska frågor per tjänst. Kontrollera att anropet går till vald tjänst först efter bekräftelse och att minst ett verkligt resultat går att öppna och återvända från. Registrera verifieringskrav separat. |
| 2 | Hitta kommunal information | Sök efter bibliotek på trelleborg.se, öppna en träff, gå bakåt, ändra frågan och öppna en annan träff. Kör samma flöde på fyra andra kommuner. Undersök CSP, moduler, formulär, nätverksanrop och web components med lokala reproduktioner. Behåll sajtens säkerhetsregler. |
| 3 | Visa sidan korrekt | Första etappen är 95 av de 100 fasta adresserna med verifierat huvudinnehåll. Nästa är alla 100 där referenserna fungerar. För varje adress granskas rubrik, navigation, bilder, formulär och överlapp vid 390, 1024 och 1440 punkter. Följ 98 procents bildlikhet på stabila referensbilder och visa även resultatet på levande sidor. |
| 4 | Köra webbstandarder | Lås en revision av Web Platform Tests. Börja med 100 orörda fall vardera för HTML, DOM, CSS och Fetch. Visa passerade, fallerade, kraschade och ej körbara fall per motor. Kräv minst samma antal godkända som den bästa referensen per grupp innan paritet anges. Utöka sedan med tillgänglighet, media och lagring. |
| 5 | Spela video | Första etappen är inbyggd MP4 med start, paus, ±10 s, ljud, tidslinje, Esc och städning. Därefter testas strömning med intervallhämtning, undertexter, flera ljudspår, bild-i-bild och återgång till sidans spelposition. HLS, MSE och skyddad video bedöms var för sig. |
| 6 | Minska väntetid | Mät första synliga innehåll, största innehåll, tid till användbar sida, svar på inmatning, CPU, minne och energi för 20 frysta sidor, minst 30 körningar vardera. Skilj på kall och varm cache. Redovisa median och p95. Kräv rätt resultat i varje mätning, minst 10 procent lägre medianväntetid än snabbaste referens och högst 5 procent sämre p95, minne eller energi. |
| 7 | Skydda användaren | Testa separata profiler, kakor, behörigheter, certifikat, CSP, ursprungsisolering och städning vid profilbyte i varje bygge. Inför isolering även av avkodare och dokumentprocesser, verifierade uppdateringar och loggar utan privata data. Jämför dokumenterade skydd med Vanadium per plattform. Begär oberoende granskning och omprov innan likvärdig säkerhet hävdas. |
| 8 | Förstå direkt | Minst 9 av 10 nya användare ska utan instruktioner öppna en adress, söka, byta flik, hitta tillbaka och stänga en video. Mät felklick, hjälpbehov och tid mot Arc eller aktuell plattformsstandard. Kontrollera separat med tangentbord, skärmläsare, stor text och minskad rörelse. |
| 9 | Fungera på alla plattformar | Ersätt läsläget på Windows, Linux, Android och iOS stegvis med samma motor. Kör samma uppgiftslista på fysiska enheter. Verifiera signerade uppdateringar, licensbeslut och reproducerbart Android-bygge för F-Droid före distribution. |
| 10 | Hålla över tid | Lås 30 nya kontrollsidor och testa samtliga uppgifter i tre versioner i följd. Redovisa fel per version, 24 timmars stabilitetsprov och 1000 flikbyten utan krasch eller växande minnesläcka. |

Säkerhetsfel som kan röra privata uppgifter blockerar release oavsett prioritet i tabellen. Nya webbläsarfunktioner ska fungera på mer än en domän. Sätt aldrig ett särskilt sidutseende utifrån domännamnet.

## Utgångsläge och bevis

- [Föregående jämförelse](https://github.com/Jtensetti/queens-hive/actions/runs/49123088407) gav synligt innehåll på 85 av 100 adresser. Det saknas belägg för 85 lyckade uppgifter. Kommunens dynamiska sökning är ett känt fel.
- [Windows, Linux och Android](https://github.com/Jtensetti/queens-hive/actions/runs/49129337844) och [iOS](https://github.com/Jtensetti/queens-hive/actions/runs/49129337794) bygger läsare. Det saknas godkänd licens för F-Droid. Varken en publicering eller ett licensval ingår i testet.
- [Mac och motorn](https://github.com/Jtensetti/queens-hive/actions/runs/49129475619) testas med en syntetisk H.264-film, en offentlig MP4, användarstyrd sökning och verkliga webbsidor. JavaScript blockeras fortfarande på dokument med CSP. Det begränsar bland annat söktjänster som kräver verifiering.
- [Layoutdata](results/layout-918283d.json) jämför 2b7cb64 (ref), enbart byte av Bee till 0181396 (refnew) och 918283d (final). Sju varv efter uppvärmning på samma sparade indata, med roterande ordning. Town är trelleborg.se, feed är ett genererat flöde, css är W3C CSS Display 3, hn är Hacker News, wiki är svenska Wikipedias Trelleborg och mdn är MDN:s Grid-exempel. Samtliga sex gav identiska utdata. Medianen av de sex relativa tidsminskningarna var 65,2 procent. Det går att kontrollera nya motorpar med `tests/bench_layout.py --same-wire`.
- [Nätprovet](results/navigation-918283d.json) visar fyra varv per adress och bygge med nät, bilder, processstart och layout. JavaScript var avstängt. Tidtagningen slutar innan Swift ritar på skärmen. Trelleborgs median ökade från 1763 till 1857 ms, en körning saknade en bild. IANA minskade från 752 till 595 ms. Det är för få försök för att rangordna webbläsare.

## Referenser

[Web Platform Tests](https://web-platform-tests.org/) · [WebKit](https://webkit.org/) · [Gecko](https://firefox-source-docs.mozilla.org/) · [Chromium](https://www.chromium.org/) · [Vanadium](https://grapheneos.org/usage#web-browsing) · [Material Design](https://m3.material.io/develop) · [Apple Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines/)

## Senaste nätverksändringen

[Kontrollerat lokalt prov](results/keep-alive.json). Tolv skilda resurser från en lokal HTTPS-server med explicit svarslängd, nio par efter uppvärmning. Återanvändning inom samma hämtning gav fyra anslutningar i stället för tolv, med identiska resursdata. Mediantiden var 8,3 ms respektive 20,6 ms. Anslutningar stängs efter gruppen. Detta prov mäter enbart lokala nätverksanrop.

[Ny nätmätning efter anslutningsåterbruk](results/navigation-ae3b598.json). Vid sex växelvisa försök per adress och bygge ökade medianen på trelleborg.se från 1755 till 2549 ms. En bild saknades i ett försök per version. IANA minskade från 612 till 531 ms. Lokala vinster är inte bevis på en snabbare användarupplevelse. Nästa prov bör skilja tid till första användbara innehåll från tid till sista bild och redovisa bildbortfall. Efter detta prov höjdes gränsen för en enskild stilmall till 1 MiB. Testa om med full CSS innan resultatet används för beslut.

## Uppföljning 13 december 2026

**Väntan på bilder.** [Första och sista siddata från Mac-paketet](results/first-frame-3dd4bef.json) mättes med `tests/bench_first_frame.py` på Apple Silicon, kompatibelt läge, bredd 1280, utan JavaScript. Tid från processstart till komplett svar före avkodning och målning i Swift. Tre gånger per sida med ny process. För trelleborg.se tog det 1968, 1184 och 957 ms till första svar. I andra försöket levererades text, fält och 19 bilder medan den sista bilden dröjde till 6985 ms. Alla tre slutresultat hade identiska data för layout och 20 bilder. IANA gav ett svar varje gång. För få försök för en generell hastighetsjämförelse. Testa nästa gång även inmatning medan bilder laddas samt användbarhet efter omflöde.

**Bildjämförelse.** [Alla sidor](results/visual-aedd185.json) och [sammanställning](results/summary-aedd185.json) från [körning aedd185](https://github.com/Jtensetti/queens-hive/actions/runs/49130588351) vid 1280 × 800. Crownboard gav någon synlig text eller bild på 85 av 100 adresser. Referensernas HTTP-svar och skärmdumpar räckte för 93 i Chrome, 83 i Chromium, 92 i WebKit och 91 i Firefox. Gränsvärdena för att få en skärmdump skiljer sig. Kontrollera innehållet separat. Inget av de 84 bildparen mot Chrome nådde 98 procent. Medianen för lika pixlar bland innehållspixlar var 1,82 procent, för trelleborg.se 61,15 procent. Ren pixellikhet är känslig även för små förskjutningar. Jämför också rubriker, träffytor och hur uppgiften går att utföra. Den [föregående mätningen](https://github.com/Jtensetti/queens-hive/actions/runs/49129941837) gav 86 av 100. [Intel-provet](https://github.com/Jtensetti/queens-hive/actions/runs/49130588355) misslyckades vid navigation till kommunen trots lyckat prov på Apple Silicon. Feltexten var för ospecifik för att fastställa orsak. Mac-testet rapporterar nu det underliggande felet.

**Sökfält.** Den första låsta gruppen består av 98 fall i 11 oförändrade filer för URLSearchParams i [WPT](https://github.com/web-platform-tests/wpt/tree/58cc52bbd79d7894a8783f5d7a11aab962d5c208/url). `python3 tests/wpt_params.py` kontrollerar hashvärden och kör varje fil med uppströms testharness i en ny isolerad Crownboard-process. CI sparar resultat per fall. `--unit` kör ett separat komponentprov i fristående QuickJS. Det gav 98 av 98. Referenserna kör samma filer i egna fönster med Playwright. Denna lilla grupp tillkommer utöver HTML-, DOM-, CSS- och Fetch-grupperna i delmål 4.

JavaScript kan nu läsa query och fragment, arbeta med data-attribut, URLSearchParams, enkla URL-objekt, textfält i FormData och UTF-8. URL-objekten saknar bland annat full IDNA- och IPv6-hantering. Uppladdning av filer saknas. Öppning av webbadresser och nätåtkomst prövas fortfarande av värdprocessen. För att få fram kommunens verkliga sökresultat återstår bland annat stöd för webbkomponenter och en tillräckligt fullständig hantering av dokumentets CSP för tillåtna skript. Verifieringskrav hos söktjänster får inte kringgås.

### Kontroll med isolerad motor och fyra referenser

[WPT-resultatet för d194fcf](results/wpt-d194fcf.json) bygger på [motorkörningen](https://github.com/Jtensetti/queens-hive/actions/runs/49132588696) och [referenskörningen](https://github.com/Jtensetti/queens-hive/actions/runs/49132588663). Filnamn, ordningsföljd och namn på alla 98 fall kontrollerades. Crownboard i isolerad process och Playwright WebKit fick 98 av 98. Chrome, Chromium och Firefox fick 96 av 98. De två avvikelserna gällde avslutande blanksteg i opaka sökvägar. Det är ett delprov av sökparametrar. Fil- och nätåtkomst testas separat. I provet mot levande sidor öppnades åtta av åtta i kompatibelt läge, sex i hybridläget och ingen i strikt läge. Intel klarade alla 72 projekttest men överskred 30 sekunder i fönsterprovet mot trelleborg.se. Apple Silicon klarade samma prov.

### Väntetid i Mac-fönstret

[Separat mätning av mottagningen](results/frames.csv) med `tests/FrameBench.swift`. En sparad sida med 3 238 187 byte lästes i bitar om 4096 byte på samma Mac, tre varv i växlande ordning med optimerad Swift. Medianen var 3378 ms med omläsning av varje växande buffert och 9,3 ms med läsning av nya byte. Båda läsarna kontrollerades mot originalet i varje varv. Mätningen omfattar enbart uppdelning i meddelanden. Nät, JSON-avkodning och målning tillkommer. Behåll 30 sekunders tidsgräns i appen och kontrollera båda Mac-arkitekturerna på nytt.

### Dubbletter och responsiv CSS

Ett sparat dokument med dess stilmallar gav samma nyhetsrubrik två gånger vid 520, 1024, 1280 och 2048 punkter. Den avsedda regeln använde en klass inuti `:is()` och en överordnad klass som avgränsar området. Efter ändringen visas rubriken en gång vid varje bredd. Bildkort som döljs av sidans CSS ska inte hämtas i onödan. Återstår bland annat sammansatta funktionsselektorer, behållarfrågor och placering av kolumner över flera spår.

### Delmål 2 och 7 · Dynamisk formulärsökning

På ad66a18 avvisade den isolerade processen ett URL-kodat POST-anrop med `TypeError: Unsupported fetch option` innan någon begäran nådde nätet. I det nya [HTTPS-provet](../tests/test_transport.py) skickas två frågor, ”bibliotek” och ”öppet & lån”, med formulärdata från en submit-händelse. Båda ger en enda ny träff som går att öppna via Crownboard. Provet omfattar både en vanlig länk och en med klickhanterare. Servern kontrolleras lokalt med strikt TLS. En 307 behåller metoden och innehållet, en 303 övergår till GET och en 307 till ett annat ursprung stoppas.

Linux x86_64, Python 3.15.2, Bee 0181396 och isolerad QuickJS. 78 av 78 projekttest godkända, inklusive samtliga 73 tidigare. [Gränsproven](../tests/test_fetch_forms.py) avvisar bland annat 13 otillåtna anrop före nätet. De låsta WPT-fallen för URLSearchParams gav 98 av 98. Det lokala nätprovet mot åtta publika adresser i tre TLS-lägen stoppades av namnuppslagning i körmiljön i alla 24 försök.

Söksidans hämtade HTML och svarshuvud visar fortfarande en egen webbkomponent och en CSP med nonce för skriptelement. Dokument med CSP kör fortsatt inga skript här. Ingen POST skickades till kommunen. Nästa kontroll kräver att rätt skript körs under dokumentets faktiska säkerhetsregler, en verklig träff öppnas och användaren kan gå tillbaka och byta fråga. Det lokala provet verifierar endast den del av flödet som gäller formulär, nät och länkar.

### Delmål 2 och 4 · Webbkomponenter och mallar

[Bygget 7fc312f](https://github.com/Jtensetti/queens-hive/actions/runs/49137007700) körde de 78 testerna och 98 WPT-fallen på Linux. Den externa kontrollen av åtta sidor gav åter 8 godkända i kompatibelt läge, 6 i hybridläge och 0 i strikt läge. Kommunens startsida klarade innehållsprovet i kompatibelt läge. Sökresultaten ingår inte i det provet.

Crownboard kan nu uppgradera befintliga element utan att tappa tidigare referenser, köra konstruktorn och reagera på anslutning, borttagning och observerade attribut. Ett lokalt sökexempel skickar en fråga via Fetch, läser JSON och skapar två länkar från separata kopior av en mall. I ett annat prov ändrade en oanvänd mall sökvägen och lade till två fält. Nu skickas enbart det avsedda sökfältet till rätt adress. Ett fel i den första ändringen gjorde att skript efter en avslutad mall uteblev i två prov. Efter korrigeringen godkändes 83 av 83 projekttest på Linux och 98 av 98 i den separata WPT-gruppen.

[Referensdata](results/components-chromium.json) från Chromium 158.0.8127.0 på Linux, en körning per exempel. Kör `python3 tests/reference_components.py --executable /sökväg/till/chromium` med Playwright. [Samma fyra dokument](../tests/test_components.py) gav samma observerade händelseordning, textinnehåll och länkmål som Crownboard. Mellanrum mellan målade textstycken och bildlikhet ingår inte. Detta är egna delprov, ännu inga officiella WPT-fall för webbkomponenter.

Återstår bland annat reaktioner vid komplexa DOM-flyttar, Shadow DOM, koppling mellan interna tillstånd och CSS, säker HTML-fragmenttolkning, historik och rullning. På dokument med CSP är JavaScript fortfarande avstängt. Innan en nonce kan tillåta ett skript behöver motorn även upprätthålla begränsningar för kodgenerering, händelseattribut, nätverk och andra resurser. Kontrollera därefter sökningen mot levande sidor enligt delmål 2.

### Delmål 1, 2, 6 och 9 · Sökknappar och läsläge

Sparad HTML och CSP från trelleborg.se, malmo.se, lund.se, helsingborg.se och ystad.se kördes med externa resurser och JavaScript avstängda. På lund.se saknade båda sökfälten ett mål för retur eftersom knapparna endast hade en ikon via CSS och ett tillgängligt namn. Efter ändringen finns två mål. Samtliga fem startsidor gav minst en formuläradress med det avsedda sökordet ”bibliotek”. Detta prövar hur adressen bildas. Det visar inte att tjänsten accepterar frågan eller att en träff går att öppna. Återspelning av den hämtade söksidan från Trelleborg med dess CSP gav fortfarande ett meddelande om blockerat JavaScript. [Testet för knappens etikett](../tests/test_fetch_forms.py) täcker även dold, inaktiverad och redan textmärkt knapp. Linux gav 84 av 84 projekttest och 98 av 98 i WPT-gruppen.

[Windows, Linux och Android](https://github.com/Jtensetti/queens-hive/actions/runs/49137971348) och [iOS](https://github.com/Jtensetti/queens-hive/actions/runs/49137971336) behåller statiska träffar i formulär. Java-provet gav tidigare noll rader i en sida med rubrik och länk och nu två. En basadress i en oanvänd mall ändrade också länkens mål i Java. Testet kontrollerar att en giltig basadress utanför mallen fortfarande fungerar. Läsarna kan inte skicka formulär eller köra webbkomponenter.

[Lokalt kostnadsprov](results/components-cost.json) på Linux x86_64 med Python 3.15.2, 600 stycken och en textändring via JavaScript, från skapande av Session till layoutresultat. Kör `python3 tests/bench_components.py FÖRE EFTER` med byggda arbetskopior. Före är ad66a18, efter omfattar även knappetiketterna i denna ändring. Samma Bee-binär, ny JavaScript-process per försök. Ett uppvärmningspar följdes av 30 par med växlande ordning och identiskt hashvärde för alla layoutrader. Medianen försämrades från 87,624 till 95,473 ms. P95 minskade från 163,306 till 121,585 ms. Medianen för högsta RSS i en enskild barnprocess ökade från 28 100 till 28 224 KiB. Mätningen i delad miljö omfattar varken nät, målning eller total minnesåtgång. Följ upp på fast maskin innan slutsatser dras om hastighet.
