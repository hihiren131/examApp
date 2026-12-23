"""Subject catalogue and staff-only exam authoring."""
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .main import User, engine, get_db, require_user, verify_origin
from .exams import Subject, Exam, ExamSection, Question, QuestionOption, ExamAttempt

DEFAULT_SUBJECTS = (
    ("maths", "Maths"),
    ("history", "History (with special reference to Gujarat)"),
    ("heritage", "Cultural Heritage (India & Gujarat)"),
    ("polity", "Indian Polity, Constitution, Social Justice & International Relations"),
    ("reasoning", "Reasoning & General Mental Ability"),
    ("economy", "Indian & Gujarat Economy and Planning"),
    ("geography", "Geography (Physical, Indian, and Gujarat)"),
    ("science", "Science, Technology & Environment"),
    ("current-events", "Current Events"),
)


def name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def initialize_subjects_and_schema():
    """Add new columns without replacing previous exams or responses."""
    with engine.begin() as conn:
        exam_cols = {c["name"] for c in inspect(conn).get_columns("exams")}
        section_cols = {c["name"] for c in inspect(conn).get_columns("exam_sections")}
        if "revision" not in exam_cols:
            conn.execute(text("ALTER TABLE exams ADD COLUMN revision INTEGER NOT NULL DEFAULT 1"))
        if "created_by_id" not in exam_cols:
            conn.execute(text("ALTER TABLE exams ADD COLUMN created_by_id INTEGER REFERENCES users(id)"))
        if "subject_id" not in section_cols:
            conn.execute(text("ALTER TABLE exam_sections ADD COLUMN subject_id INTEGER REFERENCES subjects(id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_exam_sections_subject_id ON exam_sections (subject_id)"))
        # Seed by stable identifier, so a renamed subject doesn't reappear on restart.
        with Session(bind=conn) as db:
            for code, name in DEFAULT_SUBJECTS:
                if db.scalar(select(Subject.id).where(Subject.code == code)) is None:
                    existing = db.scalar(select(Subject).where(Subject.name_key == name_key(name)))
                    if existing:
                        existing.code = code
                    else:
                        db.add(Subject(code=code, name=name, name_key=name_key(name), description=""))
            db.flush()
            aliases = {"quantitative aptitude": "maths", "logical reasoning": "reasoning"}
            for section in db.execute(text("SELECT id, title FROM exam_sections WHERE subject_id IS NULL")).mappings().all():
                key = name_key(section["title"])
                if key in aliases:
                    subject = db.scalar(select(Subject).where(Subject.code == aliases[key]))
                else:
                    subject = db.scalar(select(Subject).where(Subject.name_key == key))
                if subject is None:
                    subject = Subject(code="legacy-" + uuid4().hex, name=section["title"], name_key=key, description="Migrated from a previous exam.")
                    db.add(subject)
                    db.flush()
                db.execute(text("UPDATE exam_sections SET subject_id = :subject_id WHERE id = :id"),
                           {"subject_id": subject.id, "id": section["id"]})
            db.flush()
        # SQLite does not support ALTER COLUMN; the migration backfills all rows.
        # Fresh databases have NOT NULL from the model, upgraded PostgreSQL gains it here.
        if conn.dialect.name == "postgresql" and "subject_id" not in section_cols:
            conn.execute(text("ALTER TABLE exam_sections ALTER COLUMN subject_id SET NOT NULL"))


def require_staff(user: User = Depends(require_user)):
    if user.role not in ("admin", "teacher"):
        raise HTTPException(403, "Admin or teacher access required.")
    return user


router = APIRouter(prefix="/staff", tags=["Subjects and exam authoring"], dependencies=[Depends(require_staff)])
write_guard = [Depends(verify_origin)]


class StrictInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class SubjectInput(StrictInput):
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=1500)


class OptionInput(StrictInput):
    label: str = Field(min_length=1, max_length=2000)
    is_correct: bool = False


