# Queen’s Hive i läsläge

Skriv **trelleborg.se** i fältet mitt på skärmen och välj **Öppna**. Skriv **bibliotek i Trelleborg** och välj **Sök** för en webbsökning. **Mojeek** är förvalt. Under **Sökmotor** kan du välja **Qwant**, **DuckDuckGo** eller **Google**. Appen kommer ihåg valet på enheten när du startar om den.

En sökning skickas först när du väljer **Sök** eller trycker på retur. Vissa sökmotorer kräver JavaScript eller en verifiering som läsläget saknar. Välj då **Byt sökmotor**, välj en annan tjänst och tryck på **Sök** igen. Appen behåller den inskrivna sökningen i flikens tillfälliga historik. Ett byte av sökmotor skickar ingen ny sökning.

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

Träfflistor och vanliga länkar går att läsa även när de ligger inuti ett formulär. Läsaren döljer formulärfält och skickar inga formulär. En webbplats som skapar träffar med JavaScript behöver fortfarande motorstöd.

Det här är försöksversioner för att läsa offentliga HTTPS-sidor. Använd dem inte för känsliga uppgifter. De visar text och länkar från HTML eller ren text, högst 2 MB och 500 textavsnitt i HTML. Sidor laddas om när du byter flik. Historiken finns bara i minnet. JavaScript, inloggningar, bilder, CSS-layout, lösenordsvalv och profilhantering ingår inte. Anslutningarna följer plattformens TLS-stöd. De har inte Mac-appens valbara krav på nyckelutbyte.

Windows, Linux och Android använder samma Java-kod för historik och sidläsning samt [jsoup](https://jsoup.org/license) för HTML-tolkning. På iOS används SwiftUI och systemets libxml2. Den fullständiga Crownboard-motorn används i [Mac-appen](../README.md).

## F-Droid

Samma Android-källkod används för det osignerade releasepaketet och F-Droid. Appens ID är `io.tensetti.hive.reader`. Endast internetbehörighet begärs. Verktyget förutsätter godkända SPDX-licensrader i källfilerna under android och shared.

Kör `python3 ports/fdroid/metadata.py > /tmp/io.tensetti.hive.reader.yml` från en ren, publicerad revision. Granska licens, beroenden, byggverktyg och metadata i fdroiddata. Kör sedan `fdroid lint io.tensetti.hive.reader` och `fdroid build io.tensetti.hive.reader` före inlämning. En genererad fil innebär inte att appen är publicerad.

## Testa utan instruktioner

Ge en förstagångsanvändare tre uppgifter. Be personen öppna example.org, öppna en andra sida utan att stänga den första och hitta tillbaka till första fliken. Visa inga kortkommandon. Anteckna första klicket, om hjälp behövdes och om båda sidorna finns kvar. Registrera inga privata adresser. Automatiska tester kan kontrollera knappflöden men avgör inte om en ny användare förstår gränssnittet.

### Sökprov 13 december 2026

Läsarna använder samma [20 låsta frågor](../tests/search-queries.sv.json) som Mac. Testerna anropar varje valbar tjänsts adressfunktion lokalt. Inga frågor skickas. Java-koden för Windows, Linux och Android samt iOS-koden gick från 64/80 till 80/80 var på Mac med JDK 17 respektive Swift. Skyddsfall omfattar bland annat inloggningsuppgifter, filvägar och kodade adresser. Testerna körs från repots rot som en del av skrivbordsbygget och iOS-kontrollen. De visar att användarens text hamnar i rätt sökadress. Återkomst från verkliga resultat och verifiering på enheter återstår. Läsläget kan fortfarande inte skapa kommunens JavaScript-styrda sökresultat.

### Mellansidor och historik, 13 december 2026

Ett sparat svar från en sökträff för den första frågan hos DuckDuckGo återspelades med sitt CSP-huvud. Både Java och Swift gick från noll läsbara rader till en bekräftelselänk med rätt adress till Trelleborgs bibliotek. Länken kommer från ett omedelbart HTML-direktiv i noscript. Inget skript kördes. I den lokala Swing-kontrollen vid 620 × 430 och 1000 × 720 valdes länken och historiken återställde frågan. Provet omfattade ingen ny nätbegäran. Sidor med synlig verifieringstext, okända eller begränsande CSP-direktiv, dubbletter och fördröjda eller ogiltiga mål ska inte få någon sådan länk.

[Java](shared/ReaderTest.java) och [Swift](ios/ReaderTest.swift) kontrollerar även Framåt och tom flik. Båda behöll 80 av 80 låsta adressval. Android-koden kompilerades lokalt och iOS-läsaren kompilerades för simulator och enhet. Det här är delprov för läsläget. Fulla nätflöden i användargränssnittet och verkliga enheter återstår.
