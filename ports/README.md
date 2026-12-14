# Queen’s Hive i läsläge

Skriv **trelleborg.se** i fältet mitt på skärmen och välj **Öppna**. Skriv **bibliotek i Trelleborg** och välj **Sök** för en webbsökning. **Mojeek** är förvalt. Under **Sökmotor** kan du välja **Qwant**, **DuckDuckGo** eller **Google**. Appen kommer ihåg valet på enheten när du startar om den.

En sökning skickas först när du väljer **Sök** eller trycker på retur. Vissa sökmotorer kräver JavaScript eller en verifiering som läsläget saknar. Välj då **Byt sökmotor**, välj en annan tjänst och tryck på **Sök** igen. Appen behåller den inskrivna sökningen i flikens tillfälliga historik. Ett byte av sökmotor skickar ingen ny sökning.

Välj **Visa sidans paneler** för att läsa text och följa länkar i stängda menyer som använder HTML-attributet `popover`. Välj **Dölj sidans paneler** för att återgå till artikeln. Du kan fälla ut och stänga panelerna utan att ladda om sidan eller skicka det du skrivit i sökfältet. Läsläget samlar panelerna under samma knapp och prioriterar artikeln när sidan innehåller fler än 500 rader.

När läsläget känner igen en begäran om verifiering visas webbplatsens läsbara instruktioner. **Bakåt** och flikbyte visar därefter ett besked utan att skicka frågan igen. **Försök igen** skickar din ursprungliga sökning på nytt.

Ibland leder en sökträff till en tom mellansida. Om den innehåller en entydig HTTPS-adress för omedelbar vidarebefordran kan du välja **Fortsätt till** följt av webbplatsens namn. Kontrollera namnet innan du väljer. **Bakåt** tar dig direkt till träfflistan.

Fältet försvinner när du öppnar sidan. Välj **Webbadress** eller Ctrl+L på datorn, **Adress** på Android eller sidans namn överst på iPhone för att visa fältet igen. På Android finns **Ny flik** under **Flikar**. Följ en länk. Välj **Bakåt** för att gå tillbaka. **Ny flik** öppnar en tom sida och **Flikar** visar dina öppna sidor.

| Plattform | Starta testversionen | Bygg från repots rot |
| --- | --- | --- |
| Windows x64 | Packa upp mappen och öppna QueensHive.exe. | Kör `bash ports/desktop/build.sh` med Git Bash och JDK 17. |
| Linux x64 | Packa upp arkivet och kör `QueensHive/bin/QueensHive`. | Kör `bash ports/desktop/build.sh` med JDK 17. |
| Android 9+ | Installera debug-APK:n på en testenhet. | Kör `cd ports/android && gradle assembleDebug assembleRelease` med Java 17, Gradle 8.11.1 och Android SDK 35. |
| iOS 16+ | Starta en iPhone-simulator på Apple Silicon och kör `xcrun simctl install booted .build/iphonesimulator/QueensHive.app` följt av `xcrun simctl launch booted io.tensetti.hive.reader`. | Kör `bash ports/ios/build.sh iphonesimulator` eller `bash ports/ios/build.sh iphoneos` på Mac med Xcode. En fysisk telefon kräver separat signering och provisionering. |

Datorpaketen innehåller en Java-miljö. Vid ombyggnad behöver du flytta undan ett eventuellt tidigare paket med namnet .build/QueensHive. GitHub Actions bygger paketen under **Queen’s Hive readers** och **Queen’s Hive iOS**.

## Begränsningar

**Sök på** följt av webbplatsens namn söker på den öppna sidan. Skriv en fråga i det tomma fältet och bekräfta den. Läsaren erbjuder det för enkla GET-formulär med ett enda sökfält på samma HTTPS-ursprung. Den skickar inga dolda fält eller förifyllda värden. Webbsökningen i adressfältet fungerar separat.

Träfflistor och vanliga länkar går att läsa även när de ligger inuti ett formulär. En webbplats som skapar träffar med JavaScript behöver fortfarande motorstöd.

Det här är försöksversioner för att läsa offentliga HTTPS-sidor. Använd dem inte för känsliga uppgifter. De visar text och länkar från HTML eller ren text, högst 2 MB och 500 textavsnitt i HTML. Sidor laddas om när du byter flik. Historiken finns bara i minnet. JavaScript, inloggningar, bilder, CSS-layout, lösenordsvalv och profilhantering ingår inte. Anslutningarna följer plattformens TLS-stöd. De har inte Mac-appens valbara krav på nyckelutbyte.

