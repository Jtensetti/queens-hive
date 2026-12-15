# Bildkort och kommandon

[Testbygge för Apple Silicon](https://github.com/Jtensetti/queens-hive/actions/runs/49495791613/artifacts/16857498348) · [Intel](https://github.com/Jtensetti/queens-hive/actions/runs/49495791613/artifacts/16858636481) · [Testvillkor](https://github.com/Jtensetti/queens-hive/blob/6114df5f526c55b842401b0afc5d89357b35875f/docs/RESPONSIVE-MEDIA.md)

Hacker News visar åtta rubriker i stället för två. Loggan gick från 600 till 18 px. Bildlikheten mot Chrome steg från 58,14 till 83,21 %. Totalt nådde 0/83 sidor gränsen 98 %. Lund sjönk från 5,55 till 3,30 %. Liveinnehållet varierade.

| CI 144, d6981f4 | CI 150, 7a34574 |
| --- | --- |
| ![Före bildbredd i Bee](results/media-7a34574/hacker-news-before.png) | ![Efter bildbredd i Bee](results/media-7a34574/hacker-news-after.png) |

Skriv `:` i adressfältet för alla 15 kommandon. Pil upp från första raden går till den sista.

| Mellanversion ec96d7e | Rättad 7a34574 |
| --- | --- |
| ![Kortkommandon avklippta](results/palette-7a34574/before-start.png) | ![Läsbara kortkommandon](results/palette-7a34574/after-start.png) |
| ![Sista raden utanför spalten](results/palette-7a34574/before-end.png) | ![Hela sista raden syns](results/palette-7a34574/after-end.png) |

Bildvalet stämde i 24/24 isolerade fall men bara 12 fick hämtas. I det lokala provet med `createElement` fungerade sökning, miniatyr, videokontroll och Bakåt vid 0/3 bredder i 51cab96 och 3/3 i [a7f4fb4](https://github.com/Jtensetti/queens-hive/actions/runs/49503151727) vid 390, 1 024 och 1 440 px. Provet hämtade ingen video. Uppspelning, strömning och video via `innerHTML` återstår.

[Liveprov 4de7f2e](https://github.com/Jtensetti/queens-hive/actions/runs/49504752322/artifacts/16861567875) · YouTube gick från blockerade skript till 34 inbäddade skript med ett fel. Sökfältet saknas. På Pornhub fanns ett sökfält men inga hämtade bilder. Alla 70 bildkällor låg på andra ursprung.

På 4de7f2e med 150 bildkort och 32 körningar per version på Linux gav 628d879 → [1ccd6ae](https://github.com/Jtensetti/B/blob/5d6707f95b54fcff1742e0aa878c52b8bd2a369b/experiments/browser-layout/results/1ccd6ae9.json) median 26,37 → 25,59 ms och p95 36,85 → 39,90 ms. Oförändrat versionslås.

[Bildprov](results/visual-54-55.json) · [Media](results/media-history-7a34574.json) · [Sökning](results/search-ec96d7e.json) · [Mätdata och byggversioner](results/responsive-e47b8e1.json)
