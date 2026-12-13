# Projektin tila

Päivitetty: 2026-12-12 (pääagentti)

- Vaihe 1 (MVP) toteutettu luonnostilassa; koodi GitHubissa Lerggu/lappilog (main), CI vihreä.
- Testit: engine 421, API 227, web 9 + Playwright e2e 1 — kaikki läpi.
- Kaikki QA-bugit korjattu; tietoturvalöydöksistä avoimina SEC-009/010/011 ja eräitä low-tason kovennuksia (docs/SECURITY_REVIEW.md).
- Tuotanto estetty: nousukorkeudet ja hirsisäännöt simuloituja, hinnat esimerkkejä (OPEN_QUESTIONS.md).
- Azure: odottaa, että omistaja ajaa infra/bootstrap/setup-azure.sh Cloud Shellissä ja toimittaa client-id:t; ne kirjataan työnkulkuihin (proxy estää repon muuttujien asettamisen).
- 2026-12-12: Staging toiminnassa; kirjautuminen omistaja@lappilog.local (salasana Key Vault: owner-password).
- 2026-12-12: Vaihe 2 valmis luonnostilassa (D-009…D-011).
- 2026-12-13: Vaiheet 3 ja 4 toteutettu luonnostilassa (D-013, D-014); seuraava vaihe 5 (kansainvälistyminen).
