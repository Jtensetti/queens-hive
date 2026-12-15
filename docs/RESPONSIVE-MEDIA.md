# Responsiva miniatyrbilder och videoförhandsbilder

Låst delprov den 15 december 2026 före ändring av bildvalet. Bas är ce935ab med Bee 0181396 respektive 3902a7f, edition 0.38, samma Linuxvärd. Jämför först oförändrad layout och kommandon. Jämför sedan den ändrade motorn med båda Bee-versionerna och en eventuell ny kandidat. Behåll utfallen från varje körning. Redovisa skilt från bildprov 54 och användarprov.

* Repetera vid 390, 1024 och 1440 CSS-pixlar, täthet 1. Ett lokalt länkat kort med en 16-pixlars reservbild erbjuder 320w, 640w och 1280w i osorterad ordning. Med sizes="(max-width: 600px) 100vw, 50vw" ska valen bli 640, 640 och 1280. Kontrollera mot ett nytt Chromium-dokument per bredd. Verifiera vald bild, bildinnehåll, länkmål, en enda begäran och oförändrad DOM. Testa också srcset utan src, trasig lista, dold bild, nekad bild och storleksbyte. Får inte hämta alternativa resurser vid nekad åtkomst.
* Ett separat prov ska ge rätt visningsbredd för en bild och en videoförhandsbild med HTML-bredd, klassregel och inline-stil i stigande prioritet. Behåll bildproportion, spaltgräns, uppspelningsmål och tangentbord. Kontrollera tidigare MDN-exempel och oförändrad utdata för indata utan mediestorlekar, med eventuella tomma metadata redovisade separat.
* Kör 30 parade varv efter ett uppvärmningsvarv per binär med växlande ordning på samma sparade kortdokument, samma maskin, separat process per varv. Mät till ritdata, median och p95 (närmsta rang), högsta RSS för varje körning. Kräv lika resultat mellan språkversioner, samtliga funktionella fall och minst 10 % lägre median utan ökad p95 eller median-RSS för att hävda tidsvinst. Förändrad funktion bedöms separat. Behåll fel och bortfall. Inga slutsatser om hela webbläsaren från detta delprov.

## Resultat den 15 december 2026

