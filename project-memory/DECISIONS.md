# Päätökset

| # | Päiväys | Päätös | Perustelu | Päättäjä |
|---|---|---|---|---|
| D-001 | 2026-12-12 | Pino: Next.js + R3F (apps/web), FastAPI + SQLAlchemy + PostgreSQL (services/api), Python-moottori (engine/) | CLAUDE.md §12; laskenta Pythonissa OR-Toolsin ja tulevan CadQuery/IfcOpenShellin vuoksi | pääagentti |
| D-002 | 2026-12-12 | BuildingSpec (tarkoitus) ja GeneratedModel (johdettu) erotetaan; vain spec tallennetaan versioina | Determinismi, undo/redo, kaikki näkymät samasta mallista | pääagentti |
| D-003 | 2026-12-12 | Koordinaatisto x itä, y pohjoinen, z ylös, mm; z=0 alimman hirren alapinta; ulkomitat = seinien ulkopinnat ilman nurkkaulkonemia | Yksiselitteisyys testirakennukselle §17 | pääagentti |
| D-004 | 2026-12-12 | Tehollinen nousukorkeus = simulaatio (nimelliskorkeus − 10 mm), status simulated, kunnes Vaara vahvistaa | CLAUDE.md §2, §17; estää tuotannon, ei luonnostelua | pääagentti |
| D-005 | 2026-12-12 | Kehitysagentit ovat ohjeistettuja Claude Code -subagentteja; muokkausalueet ovat sopimuksia, eivät teknisesti pakotettuja | CLAUDE.md §19 | pääagentti |
| D-006 | 2026-12-12 | Azure: sama tenant/tilaus kuin Alyolla, mutta oma OIDC-sovellus, resurssiryhmät rg-lappilog-staging/prod, tuotantojulkaisu GitHubin production-hyväksynnällä | Omistajan ohje 2026-12-12 ("samoja kuin aloy", "erillään aloysta") | Markku |
