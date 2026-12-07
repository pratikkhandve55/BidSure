"""persist PAN/GST verification attempts and trusted references

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-07
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "verified_document_registry",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("document_type", sa.String(length=8), nullable=False),
        sa.Column("identifier_digest", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("encrypted_fields", sa.Text(), nullable=False),
        sa.Column("provenance", sa.Text(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_type", "identifier_digest", name="uq_verified_doc_identity"
        ),
    )
    op.create_index(
        "ix_verified_document_registry_document_type",
        "verified_document_registry",
        ["document_type"],
    )
    op.create_index(
        "ix_verified_document_registry_status",
        "verified_document_registry",
        ["status"],
    )
    op.create_index(
        "ix_verified_document_registry_created_by",
        "verified_document_registry",
        ["created_by"],
    )
    op.create_index(
        "ix_verified_document_registry_approved_by",
        "verified_document_registry",
        ["approved_by"],
    )
    op.create_index(
        "ix_verified_document_registry_created_at",
        "verified_document_registry",
        ["created_at"],
    )

    op.create_table(
        "document_verification_attempts",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("registry_id", sa.String(length=64), nullable=True),
        sa.Column("uploaded_by", sa.String(length=64), nullable=False),
        sa.Column("document_type", sa.String(length=8), nullable=False),
        sa.Column("identifier_digest", sa.String(length=64), nullable=True),
        sa.Column("encrypted_fields", sa.Text(), nullable=False),
        sa.Column("checks", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("extractor_version", sa.Text(), nullable=False),
        sa.Column("ocr_used", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["registry_id"], ["verified_document_registry.id"]),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_document_verification_attempts_registry_id",
        "document_verification_attempts",
        ["registry_id"],
    )
    op.create_index(
        "ix_document_verification_attempts_uploaded_by",
        "document_verification_attempts",
        ["uploaded_by"],
    )
    op.create_index(
        "ix_document_verification_attempts_document_type",
        "document_verification_attempts",
        ["document_type"],
    )
    op.create_index(
        "ix_document_verification_attempts_identifier_digest",
        "document_verification_attempts",
        ["identifier_digest"],
    )
    op.create_index(
        "ix_document_verification_attempts_status",
        "document_verification_attempts",
        ["status"],
    )
    op.create_index(
        "ix_document_verification_attempts_created_at",
        "document_verification_attempts",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_document_verification_attempts_created_at",
        table_name="document_verification_attempts",
    )
    op.drop_index(
        "ix_document_verification_attempts_status",
        table_name="document_verification_attempts",
    )
    op.drop_index(
        "ix_document_verification_attempts_identifier_digest",
        table_name="document_verification_attempts",
    )
    op.drop_index(
        "ix_document_verification_attempts_document_type",
        table_name="document_verification_attempts",
    )
    op.drop_index(
        "ix_document_verification_attempts_uploaded_by",
        table_name="document_verification_attempts",
    )
    op.drop_index(
        "ix_document_verification_attempts_registry_id",
        table_name="document_verification_attempts",
    )
    op.drop_table("document_verification_attempts")
    op.drop_index(
        "ix_verified_document_registry_status",
        table_name="verified_document_registry",
    )
    op.drop_index(
        "ix_verified_document_registry_created_at",
        table_name="verified_document_registry",
    )
    op.drop_index(
        "ix_verified_document_registry_approved_by",
        table_name="verified_document_registry",
    )
    op.drop_index(
        "ix_verified_document_registry_created_by",
        table_name="verified_document_registry",
    )
    op.drop_index(
        "ix_verified_document_registry_document_type",
        table_name="verified_document_registry",
    )
    op.drop_table("verified_document_registry")
