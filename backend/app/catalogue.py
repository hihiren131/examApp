"""Public discovery, administrator catalogue authoring and free enrolments."""
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func, select, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .main import Base, User, get_db, require_admin, verify_origin
from .exams import Exam, ExamType, ExamSection, Question, ExamAttempt, require_student, current_sample_code, retired_sample, sample_display_title, LEGACY_SAMPLE_CODE, EXPANDED_SAMPLE_CODE

from .paper_seed_0008 import CATEGORIES
from .authoring import require_staff

DEFAULT_CATEGORIES = tuple(name for name, _ in CATEGORIES)

class ExamCategory(Base):
    __tablename__ = "exam_categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    name_key: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

class PreviousPaper(Base):
    __tablename__ = "previous_papers"
    __table_args__ = (UniqueConstraint("category_id", "title", "year"), CheckConstraint("year >= 1900 AND year <= 2100"))
    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("exam_categories.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    year: Mapped[int] = mapped_column(Integer)
    source_name: Mapped[str] = mapped_column(String(150))
    source_url: Mapped[str] = mapped_column(String(2048))
    published: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

class ExamCategoryLink(Base):
    __tablename__ = "exam_category_links"
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("exam_categories.id"), index=True)

class Course(Base):
    __tablename__ = "courses"
    __table_args__ = (CheckConstraint("access_type IN ('free', 'paid')"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("exam_categories.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    access_type: Mapped[str] = mapped_column(String(8))
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

class CourseExam(Base):
    __tablename__ = "course_exams"
    __table_args__ = (UniqueConstraint("course_id", "position"), CheckConstraint("position > 0"))
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer)

class Enrollment(Base):
    __tablename__ = "enrollments"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    enrolled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class CategoryInput(Input):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    active: bool = True

class PaperInput(Input):
    category_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    year: int = Field(ge=1900, le=2100)
    source_name: str = Field(min_length=1, max_length=150)
    source_url: str = Field(min_length=1, max_length=2048)
    published: bool = True

    @field_validator("source_url")
    @classmethod
    def safe_url(cls, v):
        try:
            url = urlsplit(v)
            if url.scheme != "https" or not url.hostname or url.username or url.password or any(c.isspace() or c == "\\" or ord(c) < 32 for c in v):
                raise ValueError()
            if "." not in url.hostname or url.port not in (None, 443):
                raise ValueError()
        except ValueError:
            raise ValueError("Enter a valid HTTPS source URL without credentials.")
        return v

class CategoryLinkInput(Input):
    category_id: int | None = Field(default=None, gt=0)

class CourseInput(Input):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=3000)
    category_id: int = Field(gt=0)
    access_type: Literal["free", "paid"] = "free"
    exam_ids: list[int] = Field(default_factory=list, max_length=100)
    revision: int = Field(default=0, ge=0)
    published: bool = False

    @field_validator("exam_ids")
    @classmethod
    def unique_exams(cls, ids):
        if any(i <= 0 for i in ids) or len(set(ids)) != len(ids):
            raise ValueError("Choose unique exam IDs.")
        return ids

router = APIRouter(tags=["Catalogue"])
admin_guard = [Depends(require_admin), Depends(verify_origin)]
staff_guard = [Depends(require_staff), Depends(verify_origin)]

def categories(db, public=True):
    stmt = select(ExamCategory).order_by(ExamCategory.name)
    if public:
        stmt = stmt.where(ExamCategory.active.is_(True))
    return [{"id": c.id, "name": c.name, "description": c.description, "active": c.active}
            for c in db.scalars(stmt)]

def paper_dict(p):
    return {k: getattr(p, k) for k in ("id", "category_id", "title", "year", "source_name", "source_url", "published")}

def papers(db, public=True):
    stmt = select(PreviousPaper).join(ExamCategory).order_by(PreviousPaper.year.desc(), PreviousPaper.title)
    if public:
        stmt = stmt.where(PreviousPaper.published.is_(True), ExamCategory.active.is_(True))
    return [paper_dict(p) for p in db.scalars(stmt)]

def exam_rows(db, public=True):
    # Metadata only: no question text, answer keys or user details.
    counts = (select(ExamSection.exam_id.label("exam_id"), func.count(Question.id).label("question_count"))
              .join(Question, Question.section_id == ExamSection.id)
              .group_by(ExamSection.exam_id).subquery())
    stmt = (select(Exam.id, Exam.title, Exam.description, Exam.duration_minutes,
                   ExamType.requires_access, Exam.published, ExamCategoryLink.category_id,
                   func.coalesce(counts.c.question_count, 0), Exam.code)
            .join(ExamType, Exam.exam_type_code == ExamType.code)
            .outerjoin(ExamCategoryLink, ExamCategoryLink.exam_id == Exam.id)
            .outerjoin(counts, counts.c.exam_id == Exam.id).order_by(Exam.id))
    current = current_sample_code(db)
    if public:
        stmt = stmt.where(Exam.published.is_(True))
        if current == EXPANDED_SAMPLE_CODE:
            # Preserve any existing published course references, but do not
            # list the old sample as a standalone offering.
            existing_course_exams = select(CourseExam.exam_id).join(Course).where(Course.published.is_(True))
            stmt = stmt.where((Exam.code != LEGACY_SAMPLE_CODE) | Exam.id.in_(existing_course_exams))
    return [dict(id=r[0], title=sample_display_title(r[8], r[1], current) if public else r[1], description=r[2], duration_minutes=r[3],
                 requires_access=r[4], published=r[5], category_id=r[6], question_count=r[7],
                 is_sample=r[8] == current, sample_retired=retired_sample(r[8], current))
            for r in db.execute(stmt)]

def course_rows(db, exams, public=True):
    stmt = select(Course).order_by(Course.id)
    if public:
        stmt = stmt.where(Course.published.is_(True))
    valid = {e["id"] for e in exams}
    links = {}
    for cid, eid in db.execute(select(CourseExam.course_id, CourseExam.exam_id)
                               .order_by(CourseExam.course_id, CourseExam.position)):
        if eid in valid:
            links.setdefault(cid, []).append(eid)
    return [dict(id=c.id, title=c.title, description=c.description, category_id=c.category_id,
                 access_type=c.access_type, published=c.published, revision=c.revision,
                 exam_ids=links.get(c.id, [])) for c in db.scalars(stmt)]

def snapshot(db, public=True):
    exams = exam_rows(db, public)
    return {"categories": categories(db, public), "exams": exams, "courses": course_rows(db, exams, public), "papers": papers(db, public)}

@router.get("/catalogue")
def public_catalogue(db: Session = Depends(get_db)):
    return snapshot(db)

@router.get("/admin/catalogue", dependencies=[Depends(require_admin)])
def admin_catalogue(db: Session = Depends(get_db)):
    return snapshot(db, False)

def category_exists(db, category_id):
    if db.get(ExamCategory, category_id) is None:
        raise HTTPException(422, "Select an existing category.")

def save_category(db, data, row):
    row.name, row.name_key, row.description, row.active = data.name, data.name.casefold(), data.description, data.active
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A category with this name already exists.")
    return {"id": row.id, "name": row.name, "description": row.description, "active": row.active}

@router.get("/staff/exam-categories", dependencies=[Depends(require_staff)])
def staff_categories(db: Session = Depends(get_db)):
    return categories(db, False)


@router.post("/staff/exam-categories", status_code=201, dependencies=staff_guard)
@router.post("/admin/catalogue/categories", status_code=201, dependencies=admin_guard)
def create_category(data: CategoryInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    if user.role == "teacher" and not data.active:
        raise HTTPException(403, "Only administrators can archive categories.")
    return save_category(db, data, ExamCategory())

@router.put("/staff/exam-categories/{category_id}", dependencies=staff_guard)
@router.put("/admin/catalogue/categories/{category_id}", dependencies=admin_guard)
def update_category(category_id: int, data: CategoryInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    row = db.scalar(select(ExamCategory).where(ExamCategory.id == category_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Category not found.")
    if user.role == "teacher" and data.active != row.active:
        raise HTTPException(403, "Only administrators can archive or restore categories.")
    return save_category(db, data, row)

def save_paper(db, row, data):
    category_exists(db, data.category_id)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This paper already exists for the category and year.")
    return paper_dict(row)

@router.post("/admin/catalogue/papers", status_code=201, dependencies=admin_guard)
def create_paper(data: PaperInput, db: Session = Depends(get_db)):
    return save_paper(db, PreviousPaper(), data)

@router.put("/admin/catalogue/papers/{paper_id}", dependencies=admin_guard)
def update_paper(paper_id: int, data: PaperInput, db: Session = Depends(get_db)):
    row = db.scalar(select(PreviousPaper).where(PreviousPaper.id == paper_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Previous paper not found.")
    return save_paper(db, row, data)

def active_category(db, category_id):
    category = db.get(ExamCategory, category_id)
    if category is None or not category.active:
        raise HTTPException(422, "Select an active exam category.")
    return category


def assign_exam_category(db, exam_id, category_id):
    """Caller holds exam row lock (or just inserted it). Preserve set consistency."""
    link = db.get(ExamCategoryLink, exam_id)
    if category_id is not None:
        active_category(db, category_id)
    if link and link.category_id == category_id:
        return
    set_categories = set(db.scalars(select(Course.category_id).join(CourseExam).where(CourseExam.exam_id == exam_id)))
    if any(c != category_id for c in set_categories):
        raise HTTPException(409, "Remove this exam from mismatched draft sets before changing its category.")
    if category_id is None:
        if link:
            db.delete(link)
    elif link:
        link.category_id = category_id
    else:
        db.add(ExamCategoryLink(exam_id=exam_id, category_id=category_id))


@router.put("/admin/catalogue/exams/{exam_id}", dependencies=admin_guard)
def categorize_exam(exam_id: int, data: CategoryLinkInput, db: Session = Depends(get_db)):
    exam = db.scalar(select(Exam).where(Exam.id == exam_id).with_for_update())
    if exam is None:
        raise HTTPException(404, "Exam not found.")
    previous = db.get(ExamCategoryLink, exam_id)
    changed = (previous.category_id if previous else None) != data.category_id
    assign_exam_category(db, exam_id, data.category_id)
    if changed:
        exam.revision += 1
    db.commit()
    return {"exam_id": exam_id, "category_id": data.category_id}

def save_course(db, row, data):
    active_category(db, data.category_id)
    exams = {e.id: e for e in db.scalars(select(Exam).where(Exam.id.in_(data.exam_ids))
                                        .order_by(Exam.id).with_for_update())}
    if len(exams) != len(data.exam_ids):
        raise HTTPException(422, "Some selected exams no longer exist.")
    current = current_sample_code(db)
    if any(retired_sample(e.code, current) for e in exams.values()):
        raise HTTPException(422, "Use the current sample test instead of the previous sample.")
    links = {r.exam_id: r.category_id for r in db.scalars(select(ExamCategoryLink).where(ExamCategoryLink.exam_id.in_(data.exam_ids)))}
    if any(links.get(eid) != data.category_id for eid in exams):
        raise HTTPException(422, "Every exam in a set must belong to the selected category.")
    if data.access_type == "free" and any(e.exam_type.requires_access for e in exams.values()):
        raise HTTPException(422, "Free exam sets cannot include paid exams.")
    if data.published:
        if not exams or any(not e.published for e in exams.values()):
            raise HTTPException(422, "Publish at least one exam and select only published exams.")
    row.title, row.description = data.title, data.description
    row.category_id, row.access_type, row.published = data.category_id, data.access_type, data.published
    row.revision = (row.revision or 0) + 1
    db.add(row)
    db.flush()
    db.execute(delete(CourseExam).where(CourseExam.course_id == row.id))
    db.add_all([CourseExam(course_id=row.id, exam_id=eid, position=pos)
                for pos, eid in enumerate(data.exam_ids, 1)])
    db.commit()
    return {"id": row.id, "revision": row.revision}

@router.get("/staff/exam-sets", dependencies=[Depends(require_staff)])
def staff_exam_sets(db: Session = Depends(get_db)):
    exams = exam_rows(db, False)
    return {"categories": categories(db, False), "exams": exams, "courses": course_rows(db, exams, False)}

@router.post("/staff/exam-sets", status_code=201, dependencies=[Depends(require_staff), Depends(verify_origin)])
@router.post("/admin/catalogue/courses", status_code=201, dependencies=admin_guard)
def create_course(data: CourseInput, db: Session = Depends(get_db)):
    return save_course(db, Course(), data)

@router.put("/staff/exam-sets/{course_id}", dependencies=[Depends(require_staff), Depends(verify_origin)])
@router.put("/admin/catalogue/courses/{course_id}", dependencies=admin_guard)
def update_course(course_id: int, data: CourseInput, db: Session = Depends(get_db)):
    row = db.scalar(select(Course).where(Course.id == course_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Course not found.")
    if row.published:
        raise HTTPException(409, "Published courses are locked. Create a new course to change its contents.")
    if row.revision != data.revision:
        raise HTTPException(409, "Course was updated. Refresh before editing.")
    return save_course(db, row, data)

@router.get("/student/catalogue")
def student_catalogue(student: User = Depends(require_student), db: Session = Depends(get_db)):
    data = snapshot(db)
    data["enrolled_ids"] = list(db.scalars(select(Enrollment.course_id).where(Enrollment.student_id == student.id)))
    data["completed_exam_ids"] = list(db.scalars(select(ExamAttempt.exam_id).where(
        ExamAttempt.student_id == student.id, ExamAttempt.status.in_(["submitted", "expired"])).distinct()))
    data["in_progress_exam_ids"] = list(db.scalars(select(ExamAttempt.exam_id).where(
        ExamAttempt.student_id == student.id, ExamAttempt.status == "in_progress").distinct()))
    return data

@router.post("/student/catalogue/courses/{course_id}/enroll", dependencies=[Depends(verify_origin)])
def enroll(course_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    row = db.scalar(select(Course).where(Course.id == course_id, Course.published.is_(True)).with_for_update())
    if row is None:
        raise HTTPException(404, "Course not found.")
    if row.access_type != "free":
        raise HTTPException(403, "Paid course access is not available yet.")
    if db.get(Enrollment, (course_id, student.id)) is None:
        db.add(Enrollment(course_id=course_id, student_id=student.id))
        db.commit()
    return {"course_id": course_id, "enrolled": True}
