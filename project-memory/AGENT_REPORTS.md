# Agenttiraportit

## 2026-12-12 · Aalto 1
- T-001 vaara-material-specialist: kirjasto 0.2 lähteineen (catalog, profiles, raw_materials, certificates, suppliers, säännöt tyhjinä). Julkinen data ohutta; nousukorkeudet yhä simuloituja. 237/238-ristiriita avoin. 8 kysymystä Vaaralle.
- T-002 geometry-engineer: generate_model deterministinen; 33 omaa testiä. Testirakennus: 99 hirttä, 17.675 m³, 4 ristinurkkaa, 2 T-liitosta, päätykolmiot W1/W3. Säännöt R-01…R-13 kaikki simuloituja → production_blocked.
- T-003 optimization-engineer: FFD + CP-SAT (deterministinen), materiaalitase suljettu (residuaali ~7e-15 m³), kustannukset sisäinen/asiakas/ALV 25,5 %; 19 testiä. Esimerkkihinnat merkitty.
- T-004 frontend-developer: Next 16 + React 19 + R3F, 5 näkymää, mock-tila; lint/build/9 testiä ok. Avoimet: työkalujen argumenttinimet ja top_cut-avaimet yhdenmukaistettava.
