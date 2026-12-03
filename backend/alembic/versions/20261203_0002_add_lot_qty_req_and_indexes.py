"""Add lot_number and quantity_requested to document_lines, unique batch sequence constraint, and performance indexes."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261203_0002"
down_revision: Union[str, Sequence[str], None] = "10c9279777d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Apply schema additions and composite indexes."""
    with op.batch_alter_table("document_lines") as batch_op:
        batch_op.add_column(sa.Column("quantity_requested", sa.Numeric(12, 3), nullable=True))
        batch_op.add_column(sa.Column("lot_number", sa.String(length=64), nullable=True))

    with op.batch_alter_table("batch_documents") as batch_op:
        batch_op.create_unique_constraint("uq_batch_documents_batch_seq", ["batch_id", "sequence_no"])

    op.create_index("ix_documents_created_at", "documents", ["created_at"])
    op.create_index("ix_documents_status_created_at", "documents", ["status", "created_at"])
    op.create_index(
        "ix_documents_submitted_status_created_at",
        "documents",
        ["submitted_by", "status", "created_at"],
    )
    op.create_index(
        "ix_attachments_doc_kind_created_at",
        "attachments",
        ["document_id", "kind", "created_at"],
    )
    op.create_index("ix_batches_created_at", "batches", ["created_at"])
    op.create_index(
        "ix_sage_movements_doc_created_at",
        "sage_movements",
        ["document_id", "created_at"],
    )


def downgrade() -> None:
    """Revert schema additions and indexes."""
    op.drop_index("ix_sage_movements_doc_created_at", table_name="sage_movements")
    op.drop_index("ix_batches_created_at", table_name="batches")
    op.drop_index("ix_attachments_doc_kind_created_at", table_name="attachments")
    op.drop_index("ix_documents_submitted_status_created_at", table_name="documents")
    op.drop_index("ix_documents_status_created_at", table_name="documents")
    op.drop_index("ix_documents_created_at", table_name="documents")

    with op.batch_alter_table("batch_documents") as batch_op:
        batch_op.drop_constraint("uq_batch_documents_batch_seq", type_="unique")

    with op.batch_alter_table("document_lines") as batch_op:
        batch_op.drop_column("lot_number")
        batch_op.drop_column("quantity_requested")