class QuestionInput(StrictInput):
    prompt: str = Field(min_length=1, max_length=10000)
    kind: Literal["single", "multiple"]
    positive_marks: Decimal = Field(gt=0, le=100000, max_digits=8, decimal_places=2)
    negative_marks: Decimal = Field(ge=0, le=100000, max_digits=8, decimal_places=2)
    explanation: str = Field(default="", max_length=10000)
    options: list[OptionInput] = Field(min_length=2, max_length=20)

    @model_validator(mode="after")
    def valid_choices(self):
        correct = sum(o.is_correct for o in self.options)
        if correct == 0 or (self.kind == "single" and correct != 1):
            raise ValueError("Single-select requires exactly one correct option; multi-select requires at least one.")
        if len({name_key(o.label) for o in self.options}) != len(self.options):
            raise ValueError("Answer options must be distinct.")
        return self


class SectionInput(StrictInput):
    subject_id: int = Field(gt=0)
    questions: list[QuestionInput] = Field(default_factory=list, max_length=500)


class ExamInput(StrictInput):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=3000)
    duration_minutes: int = Field(ge=1, le=1440)
    sections: list[SectionInput] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def valid_sections(self):
        if len({s.subject_id for s in self.sections}) != len(self.sections):
            raise ValueError("Use each subject at most once per exam.")
        if sum(len(s.questions) for s in self.sections) > 500:
            raise ValueError("An exam may contain at most 500 questions.")
        return self


class ExamUpdate(ExamInput):
    revision: int = Field(ge=1)


class RevisionInput(StrictInput):
    revision: int = Field(ge=1)


def subject_data(subject):
    return {"id": subject.id, "name": subject.name, "description": subject.description}


def save_subject(db, subject, data):
    subject.name = " ".join(data.name.split())
    subject.name_key = name_key(data.name)
    subject.description = data.description
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A subject with this name already exists.")
    return subject_data(subject)


@router.get("/subjects")
def list_subjects(db: Session = Depends(get_db)):
    return [subject_data(s) for s in db.scalars(select(Subject).order_by(Subject.id))]


@router.post("/subjects", status_code=201, dependencies=write_guard)
def create_subject(data: SubjectInput, db: Session = Depends(get_db)):
    subject = Subject(code="subject-" + uuid4().hex)
    db.add(subject)
    return save_subject(db, subject, data)


@router.put("/subjects/{subject_id}", dependencies=write_guard)
def update_subject(subject_id: int, data: SubjectInput, db: Session = Depends(get_db)):
    subject = db.scalar(select(Subject).where(Subject.id == subject_id).with_for_update())
    if subject is None:
        raise HTTPException(404, "Subject not found.")
    return save_subject(db, subject, data)


def attempt_count(db, exam_id):
    return db.scalar(select(func.count()).select_from(ExamAttempt).where(ExamAttempt.exam_id == exam_id))


def summary(db, exam):
    questions = [q for s in exam.sections for q in s.questions]
    return {
        "id": exam.id, "title": exam.title, "description": exam.description, "duration_minutes": exam.duration_minutes,
        "published": exam.published, "revision": exam.revision, "question_count": len(questions),
        "section_count": len(exam.sections), "maximum_marks": float(sum(q.positive_marks for q in questions)),
        "attempt_count": attempt_count(db, exam.id),
    }


def exam_data(db, exam):
    return {**summary(db, exam), "sections": [
        {"subject_id": s.subject_id, "title": s.title, "questions": [
            {"prompt": q.prompt, "kind": q.kind, "positive_marks": float(q.positive_marks),
             "negative_marks": float(q.negative_marks), "explanation": q.explanation,
             "options": [{"label": o.label, "is_correct": o.is_correct} for o in q.options]}
            for q in s.questions]} for s in exam.sections]}


def get_exam(db, exam_id, lock=False):
    stmt = select(Exam).where(Exam.id == exam_id)
    if lock:
        stmt = stmt.with_for_update()
    exam = db.scalar(stmt)
    if not exam:
        raise HTTPException(404, "Exam not found.")
    return exam


def check_revision(exam, revision):
    if exam.revision != revision:
        raise HTTPException(409, "This exam was changed by another user. Reopen it before saving.")


