"""QA-korjaukset vaihe 4 (BUG-037, SEC-041): varastoerän uniikkius ja vain lisättävien taulujen suojaus.

- `uq_inventory_items_lot`: uniikki erän tunniste (organisaatio, laji, aihio, profiili, puulaji, pituus, paikka, erä, lähde;
  NULLit yhdistetty coalesce-lausekkeilla). Olemassa olevat kaksoiserät yhdistetään ensin (saldot, varaukset ja tapahtumat
  siirretään säilytettävälle riville).
- `prevent_append_only_change()` + BEFORE UPDATE/DELETE -triggerit tauluille production_events, inventory_movements,
  production_scans, claim_events, order_events ja quality_inspections: suora UPDATE/DELETE epäonnistuu. Viiteavaimien
  ketjutetut toiminnot (ON DELETE CASCADE / SET NULL, pg_trigger_depth() > 1) sallitaan, jotta työn/organisaation poisto
  ja käyttäjän poisto (SET NULL) toimivat. TRUNCATE ja DROP TABLE eivät kuulu rajoitukseen.

Downgrade poistaa triggerit, funktion ja uniikin indeksin (yhdistettyjä eriä ei jaeta takaisin).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0007'
down_revision: Union[str, None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APPEND_ONLY = ("production_events", "inventory_movements", "production_scans", "claim_events", "order_events",
               "quality_inspections")

LOT_KEY = ("organization_id, kind, coalesce(raw_material_id, ''), coalesce(profile_id, ''), coalesce(species, ''), "
           "length_mm, coalesce(location, ''), coalesce(batch, ''), source")


def upgrade() -> None:
    # --- BUG-037: yhdistä mahdolliset kaksoiserät ennen uniikkia indeksiä
    op.execute(f"""
        CREATE TEMP TABLE _lot_map ON COMMIT DROP AS
        SELECT id AS dup_id, keeper_id FROM (
            SELECT id, first_value(id) OVER (PARTITION BY {LOT_KEY} ORDER BY created_at, id) AS keeper_id
            FROM inventory_items) t WHERE id <> keeper_id
    """)
    op.execute("""
        UPDATE inventory_items k SET quantity_on_hand = k.quantity_on_hand + s.oh, quantity_reserved = k.quantity_reserved + s.rs
        FROM (SELECT m.keeper_id, sum(d.quantity_on_hand) AS oh, sum(d.quantity_reserved) AS rs
              FROM _lot_map m JOIN inventory_items d ON d.id = m.dup_id GROUP BY m.keeper_id) s
        WHERE k.id = s.keeper_id
    """)
    op.execute("UPDATE inventory_movements mv SET item_id = m.keeper_id FROM _lot_map m WHERE mv.item_id = m.dup_id")
    # varaukset: sama (työ, erä) -> summataan säilytettävälle riville, muut siirretään
    op.execute("""
        UPDATE inventory_reservations k SET quantity = k.quantity + d.quantity
        FROM inventory_reservations d JOIN _lot_map m ON d.item_id = m.dup_id
        WHERE k.item_id = m.keeper_id AND k.job_id = d.job_id
    """)
    op.execute("""
        DELETE FROM inventory_reservations d USING _lot_map m, inventory_reservations k
        WHERE d.item_id = m.dup_id AND k.item_id = m.keeper_id AND k.job_id = d.job_id
    """)
    op.execute("UPDATE inventory_reservations r SET item_id = m.keeper_id FROM _lot_map m WHERE r.item_id = m.dup_id")
    op.execute("DELETE FROM inventory_items i USING _lot_map m WHERE i.id = m.dup_id")
    op.execute(f"CREATE UNIQUE INDEX uq_inventory_items_lot ON inventory_items ({LOT_KEY})")

    # --- SEC-041: vain lisättävät taulut
    op.execute("""
        CREATE FUNCTION prevent_append_only_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            -- viiteavaimen ketjutettu toiminto (CASCADE / SET NULL) ajaa tämän triggerin sisäkkäisenä: sallitaan
            IF pg_trigger_depth() > 1 THEN
                IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'taulu % on vain lisättävä (append-only): % ei ole sallittu, korjaus = vastakirjaus', TG_TABLE_NAME, TG_OP
                USING ERRCODE = 'integrity_constraint_violation';
        END $$
    """)
    for t in APPEND_ONLY:
        op.execute(f"CREATE TRIGGER trg_{t}_append_only BEFORE UPDATE OR DELETE ON {t} "
                   "FOR EACH ROW EXECUTE FUNCTION prevent_append_only_change()")


def downgrade() -> None:
    for t in APPEND_ONLY:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{t}_append_only ON {t}")
    op.execute("DROP FUNCTION IF EXISTS prevent_append_only_change()")
    op.execute("DROP INDEX IF EXISTS uq_inventory_items_lot")
