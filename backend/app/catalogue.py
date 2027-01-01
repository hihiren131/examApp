"""Public discovery, administrator catalogue authoring and free enrolments."""
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, JSON, LargeBinary, UniqueConstraint, func, select, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .main import Base, User, get_db, require_admin, verify_origin
from .audit_trail import record_activity, renamed
from .exams import Exam, ExamType, ExamSection, Question, ExamAttempt, require_student, current_sample_code, retired_sample, sample_display_title, LEGACY_SAMPLE_CODE, EXPANDED_SAMPLE_CODE

from .paper_seed_0008 import CATEGORIES
from .authoring import require_staff, commit_deletion
from .course_media import MAX_ENCODED, normalize_cover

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

class CoursePresentation(Base):
    __tablename__ = "course_presentations"
    __table_args__ = (
        CheckConstraint("price_paise IS NULL OR (price_paise > 0 AND price_paise <= 10000000)"),
        CheckConstraint("sale_price_paise IS NULL OR (price_paise IS NOT NULL AND sale_price_paise > 0 AND sale_price_paise < price_paise)"),
    )
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True)
    price_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sale_price_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    highlights: Mapped[list[str]] = mapped_column(JSON, default=list)


class CourseCover(Base):
    __tablename__ = "course_covers"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True)
    image: Mapped[bytes] = mapped_column(LargeBinary)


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

class CategoryStatusInput(Input):
    active: bool = Field(strict=True)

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

class PresentationInput(Input):
    description: str = Field(default="", max_length=3000)
    price_paise: int | None = Field(default=None, gt=0, le=10000000, strict=True)
    sale_price_paise: int | None = Field(default=None, gt=0, le=10000000, strict=True)
    tags: list[str] = Field(default_factory=list, max_length=4)
    highlights: list[str] = Field(default_factory=list, max_length=5)
    cover_base64: str | None = Field(default=None, max_length=MAX_ENCODED)
    remove_cover: bool = False
    revision: int = Field(default=0, ge=0)

    @field_validator("tags", "highlights")
    @classmethod
    def valid_labels(cls, values, info):
        limit = 24 if info.field_name == "tags" else 80
        normalized = [" ".join(v.split()) for v in values]
        if any(not v or len(v) > limit for v in normalized):
            raise ValueError(f"Each item must contain 1–{limit} characters.")
        if len({v.casefold() for v in normalized}) != len(normalized):
            raise ValueError("Duplicate items are not allowed.")
        return normalized

    @model_validator(mode="after")
    def validate_presentation(self):
        if self.cover_base64 is not None and self.remove_cover:
            raise ValueError("Choose either upload or remove cover.")
        return self


class CourseInput(PresentationInput):
    title: str = Field(min_length=1, max_length=200)
    category_id: int = Field(gt=0)
    access_type: Literal["free", "paid"] = "free"
    exam_ids: list[int] = Field(default_factory=list, max_length=100)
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
    rows = list(db.scalars(stmt))
    ids = [c.id for c in rows]
    promos = {p.course_id: p for p in db.scalars(select(CoursePresentation).where(CoursePresentation.course_id.in_(ids)))}
    covers = set(db.scalars(select(CourseCover.course_id).where(CourseCover.course_id.in_(ids))))
    return [dict(id=c.id, title=c.title, description=c.description, category_id=c.category_id,
                 access_type=c.access_type, published=c.published, revision=c.revision,
                 exam_ids=links.get(c.id, []),
                 price_paise=promos[c.id].price_paise if c.id in promos else None,
                 sale_price_paise=promos[c.id].sale_price_paise if c.id in promos else None,
                 tags=promos[c.id].tags if c.id in promos else [],
                 highlights=promos[c.id].highlights if c.id in promos else [],
                 cover_url=(f"/api/{'catalogue' if public else 'staff'}/exam-sets/{c.id}/cover?v={c.revision}" if c.id in covers else None))
            for c in rows]

