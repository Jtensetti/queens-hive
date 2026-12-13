# Queen’s Hive i läsläge

Skriv **www.iana.org/help/example-domains** i fältet **Webbadress** och välj **Öppna**. Fältet försvinner när du öppnar sidan. Välj **Webbadress** eller Ctrl+L på datorn, **Adress** på Android eller sidans namn överst på iPhone för att visa fältet igen. På Android finns **Ny flik** under **Flikar**. Följ en länk. Välj **Bakåt** för att gå tillbaka. **Ny flik** öppnar en tom sida och **Flikar** visar dina öppna sidor.

| Plattform | Starta testversionen | Bygg från repots rot |
| --- | --- | --- |
| Windows x64 | Packa upp mappen och öppna QueensHive.exe. | Kör `bash ports/desktop/build.sh` med Git Bash och JDK 17. |
| Linux x64 | Packa upp arkivet och kör `QueensHive/bin/QueensHive`. | Kör `bash ports/desktop/build.sh` med JDK 17. |
| Android 9+ | Installera debug-APK:n på en testenhet. | Kör `cd ports/android && gradle assembleDebug assembleRelease` med Java 17, Gradle 8.11.1 och Android SDK 35. |
| iOS 16+ | Starta en iPhone-simulator på Apple Silicon och kör `xcrun simctl install booted .build/iphonesimulator/QueensHive.app` följt av `xcrun simctl launch booted io.tensetti.hive.reader`. | Kör `bash ports/ios/build.sh iphonesimulator` eller `bash ports/ios/build.sh iphoneos` på Mac med Xcode. En fysisk telefon kräver separat signering och provisionering. |

Datorpaketen innehåller en Java-miljö. Vid ombyggnad behöver du flytta undan ett eventuellt tidigare paket med namnet .build/QueensHive. GitHub Actions bygger paketen under **Queen’s Hive readers** och **Queen’s Hive iOS**.

## Begränsningar

Det här är försöksversioner för att läsa offentliga HTTPS-sidor. Använd dem inte för känsliga uppgifter. De visar text och länkar från HTML eller ren text, högst 2 MB och 500 textavsnitt i HTML. Sidor laddas om när du byter flik. Historiken finns bara i minnet. JavaScript, inloggningar, bilder, CSS-layout, lösenordsvalv och profilhantering ingår inte. Anslutningarna följer plattformens TLS-stöd. De har inte Mac-appens valbara krav på nyckelutbyte.

Windows, Linux och Android använder samma Java-kod för historik och sidläsning samt [jsoup](https://jsoup.org/license) för HTML-tolkning. På iOS används SwiftUI och systemets libxml2. Den fullständiga Crownboard-motorn används i [Mac-appen](../README.md).

## F-Droid

Samma Android-källkod används för det osignerade releasepaketet och F-Droid. Appens ID är `io.tensetti.hive.reader`. Endast internetbehörighet begärs. Verktyget förutsätter godkända SPDX-licensrader i källfilerna under android och shared.

Kör `python3 ports/fdroid/metadata.py > /tmp/io.tensetti.hive.reader.yml` från en ren, publicerad revision. Granska licens, beroenden, byggverktyg och metadata i fdroiddata. Kör sedan `fdroid lint io.tensetti.hive.reader` och `fdroid build io.tensetti.hive.reader` före inlämning. En genererad fil innebär inte att appen är publicerad.

## Testa utan instruktioner

Ge en förstagångsanvändare tre uppgifter. Be personen öppna example.org, öppna en andra sida utan att stänga den första och hitta tillbaka till första fliken. Visa inga kortkommandon. Anteckna första klicket, om hjälp behövdes och om båda sidorna finns kvar. Registrera inga privata adresser. Automatiska tester kan kontrollera knappflöden men avgör inte om en ny användare förstår gränssnittet.
