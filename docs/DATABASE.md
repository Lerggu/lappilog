# Tietokanta (PostgreSQL 16, SQLAlchemy 2, Alembic)

Omistaja: database-engineer. Mallit: `services/api/app/db/models.py`. Migraatiot: `services/api/migrations/`
(`alembic upgrade head` / `alembic downgrade base`; yhteys ympäristömuuttujasta `DATABASE_URL`, esim.
`postgresql+psycopg://user:pass@host:5432/lappilog`).

## Periaatteet
- **Spec on totuus** (DECISIONS D-002): tallennetaan vain `BuildingSpec` versioina (`project_versions.spec`, JSONB).
  Hirret, materiaalit, kustannukset ja viennit johdetaan aina speksistä (engine), eikä niitä tallenneta tauluihin.
  Siksi CLAUDE.md §13:n rakennetaulut (Buildings, Walls, Logs …) ovat MVP:ssä JSONB-speksin osia.
- **Moniasiakkuus**: jokaisella liiketoimintarivillä on `organization_id` (suoraan tai projektin kautta). Kaikki kyselyt
  suodatetaan kutsujan organisaatiolla (`app/services/projects.get_project` ym.); vieraan organisaation rivi → 404.
- **Versiot ovat muuttumattomia**: muutos, undo, redo ja palautus lisäävät uuden version; historiaa ei muokata.
- **Tapahtumaloki** (`tool_events`) kirjaa jokaisen työkalukutsun (UI ja AI), luonnin, undo- ja redo-tapahtumat.
  `seq` (identity) antaa kokonaisjärjestyksen. **Audit-loki** (`audit_logs`) kirjaa kirjautumiset, muutokset, viennit,
  hyväksynnät ja estetyt tuotantotoiminnot.
- Salasanat argon2id-tiivisteinä. Ei salaisuuksia kannassa (API-avaimet ympäristömuuttujissa / Key Vaultissa).

## Taulut (migraatio 0001)

| Taulu | Keskeiset sarakkeet | Huom. |
|---|---|---|
| organizations | id, name, created_at | |
| users | id, email (uniikki, pienaakkosin), password_hash (argon2), display_name, is_active | |
| memberships | user_id, organization_id, role (`owner`/`designer`/`viewer`, CHECK) | uniikki (user, org) |
| customers | organization_id, name, email, phone, address (JSONB) | |
| projects | organization_id, customer_id?, name, manufacturer, current_version, created_by, created/updated_at | |
| project_versions | project_id, version (uniikki projektissa), spec (JSONB), spec_hash, status, event_id → tool_events, created_by | spec_hash = sha256(kanoninen spec + kirjastoversio) |
| tool_events | seq (identity), project_id, organization_id, user_id, tool, kind (`create`/`mutate`/`compute`/`undo`/`redo`), source (`ui`/`ai`/`system`), args (JSONB), result_summary, changed_paths (JSONB), version_before/after, target_event_id, undone, redoable | undo/redo-pino: `undone`, `redoable` |
| ai_conversations | organization_id, project_id, user_id, messages (JSONB) | uniikki (projekti, käyttäjä); max 200 viestiä |
| audit_logs | id (identity), organization_id, user_id, action, entity_type, entity_id, data (JSONB), created_at | indeksi (org, created_at) |
| documents | organization_id, project_id, version, kind, filename, content_type, size_bytes, sha256, created_by | vientien metatiedot; sisältö muodostetaan uudelleen |
| price_lists | organization_id (NULL = yleinen), manufacturer, version, data (JSONB), is_example | haku: org → yleinen → `manufacturers/<id>/pricing.json` |
| quotations | organization_id, project_id, version + spec_hash (sidonta ProjectVersioniin), number (`TAR-vvvv-nnnn`, uniikki org), revision, supersedes_id (itseviite), status (`draft`/`reviewed`/`sent`/`accepted`/`rejected`/`expired`/`stale`/`superseded`, CHECK), data (JSONB: rivit, summat sentteinä, ehdot, toimitussisältö, ALV, kate), total_excl/incl_vat_eur, contains_example_prices, valid_until, reviewed_by/at, sent_by/at, decided_by/at, decision_note, updated_at | migraatio 0003 (vaihe 2); tilakone ja serialisointi `app/services/quotations.py`; rahalaskenta `quotation_calc.py` (Decimal, sentit) |
| purchase_orders | organization_id, project_id, version, number (`TIL-vvvv-nnnn`), supplier, status (`draft`/`approved`), data (JSONB: rivit), total_volume_m3, approved_by/at | **ei koskaan lähetetä automaattisesti**; `approved` = sisäinen hyväksyntä |

Kaikki projektin alitaulut poistuvat `ON DELETE CASCADE`; käyttäjäviittaukset `SET NULL`.

## CLAUDE.md §13 -tavoitelista ja tila

| Taulu (§13) | Tila MVP:ssä |
|---|---|
| Users, Organizations, Customers, Projects, ProjectVersions, PriceLists, Quotations, PurchaseOrders, Documents, AIConversations, AuditLogs | **olemassa** |
| Buildings, Floors, Rooms, Walls, Logs, Openings, Windows, Doors, Roofs, Foundations, Terraces | spec-JSONB:n osia (`project_versions.spec`) / johdettu malli; ei omia tauluja (D-002) |
| Manufacturers, LogProfiles, RawMaterialProfiles, TechnicalRules, Joints, MachiningOperations, Certificates | tiedostoina `manufacturers/<id>/*.json` (versioitu, lähdemeta); taulut + hallintapaneeli myöhemmin |
| Materials, Inventory, Orders, ProductionJobs, MachineProfiles, Shipments | ei vielä (vaiheet 3–4) |
| (lisäksi) memberships, tool_events | olemassa (roolit, tapahtumaloki/undo) |

