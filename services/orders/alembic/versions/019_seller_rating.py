"""Track seller fulfilment, verified reviews and reproducible score snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "019_seller_rating"
down_revision = "018b_wholesale_checkout"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vendor_orders", sa.Column("cancel_fault", sa.String(16)))
    op.add_column("vendor_orders", sa.Column("handed_over_at", sa.DateTime(timezone=True)))
    op.add_column("vendor_orders", sa.Column("on_time", sa.Boolean()))
    op.add_column("vendor_orders", sa.Column("self_dealing", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("""UPDATE vendor_orders AS v SET cancel_fault = CASE
      WHEN h.actor IN ('سیستم', 'payment_expiry') THEN 'system'
      WHEN h.actor = 'فروشنده' OR h.actor LIKE 'vendor:%' THEN 'vendor'
      ELSE 'platform' END
      FROM (SELECT DISTINCT ON (vendor_order_id) vendor_order_id, actor FROM vendor_order_history
            WHERE to_status IN ('cancelled', 'rejected') ORDER BY vendor_order_id, id DESC) AS h
      WHERE h.vendor_order_id = v.id AND v.status IN ('cancelled', 'rejected')""")
    op.execute("""UPDATE vendor_orders AS v SET handed_over_at = h.stamp,
      on_time = CASE WHEN COALESCE(v.handover_due_at, v.sla_due_at) IS NOT NULL
                      THEN h.stamp <= COALESCE(v.handover_due_at, v.sla_due_at) END
      FROM (SELECT vendor_order_id, min(created_at) AS stamp FROM vendor_order_history
            WHERE to_status IN ('shipped', 'ready_for_pickup', 'awaiting_collection') GROUP BY vendor_order_id) AS h
      WHERE h.vendor_order_id = v.id""")
    op.create_table(
        "seller_reviews",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("vendor_order_id", sa.Integer, sa.ForeignKey("vendor_orders.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("vendor_id", sa.Integer, nullable=False, index=True),
        sa.Column("customer_id", sa.Integer, nullable=False, index=True),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("stars", sa.Integer, nullable=False),
        sa.Column("comment", sa.String(300), nullable=False),
        sa.Column("comment_status", sa.String(16), nullable=False, index=True),
        sa.Column("score_status", sa.String(16), nullable=False),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("flag_reason", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("stars BETWEEN 1 AND 5", name="ck_seller_review_stars"),
    )
    op.create_table(
        "seller_review_audit",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("review_id", sa.Integer, sa.ForeignKey("seller_reviews.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("actor_id", sa.Integer, nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(500)),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "vendor_scores",
        sa.Column("vendor_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("score", sa.Numeric(2, 1)),
        sa.Column("is_new", sa.Boolean(), nullable=False),
        sa.Column("window_days", sa.Integer, nullable=False),
        *(sa.Column(key, sa.Integer, nullable=False) for key in
          ("n_due", "n_on_time", "n_paid", "n_cancel_vendor", "n_delivered", "n_return_vendor", "stars_n", "stars_sum", "delivered_lifetime")),
        sa.Column("stars_bayes", sa.Numeric(6, 4), nullable=False),
        sa.Column("active_since", sa.DateTime(timezone=True)),
        sa.Column("by_channel_json", sa.Text, nullable=False),
        sa.Column("config_version", sa.String(64), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "vendor_score_daily",
        sa.Column("vendor_id", sa.Integer, primary_key=True),
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("score", sa.Numeric(2, 1)),
        sa.Column("on_time_pct", sa.Integer),
        sa.Column("cancel_pct", sa.Integer),
        sa.Column("return_pct", sa.Integer),
        sa.Column("stars_bayes", sa.Numeric(6, 4), nullable=False),
    )
    op.create_table(
        "score_dirty",
        sa.Column("vendor_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute("INSERT INTO score_dirty (vendor_id, since) SELECT DISTINCT vendor_id, now() FROM vendor_orders")


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM seller_reviews LIMIT 1")).first():
        raise RuntimeError("Cannot remove seller rating while reviews exist")
    for table in ("score_dirty", "vendor_score_daily", "vendor_scores", "seller_review_audit", "seller_reviews"):
        op.drop_table(table)
    for column in ("self_dealing", "on_time", "handed_over_at", "cancel_fault"):
        op.drop_column("vendor_orders", column)
