"""Add HMD fit data to hookah bowls and seed the optional mouthpiece slot."""
import json

from alembic import op
import sqlalchemy as sa


revision = "035_hookah_bowl_hmd_mouthpiece"
down_revision = "034_taste_builder_event_daily"
branch_labels = None
depends_on = None

STATE_TABLE = "_migration_035_hookah_seed_state"


def upgrade() -> None:
    op.create_table(
        STATE_TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bowl_id", sa.Integer(), nullable=True),
        sa.Column("bowl_previous", sa.Text(), nullable=True),
        sa.Column("mouthpiece_created", sa.Boolean(), nullable=False),
    )
    connection = op.get_bind()
    bowl = connection.execute(sa.text(
        "SELECT id, required_interface_keys_json FROM builder_slots WHERE key = 'bowl'"
    )).first()
    mouthpiece = connection.execute(sa.text(
        "SELECT id FROM builder_slots WHERE key = 'mouthpiece'"
    )).first()
    has_existing_slots = connection.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM builder_slots)"
    )).scalar_one()
    connection.execute(sa.text(
        f"INSERT INTO {STATE_TABLE} (id, bowl_id, bowl_previous, mouthpiece_created) "
        "VALUES (1, :bowl_id, :bowl_previous, :mouthpiece_created)"
    ), {
        "bowl_id": bowl.id if bowl else None,
        "bowl_previous": bowl.required_interface_keys_json if bowl else None,
        "mouthpiece_created": mouthpiece is None and bool(has_existing_slots),
    })

    if bowl:
        try:
            required = json.loads(bowl.required_interface_keys_json or "[]")
        except (TypeError, json.JSONDecodeError):
            required = []
        if not isinstance(required, list):
            required = []
        if "hmd_seat" not in required:
            required.append("hmd_seat")
            connection.execute(sa.text(
                "UPDATE builder_slots SET required_interface_keys_json = :required WHERE id = :id"
            ), {"required": json.dumps(required, ensure_ascii=False), "id": bowl.id})

    if not mouthpiece and has_existing_slots:
        connection.execute(sa.text(
            "INSERT INTO builder_slots "
            "(key, label_fa, product_type_key, kind, is_optional, required_interface_keys_json, is_active, sort_order) "
            "VALUES ('mouthpiece', 'سَری دهنی', 'hookah-mouthpiece', 'product', :is_optional, '[]', :is_active, :sort_order)"
        ), {"is_optional": True, "is_active": True, "sort_order": 40})


def downgrade() -> None:
    connection = op.get_bind()
    state = connection.execute(sa.text(
        f"SELECT bowl_id, bowl_previous, mouthpiece_created FROM {STATE_TABLE} WHERE id = 1"
    )).first()
    if state:
        if state.bowl_id is not None:
            connection.execute(sa.text(
                "UPDATE builder_slots SET required_interface_keys_json = :required WHERE id = :id"
            ), {"required": state.bowl_previous, "id": state.bowl_id})
        if state.mouthpiece_created:
            slot = connection.execute(sa.text(
                "SELECT id FROM builder_slots WHERE key = 'mouthpiece'"
            )).first()
            if slot:
                connection.execute(sa.text(
                    "DELETE FROM slot_rules WHERE slot_a_id = :id OR slot_b_id = :id"
                ), {"id": slot.id})
                connection.execute(sa.text("DELETE FROM builder_slots WHERE id = :id"), {"id": slot.id})
    op.drop_table(STATE_TABLE)
