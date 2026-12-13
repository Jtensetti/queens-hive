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