def snapshot(db, public=True):
    exams = exam_rows(db, public)
    return {"categories": categories(db, public), "exams": exams, "courses": course_rows(db, exams, public), "papers": papers(db, public)}

@router.get("/catalogue")
def public_catalogue(db: Session = Depends(get_db)):
    return snapshot(db)

@router.get("/staff/catalogue", dependencies=[Depends(require_staff)])
@router.get("/admin/catalogue", dependencies=[Depends(require_admin)])
def admin_catalogue(db: Session = Depends(get_db)):
    return snapshot(db, False)

def category_exists(db, category_id):
    if db.get(ExamCategory, category_id) is None:
        raise HTTPException(422, "Select an existing category.")

def save_category(db, data, row, user, action):
    old_name = row.name if action == "edit" else None
    old_active = row.active if action == "edit" else None
    row.name, row.name_key, row.description, row.active = data.name, data.name.casefold(), data.description, data.active
    db.add(row)
    try:
        db.flush()
        record_activity(db, user, action, "exam_category", row.id,
                        f'{"Created" if action == "create" else "Edited"} exam category {renamed(old_name, row.name)}; '
                        f'status {"active" if row.active else "archived"}' +
                        (f' (previously {"active" if old_active else "archived"})' if old_active is not None and old_active != row.active else '') + '.')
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
    return save_category(db, data, ExamCategory(), user, "create")