def apply_content(db, exam, data):
    ids = [s.subject_id for s in data.sections]
    subjects = {s.id: s for s in db.scalars(select(Subject).where(Subject.id.in_(ids)))} if ids else {}
    if len(subjects) != len(ids):
        raise HTTPException(422, "Every section must use an existing subject.")
    exam.title = data.title
    exam.description = data.description
    exam.duration_minutes = data.duration_minutes
    # Only drafts with no attempts reach here. Delete old rows before inserting
    # new rows to avoid collisions on unique section/question positions.
    if exam.id is not None:
        exam.sections.clear()
        db.flush()
    exam.sections = [
        ExamSection(position=i+1, subject_id=section.subject_id, title=subjects[section.subject_id].name, questions=[
            Question(position=j+1, kind=q.kind, prompt=q.prompt, positive_marks=q.positive_marks,
                     negative_marks=q.negative_marks, explanation=q.explanation, options=[
                         QuestionOption(position=k+1, label=o.label, is_correct=o.is_correct)
                         for k, o in enumerate(q.options)])
            for j, q in enumerate(section.questions)])
        for i, section in enumerate(data.sections)
    ]


@router.get("/exams")
def list_exams(db: Session = Depends(get_db)):
    return [summary(db, e) for e in db.scalars(select(Exam).order_by(Exam.id.desc()))]


@router.get("/exams/{exam_id}")
def exam_detail(exam_id: int, db: Session = Depends(get_db)):
    return exam_data(db, get_exam(db, exam_id))


@router.post("/exams", status_code=201, dependencies=write_guard)
def create_exam(data: ExamInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    exam = Exam(code="exam-" + uuid4().hex, published=False, revision=1, created_by_id=user.id)
    apply_content(db, exam, data)
    db.add(exam)
    db.commit()
    return exam_data(db, exam)


@router.put("/exams/{exam_id}", dependencies=write_guard)
def update_exam(exam_id: int, data: ExamUpdate, db: Session = Depends(get_db)):
    exam = get_exam(db, exam_id, lock=True)
    check_revision(exam, data.revision)
    if exam.published or attempt_count(db, exam.id):
        raise HTTPException(409, "Published or attempted exams cannot be edited. Return an unused exam to draft or duplicate it.")
    apply_content(db, exam, data)
    exam.revision += 1
    db.commit()
    return exam_data(db, exam)


@router.post("/exams/{exam_id}/publish", dependencies=write_guard)
def publish_exam(exam_id: int, data: RevisionInput, db: Session = Depends(get_db)):
    exam = get_exam(db, exam_id, lock=True)
    check_revision(exam, data.revision)
    if exam.published:
        return exam_data(db, exam)
    if not exam.sections or any(not s.questions for s in exam.sections):
        raise HTTPException(422, "Add at least one question to every section before publishing.")
    for section in exam.sections:
        for q in section.questions:
            correct = sum(o.is_correct for o in q.options)
            if len(q.options) < 2 or correct == 0 or (q.kind == "single" and correct != 1):
                raise HTTPException(422, "Every question must have valid answer options and a correct answer.")
    exam.published = True
    exam.revision += 1
    db.commit()
    return exam_data(db, exam)


@router.post("/exams/{exam_id}/return-to-draft", dependencies=write_guard)
def return_to_draft(exam_id: int, data: RevisionInput, db: Session = Depends(get_db)):
    exam = get_exam(db, exam_id, lock=True)
    check_revision(exam, data.revision)
    if attempt_count(db, exam.id):
        raise HTTPException(409, "Students have started this exam. Duplicate it to make changes.")
    if exam.published:
        exam.published = False
        exam.revision += 1
        db.commit()
    return exam_data(db, exam)


@router.post("/exams/{exam_id}/duplicate", status_code=201, dependencies=write_guard)
def duplicate_exam(exam_id: int, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    source = get_exam(db, exam_id, lock=True)
    # Reuse content, but never copy attempts/results or published state.
    copied = ExamInput(title=(source.title[:193] + " (copy)"), description=source.description,
                       duration_minutes=source.duration_minutes, sections=[
        SectionInput(subject_id=s.subject_id, questions=[
            QuestionInput(prompt=q.prompt, kind=q.kind, positive_marks=q.positive_marks,
                          negative_marks=q.negative_marks, explanation=q.explanation,
                          options=[OptionInput(label=o.label, is_correct=o.is_correct) for o in q.options])
            for q in s.questions]) for s in source.sections])
    exam = Exam(code="exam-" + uuid4().hex, published=False, revision=1, created_by_id=user.id)
    apply_content(db, exam, copied)
    db.add(exam)
    db.commit()
    return exam_data(db, exam)
