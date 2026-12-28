"""Gujarat-focused categories and externally linked previous papers."""
from alembic import op
import sqlalchemy as sa
from app.paper_seed_0008 import CATEGORIES, PAPERS

revision = "0008_gujarat_papers"
down_revision = "0007_catalogue"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    if "active" not in {c["name"] for c in sa.inspect(bind).get_columns("exam_categories")}:
        op.add_column("exam_categories", sa.Column("active", sa.Boolean(), server_default=sa.true(), nullable=False))
    if not sa.inspect(bind).has_table("previous_papers"):
        op.create_table("previous_papers",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("category_id", sa.Integer(), sa.ForeignKey("exam_categories.id"), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("year", sa.Integer(), nullable=False),
            sa.Column("source_name", sa.String(150), nullable=False),
            sa.Column("source_url", sa.String(2048), nullable=False),
            sa.Column("published", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.UniqueConstraint("category_id", "title", "year"),
            sa.CheckConstraint("year >= 1900 AND year <= 2100"))
        op.create_index("ix_previous_papers_category_id", "previous_papers", ["category_id"])
    cat = sa.table("exam_categories", sa.column("id", sa.Integer()), sa.column("name", sa.String()),
        sa.column("name_key", sa.String()), sa.column("description", sa.Text()), sa.column("active", sa.Boolean()))
    paper = sa.table("previous_papers", sa.column("category_id", sa.Integer()), sa.column("title", sa.String()),
        sa.column("year", sa.Integer()), sa.column("source_name", sa.String()), sa.column("source_url", sa.String()), sa.column("published", sa.Boolean()))
    def find(name):
        return bind.scalar(sa.select(cat.c.id).where(cat.c.name_key == name.casefold()))
    for old, new in (("Police and PSI", "GPRB"), ("TET and TAT", "SEB (TET/TAT)")):
        if find(old) is not None:
            if find(new) is None:
                bind.execute(cat.update().where(cat.c.id == find(old)).values(name=new, name_key=new.casefold()))
            else:
                bind.execute(cat.update().where(cat.c.id == find(old)).values(active=False))
    bind.execute(cat.update().where(cat.c.name_key.in_(["banking", "railway"])).values(active=False))
    for name, desc in CATEGORIES:
        if find(name) is None:
            bind.execute(cat.insert().values(name=name, name_key=name.casefold(), description=desc, active=True))
        else:
            bind.execute(cat.update().where(cat.c.id == find(name), cat.c.description == "").values(description=desc))
    for category, title, year, source, url in PAPERS:
        cid = find(category)
        exists = bind.scalar(sa.select(sa.func.count()).select_from(paper).where(paper.c.category_id == cid, paper.c.title == title, paper.c.year == year))
        if not exists:
            bind.execute(paper.insert().values(category_id=cid, title=title, year=year, source_name=source, source_url=url, published=True))

def downgrade():
    raise RuntimeError("Previous paper and category data must not be discarded. Restore a verified backup instead.")