@router.put("/staff/exam-categories/{category_id}", dependencies=staff_guard)
@router.put("/admin/catalogue/categories/{category_id}", dependencies=admin_guard)
def update_category(category_id: int, data: CategoryInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    row = db.scalar(select(ExamCategory).where(ExamCategory.id == category_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Category not found.")
    if user.role == "teacher" and data.active != row.active:
        raise HTTPException(403, "Only administrators can archive or restore categories.")
    return save_category(db, data, row, user, "edit")

@router.put("/staff/exam-categories/{category_id}/status", dependencies=admin_guard)
def update_category_status(category_id: int, data: CategoryStatusInput, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    # Archive/restore changes visibility only. Never overwrite a concurrently
    # edited category name or description with values from a stale list row.
    row = db.scalar(select(ExamCategory).where(ExamCategory.id == category_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Category not found.")
    if row.active != data.active:
        row.active = data.active
        record_activity(db, user, "edit", "exam_category", row.id,
                        f'{"Restored" if data.active else "Archived"} exam category "{row.name}"; status {"active" if data.active else "archived"}.')
        db.commit()
    return {"id": row.id, "name": row.name, "description": row.description, "active": row.active}


@router.delete("/staff/exam-categories/{category_id}", status_code=204, dependencies=staff_guard)
@router.delete("/admin/catalogue/categories/{category_id}", status_code=204, dependencies=admin_guard)
def delete_category(category_id: int, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    row = db.scalar(select(ExamCategory).where(ExamCategory.id == category_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Category not found. / શ્રેણી મળી નથી.")
    if (db.scalar(select(ExamCategoryLink.exam_id).where(ExamCategoryLink.category_id == category_id).limit(1)) is not None
        or db.scalar(select(Course.id).where(Course.category_id == category_id).limit(1)) is not None
        or db.scalar(select(PreviousPaper.id).where(PreviousPaper.category_id == category_id).limit(1)) is not None):
        raise HTTPException(409, "This category is used by exams, exam sets or previous papers. Remove those links first. / આ શ્રેણી અન્ય રેકોર્ડમાં વપરાય છે.")
    record_activity(db, user, "delete", "exam_category", row.id, f'Deleted exam category "{row.name}".')
    db.delete(row)
    commit_deletion(db)


def save_paper(db, row, data, user, action):
    old_title = row.title if action == "edit" else None
    category_exists(db, data.category_id)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    db.add(row)
    try:
        db.flush()
        record_activity(db, user, action, "previous_paper", row.id,
                        f'{"Created" if action == "create" else "Edited"} previous paper {renamed(old_title, row.title)} ({row.year}); '
                        f'category #{row.category_id}; {"published" if row.published else "hidden"}.')
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This paper already exists for the category and year.")
    return paper_dict(row)

@router.post("/staff/catalogue/papers", status_code=201, dependencies=staff_guard)
@router.post("/admin/catalogue/papers", status_code=201, dependencies=admin_guard)
def create_paper(data: PaperInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    return save_paper(db, PreviousPaper(), data, user, "create")

@router.put("/staff/catalogue/papers/{paper_id}", dependencies=staff_guard)
@router.put("/admin/catalogue/papers/{paper_id}", dependencies=admin_guard)
def update_paper(paper_id: int, data: PaperInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    row = db.scalar(select(PreviousPaper).where(PreviousPaper.id == paper_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Previous paper not found.")
    return save_paper(db, row, data, user, "edit")

@router.delete("/staff/catalogue/papers/{paper_id}", status_code=204, dependencies=staff_guard)
@router.delete("/admin/catalogue/papers/{paper_id}", status_code=204, dependencies=admin_guard)
def delete_paper(paper_id: int, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    row = db.scalar(select(PreviousPaper).where(PreviousPaper.id == paper_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Previous paper not found. / અગાઉનું પ્રશ્નપત્ર મળ્યું નથી.")
    record_activity(db, user, "delete", "previous_paper", row.id, f'Deleted previous paper "{row.title}" ({row.year}).')
    db.delete(row)
    commit_deletion(db)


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
        raise HTTPException(409, "Remove this exam from mismatched draft sets before changing its category. / શ્રેણી બદલતાં પહેલાં પરીક્ષાને અસંગત ડ્રાફ્ટ સેટમાંથી દૂર કરો.")
    if category_id is None:
        if link:
            db.delete(link)
    elif link:
        link.category_id = category_id
    else:
        db.add(ExamCategoryLink(exam_id=exam_id, category_id=category_id))


@router.put("/staff/catalogue/exams/{exam_id}", dependencies=staff_guard)
@router.put("/admin/catalogue/exams/{exam_id}", dependencies=admin_guard)
def categorize_exam(exam_id: int, data: CategoryLinkInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    exam = db.scalar(select(Exam).where(Exam.id == exam_id).with_for_update())
    if exam is None:
        raise HTTPException(404, "Exam not found.")
    previous = db.get(ExamCategoryLink, exam_id)
    old_id = previous.category_id if previous else None
    changed = old_id != data.category_id
    assign_exam_category(db, exam_id, data.category_id)
    if changed:
        exam.revision += 1
        action = "delete" if data.category_id is None else ("create" if old_id is None else "edit")
        record_activity(db, user, action, "exam_assignment", exam.id,
                        f'Changed category assignment for exam "{exam.title}": category {old_id or "none"} → {data.category_id or "none"}.')
    db.commit()
    return {"exam_id": exam_id, "category_id": data.category_id}

@router.delete("/staff/catalogue/exams/{exam_id}", status_code=204, dependencies=staff_guard)
@router.delete("/admin/catalogue/exams/{exam_id}", status_code=204, dependencies=admin_guard)
def delete_exam_assignment(exam_id: int, category_id: int = Query(gt=0), user: User = Depends(require_staff), db: Session = Depends(get_db)):
    """Remove the category assignment only; never delete an exam from Catalogue."""
    exam = db.scalar(select(Exam).where(Exam.id == exam_id).with_for_update())
    if exam is None:
        raise HTTPException(404, "Exam not found. / પરીક્ષા મળી નથી.")
    link = db.get(ExamCategoryLink, exam_id)
    if link is None:
        raise HTTPException(404, "Exam category assignment not found. / પરીક્ષાની શ્રેણી મળી નથી.")
    if link.category_id != category_id:
        raise HTTPException(409, "The assignment changed. Refresh before removing it. / શ્રેણી બદલાઈ છે. ફરીથી લોડ કરો.")
    assign_exam_category(db, exam_id, None)
    exam.revision += 1
    record_activity(db, user, "delete", "exam_assignment", exam.id,
                    f'Removed category #{category_id} assignment from exam "{exam.title}"; exam retained.')
    commit_deletion(db)


def apply_presentation(db, row, data):
    """Staff writes use the course revision and lock; cover data is never in listings."""
    promo = db.get(CoursePresentation, row.id)
    old_price = promo.price_paise if promo else None
    old_sale = promo.sale_price_paise if promo else None
    price = data.price_paise if "price_paise" in data.model_fields_set else old_price
    sale = data.sale_price_paise if "sale_price_paise" in data.model_fields_set else old_sale
    if row.access_type == "free":
        if ("price_paise" in data.model_fields_set and data.price_paise is not None
                or "sale_price_paise" in data.model_fields_set and data.sale_price_paise is not None):
            raise HTTPException(422, "Free sets cannot have a price or discount.")
        price = sale = None
    if sale is not None and (price is None or sale >= price):
        raise HTTPException(422, "Discounted price must be lower than the original price.")
    if promo is None:
        promo = CoursePresentation(course_id=row.id, tags=[], highlights=[])
        db.add(promo)
    promo.price_paise, promo.sale_price_paise = price, sale
    if "tags" in data.model_fields_set:
        promo.tags = data.tags
    if "highlights" in data.model_fields_set:
        promo.highlights = data.highlights
    if data.cover_base64 is not None:
        image = normalize_cover(data.cover_base64)
        cover = db.get(CourseCover, row.id)
        if cover is None:
            db.add(CourseCover(course_id=row.id, image=image))
        else:
            cover.image = image
    elif data.remove_cover:
        cover = db.get(CourseCover, row.id)
        if cover is not None:
            db.delete(cover)


@router.get("/catalogue/exam-sets/{course_id}/cover")
def public_course_cover(course_id: int, db: Session = Depends(get_db)):
    image = db.scalar(select(CourseCover.image).join(Course).join(ExamCategory)
                      .where(CourseCover.course_id == course_id, Course.published.is_(True), ExamCategory.active.is_(True)))
    if image is None:
        raise HTTPException(404, "Cover not found.")
    return Response(image, media_type="image/webp", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/staff/exam-sets/{course_id}/cover", dependencies=[Depends(require_staff)])
def staff_course_cover(course_id: int, db: Session = Depends(get_db)):
    image = db.scalar(select(CourseCover.image).where(CourseCover.course_id == course_id))
    if image is None:
        raise HTTPException(404, "Cover not found.")
    return Response(image, media_type="image/webp", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.put("/staff/exam-sets/{course_id}/presentation", dependencies=staff_guard)
def update_course_presentation(course_id: int, data: PresentationInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    row = db.scalar(select(Course).where(Course.id == course_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Exam set not found.")
    if row.revision != data.revision:
        raise HTTPException(409, "Exam set was updated. Refresh before editing.")
    if "description" in data.model_fields_set:
        row.description = data.description
    apply_presentation(db, row, data)
    row.revision += 1
    record_activity(db, user, "edit", "exam_set", row.id,
                    f'Edited presentation of exam set "{row.title}"; revision {row.revision}; '
                    f'fields: {", ".join(sorted(data.model_fields_set - {"revision", "cover_base64"})) or "none"}'
                    + ('; cover updated' if data.cover_base64 else '') + '.')
    db.commit()
    return {"id": row.id, "revision": row.revision}


def save_course(db, row, data, user, action):
    old_title = row.title if action == "edit" else None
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
    apply_presentation(db, row, data)
    db.execute(delete(CourseExam).where(CourseExam.course_id == row.id))
    db.add_all([CourseExam(course_id=row.id, exam_id=eid, position=pos)
                for pos, eid in enumerate(data.exam_ids, 1)])
    record_activity(db, user, action, "exam_set", row.id,
                    f'{"Created" if action == "create" else "Edited"} exam set {renamed(old_title, row.title)}; '
                    f'category #{row.category_id}; {row.access_type}; {len(data.exam_ids)} exams; '
                    f'{"published" if row.published else "draft"}; revision {row.revision}.')
    if row.published:
        record_activity(db, user, "publish", "exam_set", row.id, f'Published exam set "{row.title}"; revision {row.revision}.')
    db.commit()
    return {"id": row.id, "revision": row.revision}

@router.get("/staff/exam-sets", dependencies=[Depends(require_staff)])
def staff_exam_sets(db: Session = Depends(get_db)):
    exams = exam_rows(db, False)
    return {"categories": categories(db, False), "exams": exams, "courses": course_rows(db, exams, False)}

@router.post("/staff/exam-sets", status_code=201, dependencies=[Depends(require_staff), Depends(verify_origin)])
@router.post("/admin/catalogue/courses", status_code=201, dependencies=admin_guard)
def create_course(data: CourseInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    return save_course(db, Course(), data, user, "create")

@router.put("/staff/exam-sets/{course_id}", dependencies=[Depends(require_staff), Depends(verify_origin)])
@router.put("/admin/catalogue/courses/{course_id}", dependencies=admin_guard)
def update_course(course_id: int, data: CourseInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    row = db.scalar(select(Course).where(Course.id == course_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Course not found.")
    if row.published:
        raise HTTPException(409, "Published courses are locked. Create a new course to change its contents.")
    if row.revision != data.revision:
        raise HTTPException(409, "Course was updated. Refresh before editing.")
    return save_course(db, row, data, user, "edit")

@router.delete("/staff/exam-sets/{course_id}", status_code=204, dependencies=staff_guard)
@router.delete("/admin/catalogue/courses/{course_id}", status_code=204, dependencies=admin_guard)
def delete_course(course_id: int, revision: int = Query(ge=1), user: User = Depends(require_staff), db: Session = Depends(get_db)):
    from .payments import PaymentOrder
    row = db.scalar(select(Course).where(Course.id == course_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Exam set not found. / પરીક્ષા સેટ મળ્યો નથી.")
    if row.revision != revision:
        raise HTTPException(409, "Exam set was updated. Refresh before deleting. / પરીક્ષા સેટ બદલાયો છે. ફરીથી લોડ કરો.")
    if (db.scalar(select(Enrollment.student_id).where(Enrollment.course_id == course_id).limit(1)) is not None
        or db.scalar(select(PaymentOrder.id).where(PaymentOrder.course_id == course_id).limit(1)) is not None):
        raise HTTPException(409, "This exam set has enrollment or payment history and cannot be deleted. / આ સેટમાં નોંધણી અથવા ચુકવણીનો ઇતિહાસ છે.")
    # Remove set-owned associations/media only. The individual exams and their history remain.
    db.execute(delete(CourseExam).where(CourseExam.course_id == course_id))
    db.execute(delete(CoursePresentation).where(CoursePresentation.course_id == course_id))
    db.execute(delete(CourseCover).where(CourseCover.course_id == course_id))
    record_activity(db, user, "delete", "exam_set", row.id,
                    f'Deleted exam set "{row.title}" (revision {row.revision}); individual exams retained.')
    db.delete(row)
    commit_deletion(db)


@router.get("/student/catalogue")
def student_catalogue(student: User = Depends(require_student), db: Session = Depends(get_db)):
    data = snapshot(db)
    from .exams import purchased_exam_access
    for exam in data["exams"]:
        if exam["requires_access"]:
            exam["access_granted"] = purchased_exam_access(db, student.id, exam["id"])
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