Windows, Linux och Android använder samma Java-kod för historik och sidläsning samt [jsoup](https://jsoup.org/license) för HTML-tolkning. På iOS används SwiftUI och systemets libxml2. Den fullständiga Crownboard-motorn används i [Mac-appen](../README.md).

## F-Droid

Samma Android-källkod används för det osignerade releasepaketet och F-Droid. Appens ID är `io.tensetti.hive.reader`. Endast internetbehörighet begärs. Verktyget förutsätter godkända SPDX-licensrader i källfilerna under android och shared.

Kör `python3 ports/fdroid/metadata.py > /tmp/io.tensetti.hive.reader.yml` från en ren, publicerad revision. Granska licens, beroenden, byggverktyg och metadata i fdroiddata. Kör sedan `fdroid lint io.tensetti.hive.reader` och `fdroid build io.tensetti.hive.reader` före inlämning. En genererad fil innebär inte att appen är publicerad.

## Testa utan instruktioner

Ge en förstagångsanvändare tre uppgifter. Be personen öppna example.org, öppna en andra sida utan att stänga den första och hitta tillbaka till första fliken. Visa inga kortkommandon. Anteckna första klicket, om hjälp behövdes och om båda sidorna finns kvar. Registrera inga privata adresser. Automatiska tester kan kontrollera knappflöden men avgör inte om en ny användare förstår gränssnittet.

### Paneler och sökning 14 december 2026

På en sparad startsida från Helsingborg flyttas 19 av 205 rader och 17 av 134 länkar till **Visa sidans paneler** i både Java och Swift. Ett stängt sökformulär blir inte sidans sökfält. Artikeln har företräde inom gränsen på 500 rader. [Tre parade mätserier](qa/panels-a7baefe.json) visar något högre allokering i Java och varierande tolktid.

[Linuxprovet 8638050](https://github.com/Jtensetti/queens-hive/actions/runs/49338502556/artifacts/16781964474) prövade även Crownboard med den första låsta frågan utan skript och underresurser. DuckDuckGo öppnade en träff och gick tillbaka. Mojeek svarade 403. Qwant och Google svarade 200 utan verifierad träff. Det är ett enstaka motorprov. Samtliga läsarplattformar behöver fortfarande egna nätprov.

### Sökprov 13 december 2026

Läsarna använder samma [20 låsta frågor](../tests/search-queries.sv.json) som Mac. Testerna anropar varje valbar tjänsts adressfunktion lokalt. Inga frågor skickas. Java-koden för Windows, Linux och Android samt iOS-koden gick från 64/80 till 80/80 var på Mac med JDK 17 respektive Swift. Skyddsfall omfattar bland annat inloggningsuppgifter, filvägar och kodade adresser. Testerna körs från repots rot som en del av skrivbordsbygget och iOS-kontrollen. De visar att användarens text hamnar i rätt sökadress. Återkomst från verkliga resultat och verifiering på enheter återstår. Läsläget kan fortfarande inte skapa kommunens JavaScript-styrda sökresultat.

### Mellansidor och historik, 13 december 2026

Ett sparat svar från en sökträff för den första frågan hos DuckDuckGo återspelades med sitt CSP-huvud. Både Java och Swift gick från noll läsbara rader till en bekräftelselänk med rätt adress till Trelleborgs bibliotek. Länken kommer från ett omedelbart HTML-direktiv i noscript. Inget skript kördes. I den lokala Swing-kontrollen vid 620 × 430 och 1000 × 720 valdes länken och historiken återställde frågan. Provet omfattade ingen ny nätbegäran. Sidor med synlig verifieringstext, okända eller begränsande CSP-direktiv, dubbletter och fördröjda eller ogiltiga mål ska inte få någon sådan länk.

[Java](shared/ReaderTest.java) och [Swift](ios/ReaderTest.swift) kontrollerar även Framåt och tom flik. Båda behöll 80 av 80 låsta adressval. Android-koden kompilerades lokalt och iOS-läsaren kompilerades för simulator och enhet. Det här är delprov för läsläget. Fulla nätflöden i användargränssnittet och verkliga enheter återstår.

## Aktuella testbyggen

Testade den 14 december 2026. GitHub kräver inloggning och sparar paketen under begränsad tid. Packa upp det hämtade arkivet. På Mac finns appen i det inre arkivet `QueensHive-mac.zip`.

| Plattform | Testpaket | Vad som har kontrollerats |
| --- | --- | --- |
| Mac med Apple Silicon | [Crownboard ea86d0a](https://github.com/Jtensetti/queens-hive/actions/runs/49284829019/artifacts/16750987369) | [AppKit och 456 tester](https://github.com/Jtensetti/queens-hive/actions/runs/49284829019/job/151638840966), [bilder vid 1 024 punkter](https://github.com/Jtensetti/queens-hive/actions/runs/49284829019/artifacts/16750602696) |
| Mac med Intel | [Crownboard ea86d0a](https://github.com/Jtensetti/queens-hive/actions/runs/49284829019/artifacts/16751138160) | [AppKit och 456 tester](https://github.com/Jtensetti/queens-hive/actions/runs/49284829019/job/151638840892), [bilder vid 1 920 punkter](https://github.com/Jtensetti/queens-hive/actions/runs/49284829019/artifacts/16750608402) |
| Windows | [Läsläge 62ba0f3](https://github.com/Jtensetti/queens-hive/actions/runs/49237425466/artifacts/16727637228) | [Fönster och navigering](https://github.com/Jtensetti/queens-hive/actions/runs/49237425466/job/151475544924), [bilder](https://github.com/Jtensetti/queens-hive/actions/runs/49237425466/artifacts/16727671832) |
| Linux | [Läsläge 62ba0f3](https://github.com/Jtensetti/queens-hive/actions/runs/49237425466/artifacts/16727252984) | [Fönster och navigering](https://github.com/Jtensetti/queens-hive/actions/runs/49237425466/job/151475544920), [bilder](https://github.com/Jtensetti/queens-hive/actions/runs/49237425466/artifacts/16728051880) |
| Android | [Läsläge 62ba0f3](https://github.com/Jtensetti/queens-hive/actions/runs/49237425466/artifacts/16728366925) | [Debugpaket och osignerat paket](https://github.com/Jtensetti/queens-hive/actions/runs/49237425466/job/151477135659). Enhetsprov och licensbeslut för F-Droid återstår. |
| iOS | [Läsläge cc8fec8](https://github.com/Jtensetti/queens-hive/actions/runs/49241462062/artifacts/16729636771) | [Bygge och tester](https://github.com/Jtensetti/queens-hive/actions/runs/49241462062/job/151488755208), [iPhone 16 Pro-simulator](https://github.com/Jtensetti/queens-hive/actions/runs/49241462062/artifacts/16729223354). Sökfältet och sökknappen har olika VoiceOver-namn. Fysisk telefon kräver signering. |

Båda Mac-byggena klarade sökning på trelleborg.se, artikel, Bakåt och en ny sökning till en annan artikel. Webbplatsen fick hela fönsterbredden. I läsläget på Windows och Linux rullar webbplatsens sökfält bort med innehållet. [CORS-, XHR- och CI-kontroll för Mac](../docs/results/cors-xhr-ea86d0a.json), [kontroll av läslägen](../docs/results/readers-62ba0f3.json), [iOS-kontroll](../docs/results/ios-accessibility-cc8fec8.json) och [kvarstående hinder](../docs/MAL.md#sokning-i-alla-klienter).

## Tidigare testbyggen

### Tidigare paket från 14 december 2026

Paketen kontrollerades den 14 december 2026. Välj paket efter datorns processor eller telefonens system. GitHub kräver inloggning för hämtning och sparar paketen under begränsad tid.

| Plattform | Testpaket | Vad som har kontrollerats |
| --- | --- | --- |
| Mac med Apple Silicon | [Hämta Crownboard 3b804ee](https://github.com/Jtensetti/queens-hive/actions/runs/49190460149/artifacts/16708605758) | [AppKit och 351 tester](https://github.com/Jtensetti/queens-hive/actions/runs/49190460149/job/151325698540), [bilder vid 1 024 punkter](https://github.com/Jtensetti/queens-hive/actions/runs/49190460149/artifacts/16708795012) |
| Mac med Intel | [Hämta Crownboard 3b804ee](https://github.com/Jtensetti/queens-hive/actions/runs/49190460149/artifacts/16708667802) | [AppKit och 351 tester](https://github.com/Jtensetti/queens-hive/actions/runs/49190460149/job/151325698574), [bilder vid 1 920 punkter](https://github.com/Jtensetti/queens-hive/actions/runs/49190460149/artifacts/16708523739) |
| Windows och Linux | [Windows](https://github.com/Jtensetti/queens-hive/actions/runs/49189086904/artifacts/16707431575) och [Linux](https://github.com/Jtensetti/queens-hive/actions/runs/49189086904/artifacts/16707536151) i läsläge 0107c07 | [Verifieringskrav, Bakåt och nytt försök](https://github.com/Jtensetti/queens-hive/actions/runs/49189086904) |
| Android | [Läsläge 0107c07](https://github.com/Jtensetti/queens-hive/actions/runs/49189086904/artifacts/16707546188) | Byggt debugpaket och osignerat paket. Enhetsprov och licensbeslut för F-Droid återstår. |
| iOS | [Läsläge 0107c07](https://github.com/Jtensetti/queens-hive/actions/runs/49189086875/artifacts/16707860515) | [Start på iPhone 16 Pro-simulator](https://github.com/Jtensetti/queens-hive/actions/runs/49189086875/artifacts/16707787240). Fysisk telefon kräver signering. |

I läsläget visar adressfältet den öppna verifieringssidans adress. Välj **Byt sökmotor** om du vill redigera den ursprungliga frågan. Ett byte skickar ingen ny fråga. [Paket och bildkontroller](../docs/results/reader-archives-0107c07.json) omfattar Windows, Linux, Android och iOS.

På båda Mac-datorerna gick det att söka på trelleborg.se, öppna en träff, gå tillbaka och öppna en annan artikel efter en ny sökning. Sidan fick hela fönsterbredden. Träffarna har nu 16 pixlars mellanrum. Du kan klicka i kanten av en träff eller använda Tab och Retur för att öppna den. Se [delmål och mätresultat](../docs/MAL.md).

### Verifierade testbyggen 13 december 2026

[Bedömningsgrunderna](../docs/MAL.md) gäller samtliga plattformar. Ett lyckat bygge eller ett prov med sparade svar räcker inte för att påvisa att en hel webbuppgift fungerar på en enhet. GitHub sparar testpaketen under en begränsad tid.

| Testbygge | Utfört prov | Fortfarande öppet |
| --- | --- | --- |
| [Mac, Apple Silicon](https://github.com/Jtensetti/queens-hive/actions/runs/49153820207/artifacts/16693533398) och [Intel](https://github.com/Jtensetti/queens-hive/actions/runs/49153820207/artifacts/16693338601) | [6103f5c](https://github.com/Jtensetti/queens-hive/actions/runs/49153820207) klarade 145 projekttest. Trelleborgs sökfält, artikel, Bakåt, ny fråga och en annan artikel i AppKit. Full bredd vid 1024 och 1920 punkter. Flikfältet försvann vid sökning. Även offentlig MP4 fungerade. | Sex skriptfel per fråga, långa textrader och saknade mellanrum i vissa utdrag. |
| [Windows](https://github.com/Jtensetti/queens-hive/actions/runs/49154764874/artifacts/16693368757) och [Linux](https://github.com/Jtensetti/queens-hive/actions/runs/49154764874/artifacts/16693706258) | [1c4e3ec](https://github.com/Jtensetti/queens-hive/actions/runs/49154764874) klarade Java-proven och knapparna i riktiga Swing-fönster. En konstruerad tom mellansida krävde ett klick. Bakåt återställde sökningen. Båda startsidorna granskades vid 620 × 430. | Verkliga sökningar på nätet och full motor. |
| [Android](https://github.com/Jtensetti/queens-hive/actions/runs/49154764874/artifacts/16693835432) | Debug och osignerat paket byggda och arkivkontrollerade i 1c4e3ec. Gemensam Java-kod testad på dator. | Körning på fysisk telefon. F-Droid kräver fortfarande godkänt licensbeslut. |
| [iOS](https://github.com/Jtensetti/queens-hive/actions/runs/49154764929/artifacts/16693469618) | [1c4e3ec](https://github.com/Jtensetti/queens-hive/actions/runs/49154764929) klarade läsarproven samt kompilering för telefon och simulator. Start på iPhone 16 Pro-simulator och granskad startbild med Mojeek valt. | Signering, fysisk telefon och full motor. |

De sparade publika svaren för ”bibliotek i Trelleborg” gav i båda läsarna rätt resultatlänk, rätt bekräftelseadress, rubriken Bibliotek på målsidan samt samma sökfråga och länk efter Bakåt. Verkliga sökningar på alla tjänster återstår. En verifieringssida ska inte räknas som ett resultat.

**Jämförelse med Crownboard.** [100 adresser på d467c78](https://github.com/Jtensetti/queens-hive/actions/runs/49153472603) gav synligt innehåll på 87 mot tidigare 84. Riksdagen, KTH, DuckDuckGo och Europa återkom medan GNU fick timeout. Ingen av 85 bildpar mot Chrome nådde 98 procent. Medianen var 1,92 procent och trelleborg.se nådde 61,15 procent. I de 98 låsta URLSearchParams-fallen fick Crownboard och WebKit 98, Chrome, Chromium och Firefox 96. Detta gäller endast sökparametrar.

[Försöksgrenen 3226135](https://github.com/Jtensetti/queens-hive/actions/runs/49155502820) klarade 147 projekttest i Linux och båda Mac-byggena samt samma sökflöde i AppKit. Samtliga fyra bilder av Trelleborgs startsida och sökresultat var byteidentiska mot 6103f5c på respektive Mac-arkitektur. [Mätningarna](https://github.com/Jtensetti/queens-hive/blob/3226135/docs/MAL.md) omfattar även ökad p95 för Malmö och ökad CPU-tid vid p95 för värdprocessen. Försöket ligger kvar separat.

### Omprov av sökning och nekad åtkomst 13 december 2026

| Testpaket | Kontrollerat i detta bygge |
| --- | --- |
| [Mac med Apple Silicon](https://github.com/Jtensetti/queens-hive/actions/runs/49161643500/artifacts/16696258172) | 6bd4c8e. [AppKit och offentlig sökning](https://github.com/Jtensetti/queens-hive/actions/runs/49161643500/job/151232730090) i full bredd, 187 tester och [bilder av sidan och filtren](https://github.com/Jtensetti/queens-hive/actions/runs/49161643500/artifacts/16696537546). Detta paket föregår uppdateringen av jQuery-stödet. |
| [Windows](https://github.com/Jtensetti/queens-hive/actions/runs/49160415828/artifacts/16694654256) och [Linux](https://github.com/Jtensetti/queens-hive/actions/runs/49160415828/artifacts/16695491612) | 463879f. [Testerna](https://github.com/Jtensetti/queens-hive/actions/runs/49160415828) inkluderar nekad sökning, Bakåt och nytt försök. Startsidorna granskades vid 620 × 430. |
| [Android](https://github.com/Jtensetti/queens-hive/actions/runs/49160415828/artifacts/16695522533) | 463879f. Debugpaket och osignerat paket. Den gemensamma läsarkoden är testad. Enhetsprov och godkänt licensbeslut för F-Droid återstår. |
| [iOS för enhet och simulator](https://github.com/Jtensetti/queens-hive/actions/runs/49160415833/artifacts/16695399581) | 463879f. [Bygge och start](https://github.com/Jtensetti/queens-hive/actions/runs/49160415833) på iPhone 16 Pro-simulator. [Startbild](https://github.com/Jtensetti/queens-hive/actions/runs/49160415833/artifacts/16696019830) med Mojeek valt. |

Windows, Linux, Android och iOS kör fortsatt läsläget. Provet på Apple Silicon gäller Crownboard. Se [delmål och mätningar](../docs/MAL.md) för begränsningar och senare motorändringar.

### Sökfält på omslagsbilden, 13 december 2026

| Testbygge 0e10169 | Verifiering |
| --- | --- |
| [Mac med Apple Silicon](https://github.com/Jtensetti/queens-hive/actions/runs/49165898320/artifacts/16698227204) | [AppKit vid 1 024 punkter](https://github.com/Jtensetti/queens-hive/actions/runs/49165898320/job/151246335309) och [skärmbilder](https://github.com/Jtensetti/queens-hive/actions/runs/49165898320/artifacts/16698346486) |
| [Mac med Intel](https://github.com/Jtensetti/queens-hive/actions/runs/49165898320/artifacts/16698590695) | [AppKit vid 1 920 punkter](https://github.com/Jtensetti/queens-hive/actions/runs/49165898320/job/151246335829) och [skärmbilder](https://github.com/Jtensetti/queens-hive/actions/runs/49165898320/artifacts/16697384424) |

Båda testbyggena klarade 205 projekttester. I fönstret bekräftades sökning, artikel, Bakåt, ändrad fråga och en annan artikel på trelleborg.se. Båda använder hela bredden och har sökfältet centrerat på bilden. Filter vid 390 punkter, tangentbordsfokus, byte av söktjänst utan att skicka frågan, nekad åtkomst och offentlig MP4 fungerade. Den gula bakgrunden för driftmeddelandet saknas i den här versionen.
