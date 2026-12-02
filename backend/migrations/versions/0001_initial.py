from alembic import op
import sqlalchemy as sa
revision='0001_initial'
down_revision=None
branch_labels=None
depends_on=None
def upgrade():
    op.create_table('users',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('full_name',sa.String(120),nullable=False),sa.Column('email',sa.String(255),nullable=False),sa.Column('password_hash',sa.String(255),nullable=False),sa.Column('role',sa.String(10),nullable=False),sa.Column('status',sa.String(10),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('email'))
    op.create_index('ix_users_email','users',['email'])
    op.create_index('ix_users_status','users',['status'])
    op.create_table('buildings',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('users.id',ondelete='CASCADE'),nullable=False),sa.Column('building_name',sa.String(120),nullable=False),sa.Column('consumer_id',sa.String(20),nullable=False),sa.Column('provider',sa.String(20),nullable=False),sa.Column('city',sa.String(80),nullable=False),sa.Column('status',sa.String(10),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('user_id','consumer_id',name='uq_user_consumer'))
    op.create_index('ix_buildings_user_id','buildings',['user_id'])
    op.create_table('bills',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('building_id',sa.Integer(),sa.ForeignKey('buildings.id',ondelete='CASCADE'),nullable=False),sa.Column('billing_month',sa.String(20),nullable=False),sa.Column('units_consumed',sa.Integer(),nullable=True),sa.Column('current_bill_amount',sa.Numeric(12,2),nullable=True),sa.Column('payable_amount',sa.Numeric(12,2),nullable=True),sa.Column('retrieval_method',sa.String(20),nullable=False),sa.Column('retrieval_status',sa.String(20),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('building_id','billing_month',name='uq_building_billing_month'))
    op.create_index('ix_bills_building_id','bills',['building_id'])
    op.create_index('ix_bills_building_month','bills',['building_id','billing_month'])
    op.create_table('admin_activity_logs',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('administrator_id',sa.Integer(),sa.ForeignKey('users.id',ondelete='RESTRICT'),nullable=False),sa.Column('action_type',sa.String(50),nullable=False),sa.Column('target_entity',sa.String(50),nullable=False),sa.Column('target_entity_id',sa.String(80),nullable=False),sa.Column('description',sa.Text(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_admin_activity_logs_administrator_id','admin_activity_logs',['administrator_id'])
    op.create_table('bill_retrieval_attempts',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('building_id',sa.Integer(),sa.ForeignKey('buildings.id',ondelete='CASCADE'),nullable=False),sa.Column('retrieval_method',sa.String(20),nullable=False),sa.Column('status',sa.String(20),nullable=False),sa.Column('message',sa.Text(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_bill_retrieval_attempts_building_id','bill_retrieval_attempts',['building_id'])
    op.create_index('ix_bill_retrieval_attempts_status','bill_retrieval_attempts',['status'])
def downgrade():
    op.drop_table('bill_retrieval_attempts'); op.drop_table('admin_activity_logs'); op.drop_table('bills'); op.drop_table('buildings'); op.drop_table('users')
