# Tehtävät

Muoto: tunniste · vastuu · tila · riippuvuudet. Yksityiskohdat toimeksiannoissa (AGENT_REPORTS.md).

## Aalto 0 (pääagentti) – valmis
- T-000 · pääagentti · valmis · repo-runko, agentit, muisti, model.py, API.md, siemenkirjasto, testirakennus

## Aalto 1 (rinnakkain)
- T-001 · vaara-material-specialist · käynnissä · – · Vaara-kirjasto lähteineen, VAARA_MATERIALS.md, VAARA_VERIFIED_DATA.md, puuttuvat tiedot
- T-002 · geometry-engineer (+ log-construction-specialistin säännöt) · käynnissä · model.py · spec → GeneratedModel: hirsikerrat, nurkat, T-liitokset, aukot, päätykolmiot, numerointi, testit, GEOMETRY_ENGINE.md, LOG_RULES.md
- T-003 · optimization-engineer · käynnissä · model.py · katkaisuoptimointi + kustannukset + esimerkkihinnasto, testit, MATERIAL_OPTIMIZATION.md
- T-004 · frontend-developer · käynnissä · API.md · Next.js-käyttöliittymä (3D, 2D, paneelit, chat) fixture-datalla

## Aalto 2
- T-005 · backend-developer + database-engineer · odottaa T-002 · FastAPI, PostgreSQL, työkalut, undo/redo, versiot, viennit (CSV/PDF)
- T-006 · ai-engineer · odottaa T-005 · Claude tool calling + simulaattori
- T-007 · frontend-developer · odottaa T-005 · integraatio oikeaan API:in

## Aalto 3
- T-008 · qa-engineer · riippumaton katselmointi ja §17-testit
- T-009 · security-engineer · käyttöoikeudet, salaisuudet, infra
- T-010 · pääagentti · infra (Bicep, GitHub Actions), Docker, käynnistys
- T-011 · documentation-agent · README, asennus, PROGRESS.md
