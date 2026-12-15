# Så avgör vi om Queen’s Hive är bäst

[Delmålen](MAL.md) gäller varje produktionslikt bygge. Protokollet är ett mål för kommande mätningar. Bestäm uppgifter, urval, gränser och hantering av bortfall innan första körning. Byt aldrig ut ett misslyckat försök mot ett omprov.

## Vad användaren måste kunna göra

1. Börja med ny profil och tom historik. Öppna en adress utan att skicka den till en sökmotor. Sök sedan med Mojeek, byt leverantör och bekräfta nästa fråga själv. Kontrollera mottagare, öppnad artikel och Bakåt. Testa även efter omstart.
2. Börja på kommunens startsida. Sök *bibliotek*, öppna en träff, gå bakåt, sök *bygglov* och öppna en annan artikel. Spara synligt resultat, nåbar kontroll, adressändring, sökord i artikelns titel och innehåll samt antal nätanrop. Jämför med direktlänken till resultatlistan. Ett klick på en gammal menylänk räknas aldrig som träff.
3. Prova e-post, dokumentredigering, karta, köpflöde fram till betalning, offentlig tjänst, uppladdning och nedladdning med testkonton och påhittade uppgifter. Kontrollera korrekt lagring, tangentbord, zoom, fokus, textmarkering, urklipp, inmatningsmetod och hjälpmedel. Testa inga verkliga köp.
4. Starta film, växla till helskärm, pausa, spola ±10 s när mediet tillåter det, välj textning, lämna helskärm och fortsätt från samma position. Kontrollera ljudsynk, tappade bildrutor, strömning, minne och att ljudet upphör när fliken stängs. Respektera sidans kontroller, åtkomstvillkor och användarens val.

## Snabbast där det märks

Mät från bekräftelse till att rätt träff syns och kan öppnas. Bevisa detta med ett verkligt klick och ett separat facit för målsidan. Första innehåll (FCP), största innehåll (LCP), tid tills uppgiften är möjlig och inmatningsfördröjning redovisas var för sig. Tid till ritdata, en HTTP-status och resultat från syntetiska arbetslaster får egna serier.

1. Skapa ett protokoll per enhet med `python3 tests/score_performance.py --template macos > plan.json`. Övriga val är `windows`, `linux`, `ios`, `android` och `grapheneos`.
2. Ange hårdvara, OS, skärm, nät och webbläsarnas versioner och motorer. Behåll obligatoriska produkter och lägg till övriga utmanare före provet. Lås en komplett återspelning med resurser, uppgift och förväntat utfall per sida. Hasha också den färdiga planfilens exakta byte med SHA-256. Kör även motsvarande uppgifter på levande webbplatser i en separat serie.
3. Kör i roterande ordning med samma energiinställning, upplösning, nätprofil, jämförbar temperatur och inga tillägg. Låt kall start använda en tom profil. Värm den andra profilen en gång utanför mätningen. Håll profilerna åtskilda per produkt och sida. Mät hela processträdet, inklusive GPU och hjälpprocesser. Dokumentera mätverktyg, tidskälla och hur energi och delat minne fördelas.
4. Skriv en JSON-rad per försök enligt `python3 tests/score_performance.py --help`. Behåll fel, krascher och avbrutna försök. Arkivera rådata och facit. Kör `python3 tests/score_performance.py plan.json runs.jsonl > report.json`. Kontrollera även att varje resultat går att spåra till instrumentloggar och en fungerande uppgift. Verktyget kan inte bevisa att insamlade värden är äkta.
5. Varje produkt behöver minst 1 200 försök per enhet, fördelade på 20 sidor, kall och varm cache och 30 omgångar. Varje av de 40 grupperna måste vara komplett. För varje tidsmått ska medianen vara minst 10 % lägre än den bästa referensens. P95 för alla mått samt median för minne och energi får vara högst 5 % sämre än bästa referens. Redovisa också median för CPU. Utgångskod 0 anger uppnådda sifferkrav, 1 missade eller ofullständiga grupper och 2 ogiltigt underlag.