## Kehityskanta testeille
```bash
export PATH=/usr/lib/postgresql/16/bin:$PATH
mkdir -p /tmp/pgdata && initdb -D /tmp/pgdata -U postgres --auth=trust -E UTF8   # ei root-käyttäjänä
pg_ctl -D /tmp/pgdata -o "-p 55432 -k /tmp" -l /tmp/pgdata.log start
psql -h localhost -p 55432 -U postgres -c "create database lappilog" -c "create database lappilog_test" -c "create database lappilog_mig"
```
Testit (`services/api/tests`) tyhjentävät `TEST_DATABASE_URL`- ja `TEST_MIGRATION_DATABASE_URL`-kannat (oletukset portissa 55432).


## Vaihe 3 – migraatio 0004 (portaali, tilaukset, jälleenmyyjät)
Muutokset: `organizations.kind` += `reseller`, `organizations.accepts_quote_requests`; `memberships.role` += `customer`;
`quotations.decided_via` (`staff|customer|reseller`); `purchase_orders.status` += `sent`, `sent_by`, `sent_at`. Downgrade muuntaa uudet arvot
(customer-jäsenyydet poistetaan, reseller → customer, sent → approved) ja pudottaa uudet taulut.

| Taulu | Keskeiset sarakkeet | Huom. |
|---|---|---|
| portal_invitations | organization_id (kutsuja), invited_by, purpose (`customer`/`reseller`), kind (`individual`/`organization`), email, name, organization_name, project_id?, customer_id?, target_org_id?, commission_pct?, **token_hash** (SHA-256, uniikki), expires_at, accepted_at/accepted_user_id/created_org_id, revoked_at | token vain tiivisteenä; kertakäyttöinen; indeksi (org, created_at) |
| project_shares | project_id, owner_org_id, customer_org_id, role (`customer`), shared_by, revoked_at | uniikki (project, customer_org); portaalin ainoa pääsyperuste |
| quote_requests | organization_id (valmistaja), number (`TPY-vvvv-nnnn`), project_id, source_project_id?, version, spec_hash, requester_org_id/user_id, reseller_org_id?, customer_id?, customer_name, message, status (`new/in_progress/quoted/closed`), assigned_to, quotation_id?, closed_reason | indeksi (org, status, created_at) = jono |
| project_comments | project_id, organization_id, author_user_id, author_org_id, author_kind (`staff`/`customer`), body | indeksi (project, created_at) |
| orders | organization_id, number (`TLK-vvvv-nnnn`), project_id (RESTRICT), quotation_id (RESTRICT), quote_request_id?, reseller_org_id?, version, spec_hash, status (`draft/confirmed/in_production/delivered/completed/cancelled`), net/vat/gross_cents (bigint), contains_example_prices, customer_name, delivery_address (JSONB), commission_pct?, commission_cents, purchase_order_id?, confirmed_by/at, cancel_reason | **ei kustannuksia**; osittainen uniikki-indeksi `uq_orders_quotation_active` (yksi ei-peruttu tilaus per tarjous) |
| shipments | order_id, organization_id, planned_date, delivery_address, status (`planned/dispatched/delivered/cancelled`), tracking_note, dispatched_at, delivered_at | |
| order_events | order_id, shipment_id?, kind (`order`/`shipment`), from_status, to_status, note, user_id | asiakkaalle näkyvä tapahtumahistoria; indeksi (order, created_at) |
| reseller_agreements | manufacturer_org_id, reseller_org_id, commission_pct (0–100, Numeric(5,2)), active | uniikki (valmistaja, jälleenmyyjä) |

### Migraatio 0005 (QA-korjaukset, 2026-12-13)
`quotations.customer_org_id`, `orders.customer_org_id`, `project_comments.customer_org_id` (FK organizations SET NULL; BUG-023: asiakas näkee vain
omalle organisaatiolleen osoitetun; indeksit `ix_quotations_customer_org_id`, `ix_orders_customer_org`, `ix_project_comments_thread`);
`orders.notes` → `customer_notes` + uusi `internal_notes` (BUG-024); `users.email_verified` (oletus true; kutsulla luodut tilit false, SEC-035);
`ix_quote_requests_quotation_id` (BUG-030) ja osittainen uniikki-indeksi `uq_quote_requests_open` (requester_org_id, organization_id,
source_project_id) WHERE status <> 'closed' (BUG-025). Täyttö (paras arvaus): tarjous → tarjouspyynnön pyytäjä, muuten projektin vanhin
aktiivinen jako; tilaus → tarjouksen vastaanottaja (tai pyytäjä); asiakkaan kommentti → kirjoittajaorganisaatio; henkilökunnan kommentti →
projektin ainoa aktiivinen jako (usean jaon projektilla NULL = vain henkilökunnalle). Migraatio sulkee mahdolliset kaksoisavoimet
tarjouspyynnöt (vanhin jää). Downgrade pudottaa lisäykset (`customer_notes` → `notes`; `internal_notes`-sisältö menetetään).

Kaikki tilasiirrot kirjataan lisäksi `audit_logs`iin (`invitation.*`, `share.*`, `quote_request.*`, `order.*`, `shipment.*`, `comment.create`,
`quotation.portal_decision`, `purchase_order.mark_sent`, `reseller.agreement_update`, `org.settings`).
