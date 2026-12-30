"""第三阶段任务及步骤。"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    def field(name, t):
        return sa.Column(name, t, nullable=False)

    def record():
        return (
            sa.Column("id", sa.Uuid(), primary_key=True),
            field("created_at", sa.DateTime(timezone=True)),
        )

    op.create_table(
        "job",
        *record(),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("account.id"),
            nullable=False,
            index=True,
        ),
        field("kind", sa.String(24)),
        field("scenario", sa.String(24)),
        field("idempotency_key", sa.String(100)),
        field("payload_digest", sa.String(64)),
        field("state", sa.String(24)),
        field("attempt", sa.Integer),
        field("completed", sa.Integer),
        field("next_run_at", sa.DateTime(timezone=True)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        field("unread", sa.Boolean),
        sa.Column("error_code", sa.String(40)),
        sa.Column("wait_reason", sa.String(40)),
        sa.Column("cancel_reason", sa.String(40)),
        sa.UniqueConstraint("owner_id", "idempotency_key"),
    )
    op.create_index("ix_job_pick", "job", ["state", "next_run_at", "created_at"])
    op.create_index("ix_job_unread", "job", ["owner_id", "unread", "created_at"])
    op.create_table(
        "job_step",
        *record(),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("job.id"), nullable=False),
        field("step_key", sa.Integer),
        field("state", sa.String(24)),
        sa.Column("output_ref", sa.String(100)),
        sa.Column("error_code", sa.String(40)),
        sa.UniqueConstraint("job_id", "step_key"),
    )


def downgrade():
    raise RuntimeError("保留任务历史，降级需另行确认")