Kör dessutom oförändrade, versionslåsta Speedometer, JetStream och MotionMark när de kan köras korrekt. Rapportera vilka delar som saknas tills dess. Håll isär motorfamiljer och produkter som delar motor.

### Svåra webbappar och oberoende prov

Behåll kommunflödena som regressionstest av sökning, dynamiska träffar och Bakåt. Förregistrera även följande uppgifter. Lås version, innehåll, kontrollsummor och förväntat synligt utfall före jämförelsen. Redovisa varje utebliven handling även om andra delar lyckas.

| Prov | Vad ska fungera och mätas? |
| --- | --- |
| [BrowserBench](https://browserbench.org/) | Kör hela Speedometer för respons i webbappar, JetStream för JavaScript och WebAssembly och MotionMark för grafik. Spara versioner, delresultat och råutdata separat. En svit som stannar saknar giltigt resultat. |
| [Web Platform Tests](https://github.com/web-platform-tests/wpt) och [Test262](https://github.com/tc39/test262) | Lås revision och kör webbstandarder respektive ECMAScript. Räkna fel, avbrott, uteslutningar och uteblivna delprov separat. Jämför samma test-ID i varje motor. |
| YouTube och en andra oberoende videotjänst | Sök fram en förvald allmänt tillgänglig film, starta från träfflistan, byt kvalitet, spola, texta, gå till helskärm och tillbaka. Mät tid till första visade bild, ombuffring, tappade bildrutor, ljudsynk och energi. Logga vilka steg som faktiskt gick att nå. |
| [Media Source](https://github.com/web-platform-tests/wpt/tree/master/media-source) och lokala testströmmar | Spela samma segment med växlande bandbredd och ett avbrott. Verifiera tidslinje, återhämtning och avkodning oberoende av annonser och liveinnehåll. Rapportera inbyggd spelare separat från webbspelaren. |
| Kartor och redigering i webbläsaren | Panorera och zooma i en låst kartvy. Öppna ett stort testdokument, markera, redigera, ångra och kontrollera innehållet efter omladdning. Spara svarstid, långa bildrutor och minnestopp per uppgift. |

Behåll normalt skydd, användarens val och alla verifieringssteg. Logga spärrar, samtycke, geografiska skillnader och olika annonser. Avstå från en tidsjämförelse när arbetet skilde sig. Mät från en extern monoton klocka till synligt resultat. En returnerad HTML-sida eller en startad spelare räcker inte.

### Bildbevis för videospelaren och webbsidor

Vid ändringar som utlöser bildprovet sparar `[screens]` i commitmeddelandet artefakten `Crownboard-pages` i sju dagar. Filen `0.png` motsvarar första adressen i `report.json`. Behåll också varje rad som saknar PNG. Bildprovet ritar den första vyn på 1 280 × 800 med Mac-appens egen rityta. Öppna sidan i appen för att prova klick, fokus och fortsatt navigering.

I `Fullscreen-arm64` och `Fullscreen-x86_64` innehåller `screens/status.json` utfallen för de extra sidproven med `[screens]`. Jämför `video-thumbnails.png` (lokal bildlänk och två videoelement) med `mdn-video.png` (publik sida). Kontrollera förhandsbild, reservtext och spelknapp var för sig. Ett tomt dokument räknas som fel även när den tomma ritytan finns sparad. Prova YouTube och Vimeo separat från direktlänken till MP4.

Granska `video-playing-window.png` och `video-paused-window.png` för bild och reglage tillsammans. Om operativsystemet saknar fönsteråtkomst eller videolagret blir svart, markera bildbeviset som ofullständigt. Filen `video-decoded-frame.png` visar en avkodad bildruta ur lokala filmdata. Filer med `-controls` visar appens vy och kan sakna filmens bildlager. Filer med `seek-` visar tidslinje och ljud i ett avsiktligt svart 25-sekundersklipp.

Kör `python3.15 tests/benchmark_api_compare.py --browser crownboard` som lokal förkontroll. Upprepa med `chromium`, `firefox` och `webkit` i en separat Pythonmiljö med Playwright. Provet körs utan nät. Tolv kontroller täcker enskilda anrop eller förekomst av gränssnitt. Returkod 1 visar saknat stöd. Ingen poäng beräknas och godkänd förkontroll ersätter aldrig en full svit. För uppspelning av sparade söksidor använder `tests/bench_saved_search.py --paired-engines` respektive revisions byggda motor och kontrollerar binärernas SHA-256 före och efter körningen.

För att lokalisera första felet i Speedometer 3.1, kör `python3.15 tests/benchmark_startup.py <inspelning>` och upprepa med `--browser chromium`, `firefox` och `webkit` i referensmiljön. Använd samma ursprungliga HTML, CSS, moduler, bilder och svarshuvuden enligt skriptets filförteckning. Jämför kontrollsummor, synlig knapp, klick, aktiv sektion och antal ramar efter 300 ms. Redovisa fel före och efter klick. Redovisa skapad ram och första försök att hämta ramens dokument separat. Kräv båda för godkänd start. Matcha den faktiska adressen i ramens src mot den efterföljande förfrågan i inspelningen. Saknad resurs före klick ogiltigförklarar starten. En efterföljande begäran om arbetslast stoppas avsiktligt. Endast en separat, oförändrad och fullföljd svit får ge en poäng.

Kör även `python3 tests/history_compare.py --browser firefox` med Firefox, Chromium och WebKit separat. Ange `--executable` för ett eget binärval. Jämför mot `python3.15 -m unittest discover -s tests` i Crownboard. Kontrollera fem historikflöden, begäranden per dokument och 34 tidskontroller. En förändrad URL räcker aldrig som enda bevis för ett fungerande sökresultat.

I Mac-bygget sparas fönstrets innehåll vid sökning, återgång och interaktion på MDN. Med `[screens]` i den sista commit-raden körs också `tests/visual/benchmark_snapshots.py` med Crownboard och appens ritkod vid 1280 × 800. Kontrollera `screens/status.json` för fel även när en PNG finns. Bilderna från dessa testsidor visar enskilda tillstånd. Behåll den låsta bildjämförelsen som eget prov.

### Slutprov för prestanda

Kör även `python3 tests/score_performance.py --eleven plan.json runs.jsonl` på samma rådata. Den vanliga körningen mäter fortfarande delmål 6. Slutprovet i [11/10](ELVA.md) skärper kraven för alla sju mått i var och en av de 40 grupperna. Medianen ska vara minst 10 % lägre och p95 minst 5 % lägre än den bästa referensen för respektive värde. CPU, minne och energi omfattas också. En saknad, dubblerad eller felaktig observation hindrar godkänt resultat.

Varje omgång är ett oberoende block med en körning per produkt. Slumpa och balansera ordningen före provet. Lås versioner, bygghashar, inställningar, mätverktyg, ordning och temperaturintervall i planen. Arkivera tid, ordning, temperatur och utfallsbevis per omgång i en separat instrumentlogg med kontrollsumma. Verifiera parningen mot den loggen. Verktyget parar enbart på sida, cache och omgångsnummer.

För varje mått mot varje referens ska fler vinster än slumpen rimligen förklarar kunna visas. En vinst kräver ett strikt lägre värde inom paret. Oavgjort ger ingen vinst. Använd ett ensidigt exakt binomialprov mot 50 % med högst 5 % felrisk per jämförelse. Vid 30 omgångar krävs minst 20 vinster. Rapporten visar `target`, `required_wins`, `paired_wins` och missade gränser i kompletta grupper. Alla jämförelser måste passera. Detta styrker vinstfrekvensen under provets antaganden. Det ger inget konfidensintervall för storleken på tidsvinsten. Mät motorerna i en egen serie med samma uppgift och jämförbara värdprogram.

## Säkerhet som går att pröva

För varje plattform ska den egna motorn ha en dokumenterad hotmodell, en ansvarig för varje risk, ett negativt test och en logg över omprov. Jämför skydd för dokument, ursprung, profiler, lagring, tillägg, avkodare, behörigheter, certifikat, CSP, nätförfrågningar, lösenord och uppdateringar. Kontrollera att Bakåt, återställning och flikbyte aldrig upprepar ett nekat anrop automatiskt. Förkastade certifikat, nekad behörighet, skadade uppdateringar och osäker profilväxling ska stoppas även efter omstart.

Inget försprång får hävdas medan ett relevant jämförelseskydd saknas, dokument eller avkodare saknar tillräcklig processisolering, allvarliga fel är öppna eller oberoende granskning med omprov återstår. För att visa ett försprång krävs också dokumenterad riskminskning jämfört med starkaste tillgängliga skydd i minst ett kontrollerat scenario per plattform. Ett färre antal kända fel bevisar inget om en mindre granskad produkt.

## Lättast att förstå och mest omtyckt

Använd [Material 3](https://m3.material.io/develop), [Androids tillgänglighetsråd](https://developer.android.com/guide/topics/ui/accessibility/apps), [Apples knappråd](https://developer.apple.com/design/human-interface-guidelines/buttons) och [Apples råd om tillgänglighet](https://developer.apple.com/design/human-interface-guidelines/accessibility) för granskning. Visa den vanligaste handlingen först. Kalla den **Öppna**, **Sök** eller **Bakåt** efter vad som händer. Skilj webbplatsens egen sökning från webbsökning. Tillåt alltid återgång till adress och flikar även med tangentbord eller skärmläsare.

- Kontrollera 390, 1 024 och 1 440 punkter, 200 % text, ljust och mörkt läge samt minskad rörelse. Sikta på minst 44 × 44 punkter på iOS och 48 × 48 dp på Android för appens tryckytor. Sidans bredd ska fylla hela tillgängliga visningsytan. Respektera sidans egen maxbredd och enhetens säkra yta. I helskärm ska appens adressfält och flikar lämna hela sidan fri efter navigering.
- Första provet kräver minst 9 av 10 nya användare som klarar samtliga fem uppgifter i delmål 8 utan hjälp. Slutprovet kräver minst 30 nya användare per plattform. Variera ordningen mellan webbläsare. Rapportera andel lyckade uppgifter, tid, felklick, hjälpbehov och bortfall per uppgift. Kräv minst samma framgång och högst lika många fel som bästa jämförbara produkt samt lägre mediantid. Testa tangentbord, skärmläsare och stor text separat.
- Jämför samma innehåll och uppgifter med Arc där tillgängligt samt plattformens standardwebbläsare. Dölj produktnamn där det går och slumpa ordningen. Låt varje deltagare bedöma tydlighet och utseende oberoende. Räkna oavgjort och bortfall i nämnaren. Kräv minst två tredjedelar för Queen’s Hive i varje par och redovisa osäkerheten. Det beskriver panelens preferens.

## Avslut

Spara bygge, källrevision, metod, verifierbara utfall och försämringar tillsammans. En ofullständig referens, saknad fysisk enhet, saknat oberoende omprov eller ett uteblivet användartest lämnar målet öppet. Gör en ny bedömning efter tre kompletta kandidater med oförändrade kriterier och 30 tidigare oanvända kontrollsidor.

[Kontrollgruppen](kontrollgrupp.tsv) är låst före första provet med SHA-256 `f7d7032e379c3ab7faceed746dae0f107674dfce559a4bccd96c61050a729585`. Använd den först vid slutprovet. Spara även bortfall. Om gruppen sedan används för utveckling behövs en ny oanvänd grupp inför nästa oberoende kontroll.