[Försöksdata](results/responsive-e47b8e1.json) · [Kommandon i Bee](https://github.com/Jtensetti/queens-hive/commit/5c9f39edcb563b547b2a9194adf55f4db82fadd8) · [Bildval och storlek](https://github.com/Jtensetti/queens-hive/commit/e47b8e1134e710ecbc4831319d03b5953ff78de9) · [Integration](https://github.com/Jtensetti/queens-hive/commit/ec96d7e06651b5a34788c68b8dc6d1713f2b671d) · [Bee](https://github.com/Jtensetti/B/commit/628d879f5d884a0b9cd986594250a4cd321f06bc)

### Vad användaren får

Ett bildkort med en 16 × 16 px reservbild och visningsbredd 160 px begärde alltid reservbilden. Crownboard väljer nu en enda bild ur en giltig lista med breddangivelser. Vid fönsterbredderna 390, 1 024 och 1 440 px hämtade den lokala återspelningen PNG-filer med bredd 640, 640 respektive 1 280 px. Bildens länk och DOM-attributet src var oförändrade. Chromium 158, Firefox 153 och WebKit 26.5 valde samma filer, ritade dem i 160 × 160 och öppnade samma mål. Referensernas klick är skilda från Crownboards verifierade länkmål.

Bee bestämmer prioritet mellan HTML-bredd, stilregel och direkt stil. AppKit känner till den slutliga spaltbredden och zoomnivån. Värdprocessen tolkar srcset och sizes före ordinarie hämtning. Den stöder entydiga w-listor vid täthet 1, enkla px- och vw-längder samt min/max-width. Fullt stöd för picture, täthetsval, behållarenheter, beräknade längder och höjdregler återstår. En större bildfil kan kosta mer i nättrafik och minne. Provets små filer ryms i budgeten.

Ett separat utforskande prov använde alla åtta img med srcset från sparad HTML för Helsingborg, Lund och Trelleborg. För varje bredd skapades ett nytt dokument med endast bildattributen src, srcset, sizes, width och height. Samma adressval som alla tre referenserna i **24/24** fall, tidigare **0/24**. Bara **12/24** gick vidare till den simulerade hämtningen. De tolv Helsingborgsfallen pekade på media.helsingborg.se som förblir utanför tillåtna bildursprung. Detta mäter varken sidornas totala bildlikhet eller liveleverans.

### Kostnad och likvärdighet

| 150 bildkort, separat process | Bee 0181396 | Bee 3902a7f | Bee 628d879f |
| --- | ---: | ---: | ---: |
| Före mediestödet, median / p95 i ms | 31,20 / 37,68 | 30,24 / 48,27 | 20,56 / 29,77 |
| Med mediestödet, median / p95 i ms | 36,08 / 45,96 | 34,09 / 43,89 | 24,37 / 35,17 |
| Med mediestödet, median av högsta RSS i KiB | 10 900 | 10 760 | 9 544 |

Varje rad jämför samma indata på en gemensam Linuxmaskin. Jämför bara inom en rad. Den första serien ärvde Pythonprocessens högsta RSS och utesluts från minnesbedömningen. Den andra inkluderar en liten C-process som isolerar mätningen av barnet. Mellan serierna skiljer även indata och ritkommandon. Det går därför inte att hänföra hela skillnaden mellan raderna till bildstödet. Inga tider inkluderar nätverk, Pythonvärdens bildval, avkodning eller AppKit.

För reproduktion, använd respektive version av Document, mata in 150 kopior av HTML i card.markup på https://example.test/ utan separator och serialisera finish(width=1024) med json.dumps och UTF-8. Kör varje hive-page med fil som in- och utdata. Använd [peak.c](https://github.com/Jtensetti/B/blob/628d879f5d884a0b9cd986594250a4cd321f06bc/experiments/browser-layout/peak.c) i den andra serien. Börja med kandidat, tidigare låst version och main för uppvärmning. Rotera sedan startversionen ett steg per varv. Mät med perf_counter_ns till avslutad process. Samtliga tre versioner gav identiska byte inom respektive serie och samma svar på 128 giltiga och 16 ogiltiga dokument i båda jämförelserna.

På [Bee:s separata prov](https://github.com/Jtensetti/B/blob/73ff906335735ce91530065e6705fc8f3227534a/experiments/browser-layout/README.md#linux--documents-containing-dictionaries) klarade kandidaten alla gränser mot den tidigare låsta versionen. För 100 rutnät steg p95 från 255,71 till 267,12 ms jämfört med Bee main. Försprång på alla arbetslaster är fortfarande öppet.

### Bildprov 54 och nästa jämförelse

Samma 1 280 × 800 och ursprungliga bildmått gav åter 4,55 % för Trelleborg. Vid enbart diagnos av hamnbilden jämfördes Crownboards rader 210–419 med Chrome, heltalsförskjutningar från −90 till +90. Bästa förskjutning var −44 px med 94,68 % inom 16 nivåer per färgkanal. Det är en ledtråd till felet ovanför bilden. Den räknas aldrig in i poängen. Undersök den synliga hopplänken, tangentbordsfokus och navigeringsradens höjd utan att dölja länken för hjälpmedel.

Bland fungerande bildpar mot Chrome nådde Chromium 70/84, Firefox 12/90 och WebKit 4/88 gränsen 98 %. Crownboard nådde 0/82. Liveprovet blandar skillnader i innehåll, fonter, laddningstid och layout. Frys resurser och kontrollera upprepade bilder inom varje referens före slutbedömning. Behåll även det ursprungliga liveprovet.

### Sökning med båda produktversionerna

[30 par per nätprofil](results/search-ec96d7e.json) med tests/bench_saved_search.py --paired-engines, ce935ab och ec96d7e med respektive låsta Bee. Den tidigare sparade Trelleborgssidan kördes över lokal TLS, 1 280 × 800. Första paret per profil var uppvärmning. Alla 120 mätningar hade 52 stilmallar, 18 lyckade skriptsvar, 47 länkar, 1 251 ritkommandon och inga rapporterade skriptfel. Båda skickade rätt sökbegäran vid separat aktivering. Testet avbröt den före nätverket.

| Extra fördröjning | Median till ritdata, ms | p95, ms | Median av värdens högsta RSS, KiB |
| --- | ---: | ---: | ---: |
| 0 ms | 1 160,38 → 1 094,60 | 1 349,47 → 1 199,84 | 52 978 → 49 200 |
| 75 ms | 1 324,39 → 1 220,38 | 1 421,58 → 1 317,35 | 53 164 → 49 342 |

Diagnos utan bildhämtning, avkodning, målning eller resultat från servern. En extra återspelning återskapade respektive kontrollsumma för ritkommandona. Enda ändrade värdet var mediaWidth på 30 positioner. Jämförelsen inkluderar även förändrad skriptplanering. Ingen enskild orsak kan tilldelas hela tidsskillnaden. Vid 0 ms ökade medianen till färdig session från 690,18 till 707,03 ms. Värdprocessens p95 för CPU-tid ökade från 408,03 till 438,24 ms och vid 75 ms från 408,29 till 411,47 ms. Total minnesåtgång inklusive barnprocesser återstår.

I [CI med levande sidor](https://github.com/Jtensetti/queens-hive/actions/runs/49494025999/artifacts/16857906463) fullföljde Trelleborg, Helsingborg och Ystad två sökningar med artikel, Bakåt och en annan artikel. Malmö fick anslutningstimeout. I Lund ändrades adressen men träfflistan gav noll matchningar och två skriptfel. Flikprovet hoppades över för båda och de räknas som bortfall, 3/5 genomförda. DOM-uppslag tog 222,4 ns mot 47,2 ns i Chrome 158. I den separata API-diagnosen fungerade 6/12 i Crownboard och 12/12 i varje referens. Bland de saknade funktionerna finns HTMLVideoElement, MediaSource och Worker. Ett lokalt MP4-prov visar inte att en webbspelare fungerar.

### Nytt regressionstest att uppfylla för Q9 och C2

Den sparade sidans HTML och en extern stilmall begär absolut positionering och clip-path för två hopplänkar. DOM och länkmål finns kvar. CSS-förbehandlingen tappar klippningen före Bee och en vanlig textrad återstår vid index 10 respektive 16. Hur mycket detta bidrar till förskjutningen av hamnbilden är ännu okänt.

I [skip_link_diagnostic](results/responsive-e47b8e1.json) finns ett reducerat, klassoberoende fall och en kontroll utan klippning. De tre referenserna visade vid samtliga tre bredder länken vid Tab och öppnade #content vid Retur. Nästa kandidat ska också hålla rubriken vid y = 0 genom hela det klippta fallet, utesluta en osynlig musyta, behålla hjälpmedelsnoden och visa den vanliga länken i kontrollen. Verifiera med tangentbord, hjälpmedel och bilder vid 390, 1 024 och 1 440 px. Att filtrera bort texten skulle ta bort tangentbordsfunktionen.

### Från miniatyrbild till videovy och Bakåt

[Reproducerbara dokument och råresultat](results/media-history-7a34574.json) · [Test i QH](https://github.com/Jtensetti/queens-hive/blob/7a34574ae4cfe31235f698ad9c0f631154ef9d49/tests/test_responsive_media.py)

Två lokala sidor öppnar /watch med pushState. Båda använder samma bilder och grundadress. Chromium, Firefox och WebKit fick klick och Bakåt via Playwright. Crownboard fick bildens målnod via Session.click och därefter traverse(−1). Filmbegäran avbröts i referenserna. I Crownboard gjordes inga filmbegäranden. Detta prövar navigering, bild och aktiveringsmål. Avkodning, ljud och verkliga musklick på Mac bedöms separat.

| Vid 390, 1 024 och 1 440 px | CB ce935ab | CB ec96d7e | Chromium, Firefox, WebKit |
| --- | --- | --- | --- |
| Växla befintlig video, visa förhandsbild och återställ samma kort | 3/3 med reservbild | 3/3 med rätt bild | 3/3 i varje motor |
| Infoga video via innerHTML och återställ kortet | 0/3 | 0/3 | 3/3 i varje motor |

De tre Bee-versionerna gav exakt samma ritkommandon, aktiveringsmål och fel vid varje steg med den nya motorkoden. Det första fallet finns nu i testsviten. I det andra ändras adressen, men runtime/dom.js tillåter ett begränsat urval inaktiva fragment. Videotaggen skrivs ut som text och återgången ger ett skriptfel. Inför ingen generell öppning för aktiv HTML. Pröva först en isolerad DOM-representation där befintliga kontroller för resursladdning, ursprung, CSP och användaraktivering gäller oförändrat.

### Bee utanför webbläsaren

I [lagerprovet med 5 000 poster](https://github.com/Jtensetti/B/blob/cddccd128b1533bc07bf04669c64c055bec03f7b/experiments/browser-layout/warehouse/README.md) klarade Bee alla tre tids- och minnesgränser mot Node, bara medianen mot Python och ingen mot Go. Samtliga program gav rätt innehåll. Bee hade median 21,65 ms mot Go 23,07 ms, p95 76,74 mot 39,68 ms och högsta RSS i median 15 096 mot 9 548 KiB. Samma Bee-binär som i det första lagerprovet. Delad Linuxvärd med stor variation.

### Vad som faktiskt syns på Mac

[CI 150](https://github.com/Jtensetti/queens-hive/actions/runs/49495791613) · [Källkod](https://github.com/Jtensetti/queens-hive/commit/7a34574ae4cfe31235f698ad9c0f631154ef9d49) · [Testbygge för Apple Silicon](https://github.com/Jtensetti/queens-hive/actions/runs/49495791613/artifacts/16857498348) · [Originalbilder](https://github.com/Jtensetti/queens-hive/actions/runs/49495791613/artifacts/16857658154) · [Testbygge för Intel](https://github.com/Jtensetti/queens-hive/actions/runs/49495791613/artifacts/16858636481) · [Intel-bilder](https://github.com/Jtensetti/queens-hive/actions/runs/49495791613/artifacts/16858506842)

På både Intel och Apple Silicon krympte loggan på Hacker News från 600 × 600 till 18 × 18 px i både startsidans och nyhetslistans skärmbilder. I det första fönstret syns nu åtta rubriker i stället för två. Fortfarande för mycket luft mellan raderna och ofullständig tabellayout. Bilderna kommer från två olika livehämtningar. Röster, ålder och artiklar kan ha ändrats. Det här är en observation av loggans storlek och synligt innehåll, ingen poäng för bildlikhet.

| CI 144, d6981f4 | CI 150, 7a34574 |
| --- | --- |
| ![Före bildbredd i Bee](results/media-7a34574/hacker-news-before.png) | ![Efter bildbredd i Bee](results/media-7a34574/hacker-news-after.png) |

För det kontrollerade Mac-provet visar originalbildernas färggränser två fält om 160 × 160 px vid 390, 1 024 respektive 1 440 px fönsterbredd. De innehåller en bildlänk och en förhandsbild. Den tidigare MDN-sidan, det separata miniatyrprovet, Wikipedia, Trelleborgs resultatsida och den nya flikens viloläge gav oförändrade PNG-filer på Apple Silicon. YouTube var tomt med blockerad skriptkörning enligt CSP. Vimeo hade tre videoelement och tre posterattribut men ingen hämtad bild eller spelkontroll. Lokalt MP4-prov med paus och spolning samt MDN-provet är separata från dessa misslyckanden.

### Kommandon i adressfältet

Bee returnerar nu samtliga 15 kommandon för ett ensamt kolon, tidigare åtta. Fliksökningen har kvar sin egen gräns. I det första Mac-provet gick det inte att bekräfta sista raden. Med riktiga köade tangentbordshändelser nådde markeringen slutet. Då visade ec96d7e att raden gick utanför den synliga bredden med 11 punkter på Apple Silicon och 13 på Intel. I 7a34574 mäter appen bredden när rullningslisten har fått sin plats. Beskrivningar och kortkommandon får en egen kolumn. Samma kontroll kräver att hela raden syns både vid hopp till slutet och tillbaka. Hjälpmedelsetiketten testas i kod. Riktiga användarprov och VoiceOver återstår.

| Mellanversion ec96d7e | Rättad 7a34574 |
| --- | --- |
| ![Kortkommandon avklippta](results/palette-7a34574/before-start.png) | ![Läsbara kortkommandon](results/palette-7a34574/after-start.png) |
| ![Sista raden utanför spalten](results/palette-7a34574/before-end.png) | ![Hela sista raden syns](results/palette-7a34574/after-end.png) |

### Ny Bee-kandidat för nästa integration

[Bee c8e67d3c, protokoll och rådata](https://github.com/Jtensetti/B/blob/a283fae208c4837405b21675d2547a331f225c45/experiments/browser-layout/warehouse/INLINE.md) lagrar upp till fyra nycklar direkt i små tabeller. Med oförändrad QH 7a34574 klarade både den låsta och den experimentella versionen 753/753 lokala Linuxprov. Kandidaten gav samma utdata för 128 dokument och 16 avvisade fel. I en separat serie med 32 par för 150 bildkort sjönk medianen från 34,24 till 30,48 ms och p95 från 47,44 till 39,91 ms. Högsta RSS i median ökade från 9 592 till 9 720 KiB. Ett annat test körde samtidigt slumpmässigt genererade indata under en del av serien.

I ett nytt lagerprov med samma konkurrenter hade Bee median 14,53 ms mot Go 22,80 ms och p95 24,19 mot 30,77 ms. Go behövde 1 580 KiB mindre minne. Jämför enbart inom varje serie. QH behåller den testade revisionen 628d879f tills de övriga arbetslasterna, bilder och plattformar också har kontrollerats.

### Parallell utvecklingsgren

Den låsta utvecklingsversionen innehåller b44ecff. Den senare [aa8ff74](https://github.com/Jtensetti/queens-hive/commit/aa8ff747610aadc30ac44803185f1d816b817410) på ux/first-navigation provades också tillsammans med 7a34574 i en separat, lokal arbetskopia. De fyra filerna från den grenen låg oförändrade i trädet 631053385156bc0a929839a3bf116d2796a32431 och 758/758 tester gick igenom. Det är ingen publicerad kombination. [Grenens egna liveprov](https://github.com/Jtensetti/queens-hive/actions/runs/49495532728/artifacts/16858255946) gav fortsatt 3/5 kommunflöden. I ett separat frågeprov utan skript gav Mojeek HTTP 403, DuckDuckGo öppnade en artikel och gick tillbaka och övriga två gav ingen styrkt artikel. Ingen automatisk växling. Nästa steg är att jämföra Lund med komplett återspelning av resurser och svar innan ytterligare ändringar i skriptplaneringen.

### Bildprov 55 och jämförbarhet

[Alla 100 adresser med bortfall och poäng](results/visual-54-55.json) · [Körning och referenser](https://github.com/Jtensetti/queens-hive/actions/runs/49492943077/artifacts/16857933791) · [Sidbilder](https://github.com/Jtensetti/queens-hive/actions/runs/49492943077/artifacts/16858038282)

Bildprov 55 körde e47b8e1, före integreringen av skriptändringen och slutlig justering av kommandolistan. Första försöket avbröts i kön före start. Bara det avbrutna bildjobbet kördes om. Adresser, ordning, bildstorlek och webbläsarversioner var samma i prov 54 och 55. Crownboard fångade åter 84 av 100 sidor. Här är utfallet vid gränsen 98 % och förändringarna bland par där båda mätningarna finns.

| Referens | Minst 98 % i prov 55 | Högre | Lika | Lägre | Nya par | Förlorade par |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Chrome | 0/83 | 32 | 24 | 26 | 1 | 0 |
| Chromium | 0/79 | 14 | 45 | 18 | 2 | 0 |
| Firefox | 0/80 | 17 | 47 | 16 | 0 | 3 |
| WebKit | 0/82 | 18 | 50 | 13 | 1 | 0 |

Hacker News steg från 58,14 till 83,21 % mot Chrome. Trelleborg låg kvar på 4,55 %, verifierat från båda bildparen. Största tappet mot Chrome var Lund från 5,55 till 3,30 %. En ny driftbanner syns i andra bilden. Det går inte att fördela skillnaden mellan innehåll och motor med liveprovet.

För 59 av 84 gemensamma bilder var varje RGB-pixel i Crownboard identisk mellan körningarna. Av dessa hade 57 en Chromepoäng båda gångerna. Ändå ändrades poängen för 34 av dem, 19 upp och 15 ned. Det visar att även den andra bilden påverkar slutsatsen. Av referenserna mot Chrome nådde Chromium 74/87, Firefox 11/89 och WebKit 3/91 gränsen. För nästa jämförelse behövs versionslåsta resurser och upprepningar av samma referens med samma fonter, grafikskala, tidpunkt och laddningsvillkor. Räkna fortsatt varje bortfall.
