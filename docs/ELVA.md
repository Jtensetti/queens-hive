# Queen’s Hive och Crownboard • 11/10

En förstagångsanvändare ska kunna välja Queen’s Hive som enda webbläsare, hitta rätt och slutföra sin uppgift snabbare, enklare och med starkare skydd än i dagens bästa alternativ. Crownboard ska själv leverera den webben på alla målplattformar.

**Status vid start 14 december 2026** · 0 av 11 produktkrav och 0 av 8 motorkrav verifierade på slutnivån. Alla rader är öppna. De tidigare sifferbetygen var uppskattningar. Här måste varje rad styrkas separat med resultat.

[Aktuella resultat och återstående prov för varje plattform](STATUS.md)

## Vad 11/10 betyder

1. **Fungerar.** Klara de [tio delmålen](MAL.md#delmål-i-arbetsordning), även misslyckade äldre prov. Följ [mätprotokollet](PROVNING.md). En snabb felsida, en tom resultatlista och en textläsare kan aldrig vinna.
2. **I nivå med bäst.** Välj starkaste fungerande jämförelse per mått, uppgift och enhet. Lås referenser, facit, urval, gränser och bortfallsregler före körning. Redovisa varje förlust. Om en relevant referens saknas är jämförelsen öppen.
3. **Försprång.** Visa förbättringen i varje rad nedan. Där korrekthet redan når 100 % krävs samma fullständiga utfall och en separat fördel på samma uppgift, exempelvis kortare tid. För tids- och resursvinster gäller [slutprovet](PROVNING.md#slutprov-för-prestanda) om raden inte anger ett eget mått. Ett missat skydd, en otillgänglig kontroll eller felaktigt innehåll får aldrig finansiera en vinst.
4. **Håller över tid.** Samtliga rader ska vara godkända på samma tre på varandra följande utgåvekandidater, med frysta prov och 30 tidigare oanvända kontrollsidor. Ett nytt fel bryter serien. En ändrad provmetod får en egen serie. Behåll tidigare rådata, bortfall och omprov. Ingen automatisk publicering följer av ett godkänt prov.

## Queen’s Hive som produkt

Mät det användaren ser och kan göra i appen. Jämför på samma enhet med plattformens standardwebbläsare och alla tillgängliga relevanta produkter bland Chrome, Chromium, Safari, Firefox, Edge, Brave, Vivaldi, Dia och Vanadium. Dokumentera distribution och faktisk motor. Arc är även en referens för utformning där en rättvis, säker jämförelse är möjlig. Redovisa saknade produkter och skäl. En historisk bild kan inte styrka dagens prestanda eller säkerhet.

| ID | Kategori | Det här ska användaren få och vi verifiera |
| --- | --- | --- |
| Q1 | Utseende och arbetsyta | Sidan får hela tillgängliga bredden och i helskärm även höjden. Respektera sidans egen layout. Mittställt adressfält och vänsterflikar försvinner efter val och kan återkallas direkt. Inga skymda kontroller vid 390, 1 024, 1 440 och 1 920 punkter. Minst två av tre föredrar QH i varje anonymiserad parjämförelse av utseende respektive tydlighet. |
| Q2 | Komma igång och navigera | Minst 30 nya användare per plattform och jämförelse i slutprovet. Minst 95 % klarar alla fem uppgifterna i delmål 8 utan hjälp, minst lika många som hos bästa referens. Inga fler felklick och minst 10 % kortare mediantid per uppgift. Prova även hur man återfinner dolda flikar och ser sidans riktiga ursprung. |
| Q3 | Upplevd snabbhet | Mät kallstart, ny flik, sidladdning, första användbara träff, inmatning, flikbyte och Bakåt fram till synlig och användbar vy. Vinn både median och p95. Kontrollera även att andelen försenade bildrutor under rullning aldrig ökar. |
| Q4 | Kompatibilitet och sökning | 20 frågor vardera med Mojeek som standard och valbara Qwant, DuckDuckGo och Google. Bevara valet efter omstart. Inget skickas före bekräftelse eller till annan tjänst utan nytt val. Verifieringskrav redovisas separat utan kringgående. Kräv 80/80, 5/5 kommunflöden med två olika artiklar och riktig Bakåt samt hela vardagsprovet i PROVNING. Vinn tid till rätt destination. |
| Q5 | Säkerhet | Skydda profil, nyckelring, lösenord, passkeys, nedladdningar, behörigheter, falska adresser och uppdateringar även vid avbrott och omstart. Uppfyll säkerhetsprovet i PROVNING mot bl.a. Vanadium på GrapheneOS. Kräv oberoende granskning, omprov och visad riskminskning per plattform. Ingen öppen allvarlig brist. |
| Q6 | Integritet | Kontrollera trafik vid tom profil, inmatning, sökning, privat läge och radering. Noll oönskad telemetri, läckta sökord eller korsningar mellan profiler. Testa kakor, lagringspartitionering, omdirigeringsspårning och fingeravtryck mot bl.a. Brave, Safari, Firefox och Vanadium. Visa färre länkningsbara besök eller strikt mindre delad information i minst ett förregistrerat scenario utan förlust i övriga. |
| Q7 | Minne och batteri | Hela processträdet inklusive grafik och avkodning, med en, tio och femtio flikar. Mät topp, stabil nivå, bakgrund, återgång och energi per slutförd uppgift. Vinn resursprovet utan att kasta formulärdata, pausa aktiv uppspelning eller behöva ladda om fler flikar. |
| Q8 | Funktioner och media | Klara vardagsprovet med profiler, bokmärken, historik, import/export, återställning, lösenord, filer och utskrift. Jämför flikarbete med Vivaldi och Dia. Prova sidans spelare och helskärm, paus, ±10 s, ljud, textning, spår, bild-i-bild och återgång. Vinn tid per uppgift utan fler steg eller tappad position. |
| Q9 | Tillgänglighet | Granska mot WCAG 2.2 AA där tillämpligt och plattformens egna riktlinjer. Prova tangentbord, fokus, VoiceOver, TalkBack, NVDA, Orca, 200 % text, kontrast, mörkt läge och minskad rörelse med berörda användare. Inga blockerade uppgifter. Upprepa Q2 separat per relevant hjälpmedel. |
| Q10 | Plattformar och distribution | Samma Crownboard och kärnuppgifter på macOS Intel och Apple Silicon, Windows, Linux med Wayland och X11, fysisk iPhone samt enklare och aktuell Android inklusive GrapheneOS. F-Droid kräver oberoende byteidentiskt ombygge och verifierad uppdatering efter licensbeslut. Vinn tid från installation till första slutförda uppgift på varje plattform. |
| Q11 | Stabilitet och underhåll | 24 timmar och 1 000 flikbyten utan krasch, datatapp eller växande minnesläcka. Prova signerad installation, uppgradering, nekad felaktig uppdatering och säker återställning av profil. Mät återhämtning efter avbrott till fungerande arbetsyta och slå bästa tid. Följ tid till säkerhetsrättning per kandidat. |

## Crownboard som motor

Jämför separat mot Blink med V8, WebKit med JavaScriptCore och Gecko med SpiderMonkey. Kör samma dokument, resurser, inmatning och facit med versionslåsta värdprogram på samma hårdvara. Namnge varje port. Redovisa när ett värdprogram bidrar till mätningen. Ingen referensmotor får utföra arbete åt Crownboard.

| ID | Kategori | Det här ska motorn klara |
| --- | --- | --- |
| C1 | HTML och DOM | Korrekt parser, formulär, fokus, händelser, mallar, webbkomponenter, historik och tillgänglighetsträd. Kontrollera text, länkmål, träffyta, fokusordning och faktiska klick. Kräv standardprovet nedan och kortare tid till korrekt interaktiv DOM. |
| C2 | CSS, layout och grafik | Visa 100 fasta sidor och 30 kontrollsidor i alla provbredder där referenserna fungerar. Prova responsiv layout, kaskad, Grid, Flexbox, kompilerad Tailwind, typsnitt, SVG, Canvas och animationer. Minst 98 % bildlikhet per stabilt jämförelsepar samt rätt innehåll, läsordning och träffytor utan överlapp. Vinn tid till korrekt målad bild. |
| C3 | JavaScript och webb-API:er | Jämför moduler, asynkrona händelser, Fetch/XHR, lagring, workers, WebAssembly och riktiga appar. Lås även Test262 för språket. Kräv standardprovet, samma observerbara utfall i uppgifter och kortare svarstid vid interaktion. |
| C4 | Nät, säkerhet och integritet | Jämför HTTPS, DNS, certifikat, omdirigeringar, HTTP/2 och HTTP/3, cache, kakor, CSP, CORS, SRI samt ursprungs-, dokument- och avkodarisolering. Separera valt TLS-läge och stöd hos servern. Inga tysta nedgraderingar. Passera Q5 och Q6 med egna motortest, inklusive granskning av processgränser. Vinn tid till korrekt svar under samma skydd. |
| C5 | Media | Testa intervallhämtning, avbrott, adaptiv strömning, HLS, MSE, ljudspår, textning och skyddad uppspelning var för sig med tillåtna testmedier. Redovisa kodare, hårdvarustöd och rättigheter. Vinn start- och söktid utan fler tappade bildrutor, längre buffring eller sämre ljudsynk. |
| C6 | Prestanda | Egen motorserie med 20 sidor, kall och varm cache, minst 30 parade omgångar. Vinn tids- och CPU-proven. Kör oförändrade Speedometer, JetStream och MotionMark i jämförbara värdprogram. Kräv kompletta körningar och minst 10 % högre medianpoäng i varje svit än bästa referens. Håll DOM-mikroprov separata. |
| C7 | Resurser | Vinn provet för minne och energi även under bildavkodning, JavaScript och upprepad navigering. Jämför samma bild, DOM och funktion, hela processträdet, nätbyte, minnestryck och återhämtning. Inget ökat datautbyte för samma resurser eller växande kvarhållet minne över stabilitetsprovet. |
| C8 | Testtäckning och robusthet | Lås hela standardurvalet, historiska regressioner och oberoende kontrollfall. Inga okända bortfall, krascher eller hängningar i slutprovet. Kör 24 timmar med 1 000 dokumentbyten och kontrollerade processavbrott. Bevara övriga dokument och vinn tid till återställd användbar sida. |

**Standardprovet.** Börja med minst 100 oförändrade [WPT](https://web-platform-tests.org/) per grupp för HTML, DOM, CSS och Fetch. Utöka med URL, tillgänglighet, lagring, grafik, medie- och säkerhetsprov. Lås sedan hela tillämpliga grupper per revision och kör exakt samma fall även i referenserna. Redovisa godkända, underkända, timeout, krasch och ej körbara fall. Varje fall som bästa referensen klarar ska fungera, granska mot specifikationen vid oenighet. Dokumentera avvikelser och facit före omprov. Ett annat godkänt fall kompenserar aldrig en förlust.

## Arbetsordning och bevis

| I vilken ordning | När vi går vidare |
| --- | --- |
| 1 · Hitta och öppna | Q4, C1, C3 och C4. Kör leverantörerna och kommunerna. Börja med den första uteblivna användarhandlingen. Behåll gamla mätningar när en webbplats byter struktur. |
| 2 · Visa och använda | C2, Q1, Q2, Q8 och Q9. Kontrollera layout, navigation, appar, hjälpmedel och media på verkliga enheter. |
| 3 · Slå referenserna | Q3, Q7, C5, C6 och C7. Mät endast korrekt utfört arbete. Publicera även försämringar per sida, enhet och cacheläge i repot. |
| 4 · Upprepa och granska | Q5, Q6, Q10, Q11 och C8 löper parallellt från början. Slutför extern granskning, omprov, plattformsprov och tre kandidater. En säkerhetsrisk har alltid företräde. |

Spara per rad och plattform i [resultat](results/) med länk från [arbetsloggen](MAL.md). Ange kandidat och commit, jämförelseversioner, enhet, låst protokoll, rådatans kontrollsumma, antal försök och bortfall, utfall per referens, osäkerhet, försämringar och nästa olösta steg. Markera **öppen**, **underkänd**, **i nivå** eller **försprång**. Utan underlag står raden öppen. Skilj lokala test från liveprov, app från motor och simulering från fysisk enhet. Uppdatera statusen högst upp när en hel rad har verifierats. Målet får stängas först vid **11/11 och 8/8** enligt villkoren ovan.
