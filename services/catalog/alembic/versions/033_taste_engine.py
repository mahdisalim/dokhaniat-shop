"""Add configurable taste tests, options and customer results."""
from alembic import op
import sqlalchemy as sa


revision = "033_taste_engine"
down_revision = "033_hookah_compat_warnings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "taste_tests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(32), nullable=False),
        sa.Column("title_fa", sa.String(160), nullable=False),
        sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("key", name="uq_taste_tests_key"),
    )
    op.create_table(
        "taste_questions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("test_key", sa.String(32), sa.ForeignKey("taste_tests.key", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(48), nullable=False),
        sa.Column("dimension_key", sa.String(48), sa.ForeignKey("taste_dimensions.key", ondelete="RESTRICT"), nullable=False),
        sa.Column("label_fa", sa.String(255), nullable=False),
        sa.Column("answer_kind", sa.String(16), nullable=False, server_default="single"),
        sa.Column("skip_if_answered", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("allow_unsure", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("help_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("branch_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("test_key", "key", name="uq_taste_question_test_key"),
        sa.CheckConstraint("answer_kind IN ('single', 'multiple')", name="ck_taste_question_answer_kind"),
    )
    op.create_index("ix_taste_questions_test_key", "taste_questions", ["test_key"])
    op.create_index("ix_taste_questions_dimension_key", "taste_questions", ["dimension_key"])
    op.create_table(
        "taste_options",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("taste_questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("value", sa.String(128), nullable=False),
        sa.Column("label_fa", sa.String(160), nullable=False),
        sa.Column("effects_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("question_id", "value", name="uq_taste_option_question_value"),
    )
    op.create_index("ix_taste_options_question_id", "taste_options", ["question_id"])
    op.create_table(
        "taste_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("guest_token", sa.String(36), nullable=True),
        sa.Column("test_key", sa.String(32), sa.ForeignKey("taste_tests.key", ondelete="CASCADE"), nullable=False),
        sa.Column("answers_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("profile_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("recs_snapshot_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("replaced_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(user_id IS NOT NULL AND guest_token IS NULL) OR (user_id IS NULL AND guest_token IS NOT NULL)",
            name="ck_taste_result_owner",
        ),
    )
    op.create_index("ix_taste_results_user_id", "taste_results", ["user_id"])
    op.create_index("ix_taste_results_guest_token", "taste_results", ["guest_token"])
    op.create_index("ix_taste_results_test_key", "taste_results", ["test_key"])
    op.create_index("ix_taste_results_is_active", "taste_results", ["is_active"])
    op.create_index("ix_taste_results_created_at", "taste_results", ["created_at"])
    op.create_index(
        "uq_taste_result_active_user_test", "taste_results", ["user_id", "test_key"], unique=True,
        postgresql_where=sa.text("is_active = true"), sqlite_where=sa.text("is_active = 1"),
    )
    op.create_index(
        "uq_taste_result_active_guest_test", "taste_results", ["guest_token", "test_key"], unique=True,
        postgresql_where=sa.text("is_active = true"), sqlite_where=sa.text("is_active = 1"),
    )


def downgrade() -> None:
    op.drop_index("uq_taste_result_active_guest_test", table_name="taste_results")
    op.drop_index("uq_taste_result_active_user_test", table_name="taste_results")
    op.drop_index("ix_taste_results_created_at", table_name="taste_results")
    op.drop_index("ix_taste_results_is_active", table_name="taste_results")
    op.drop_index("ix_taste_results_test_key", table_name="taste_results")
    op.drop_index("ix_taste_results_guest_token", table_name="taste_results")
    op.drop_index("ix_taste_results_user_id", table_name="taste_results")
    op.drop_table("taste_results")
    op.drop_index("ix_taste_options_question_id", table_name="taste_options")
    op.drop_table("taste_options")
    op.drop_index("ix_taste_questions_dimension_key", table_name="taste_questions")
    op.drop_index("ix_taste_questions_test_key", table_name="taste_questions")
    op.drop_table("taste_questions")
    op.drop_table("taste_tests")
