"""requests and offers

Revision ID: 73b482ca23e6
Revises: 7355d0075ca6
Create Date: 2026-12-04 20:32:38.225982

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "73b482ca23e6"
down_revision: str | Sequence[str] | None = "7355d0075ca6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUM_TYPE_NAMES = (
    "quantity_type",
    "price_type",
    "gem_request_status",
    "offer_status",
    "offer_file_kind",
)


def upgrade() -> None:
    op.create_unique_constraint(
        op.f("uq_gem_colors_id_gem_type_id"), "gem_colors", ["id", "gem_type_id"]
    )
    op.create_unique_constraint(
        op.f("uq_gem_treatments_id_gem_type_id"), "gem_treatments", ["id", "gem_type_id"]
    )

    op.create_table(
        "gem_requests",
        sa.Column("buyer_id", sa.Uuid(), nullable=False),
        sa.Column("gem_type_id", sa.Uuid(), nullable=False),
        sa.Column("shape_id", sa.Uuid(), nullable=True),
        sa.Column("color_id", sa.Uuid(), nullable=True),
        sa.Column("treatment_id", sa.Uuid(), nullable=True),
        sa.Column("origin", sa.String(length=100), nullable=True),
        sa.Column(
            "quantity_type",
            sa.Enum("single", "pair", "layout", "parcel", name="quantity_type"),
            nullable=False,
        ),
        sa.Column("weight_from", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("weight_to", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("length_from", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("length_to", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("width_from", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("width_to", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("depth_from", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("depth_to", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("clarity", sa.String(length=50), nullable=True),
        sa.Column(
            "certificate_required", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "price_type", sa.Enum("per_carat", "total", name="price_type"), nullable=False
        ),
        sa.Column("price_from", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("price_to", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("hide_profile", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "status",
            sa.Enum("active", "closed", "expired", "blocked", name="gem_request_status"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint("weight_from > 0", name=op.f("ck_gem_requests_weight_from_positive")),
        sa.CheckConstraint("weight_to > 0", name=op.f("ck_gem_requests_weight_to_positive")),
        sa.CheckConstraint("length_from > 0", name=op.f("ck_gem_requests_length_from_positive")),
        sa.CheckConstraint("length_to > 0", name=op.f("ck_gem_requests_length_to_positive")),
        sa.CheckConstraint("width_from > 0", name=op.f("ck_gem_requests_width_from_positive")),
        sa.CheckConstraint("width_to > 0", name=op.f("ck_gem_requests_width_to_positive")),
        sa.CheckConstraint("depth_from > 0", name=op.f("ck_gem_requests_depth_from_positive")),
        sa.CheckConstraint("depth_to > 0", name=op.f("ck_gem_requests_depth_to_positive")),
        sa.CheckConstraint(
            "price_from >= 0", name=op.f("ck_gem_requests_price_from_not_negative")
        ),
        sa.CheckConstraint("price_to >= 0", name=op.f("ck_gem_requests_price_to_not_negative")),
        sa.CheckConstraint("weight_from <= weight_to", name=op.f("ck_gem_requests_weight_range")),
        sa.CheckConstraint("length_from <= length_to", name=op.f("ck_gem_requests_length_range")),
        sa.CheckConstraint("width_from <= width_to", name=op.f("ck_gem_requests_width_range")),
        sa.CheckConstraint("depth_from <= depth_to", name=op.f("ck_gem_requests_depth_range")),
        sa.CheckConstraint("price_from <= price_to", name=op.f("ck_gem_requests_price_range")),
        sa.ForeignKeyConstraint(
            ["gem_type_id"],
            ["gem_types.id"],
            name=op.f("fk_gem_requests_gem_type_id_gem_types"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["shape_id"],
            ["shapes.id"],
            name=op.f("fk_gem_requests_shape_id_shapes"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["color_id", "gem_type_id"],
            ["gem_colors.id", "gem_colors.gem_type_id"],
            name=op.f("fk_gem_requests_color_id_gem_colors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["treatment_id", "gem_type_id"],
            ["gem_treatments.id", "gem_treatments.gem_type_id"],
            name=op.f("fk_gem_requests_treatment_id_gem_treatments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gem_requests")),
    )
    op.create_index(
        op.f("ix_gem_requests_buyer_id"), "gem_requests", ["buyer_id"], unique=False
    )
    op.create_index(
        "ix_gem_requests_feed",
        "gem_requests",
        ["status", "gem_type_id", "expires_at"],
        unique=False,
    )

    op.create_table(
        "offers",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("seller_id", sa.Uuid(), nullable=False),
        sa.Column("weight", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("length", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("width", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("depth", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column(
            "price_type",
            postgresql.ENUM("per_carat", "total", name="price_type", create_type=False),
            nullable=False,
        ),
        sa.Column("price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("certificate_lab", sa.String(length=100), nullable=True),
        sa.Column("certificate_number", sa.String(length=100), nullable=True),
        sa.Column("comment", sa.String(length=500), nullable=True),
        sa.Column(
            "status",
            sa.Enum("sent", "accepted", "rejected", "withdrawn", name="offer_status"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint("weight > 0", name=op.f("ck_offers_weight_positive")),
        sa.CheckConstraint("length > 0", name=op.f("ck_offers_length_positive")),
        sa.CheckConstraint("width > 0", name=op.f("ck_offers_width_positive")),
        sa.CheckConstraint("depth > 0", name=op.f("ck_offers_depth_positive")),
        sa.CheckConstraint("price > 0", name=op.f("ck_offers_price_positive")),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["gem_requests.id"],
            name=op.f("fk_offers_request_id_gem_requests"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_offers")),
        sa.UniqueConstraint("request_id", "seller_id", name=op.f("uq_offers_request_id_seller_id")),
    )
    op.create_index(op.f("ix_offers_seller_id"), "offers", ["seller_id"], unique=False)

    op.create_table(
        "offer_files",
        sa.Column("offer_id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind", sa.Enum("photo", "certificate", name="offer_file_kind"), nullable=False
        ),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("size_bytes > 0", name=op.f("ck_offer_files_size_bytes_positive")),
        sa.ForeignKeyConstraint(
            ["offer_id"],
            ["offers.id"],
            name=op.f("fk_offer_files_offer_id_offers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_offer_files")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_offer_files_storage_key")),
    )
    op.create_index(op.f("ix_offer_files_offer_id"), "offer_files", ["offer_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_offer_files_offer_id"), table_name="offer_files")
    op.drop_table("offer_files")

    op.drop_index(op.f("ix_offers_seller_id"), table_name="offers")
    op.drop_table("offers")

    op.drop_index("ix_gem_requests_feed", table_name="gem_requests")
    op.drop_index(op.f("ix_gem_requests_buyer_id"), table_name="gem_requests")
    op.drop_table("gem_requests")

    op.drop_constraint(op.f("uq_gem_treatments_id_gem_type_id"), "gem_treatments", type_="unique")
    op.drop_constraint(op.f("uq_gem_colors_id_gem_type_id"), "gem_colors", type_="unique")

    for type_name in ENUM_TYPE_NAMES:
        op.execute(f"DROP TYPE IF EXISTS {type_name}")
