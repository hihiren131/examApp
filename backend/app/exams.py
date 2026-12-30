"""Exam persistence, student-only API and deadline enforcement."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from .main import Base, SessionLocal, User, get_db, require_user, verify_origin
from .database import bounded_int


def now_utc():
    return datetime.now(timezone.utc)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Subject(Base):
    __tablename__ = "subjects"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    name_key: Mapped[str] = mapped_column(String(300), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")


class ExamType(Base):
    """Extensible exam policy catalog."""
    __tablename__ = "exam_types"
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    allows_retakes: Mapped[bool] = mapped_column(Boolean, nullable=False)
    requires_access: Mapped[bool] = mapped_column(Boolean, nullable=False)


class Exam(Base):
    __tablename__ = "exams"
    __table_args__ = (CheckConstraint("duration_minutes > 0", name="exam_positive_duration"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    duration_minutes: Mapped[int] = mapped_column(Integer)
    exam_type_code: Mapped[str] = mapped_column(ForeignKey("exam_types.code"), nullable=False, default="free", server_default="free")
    exam_type: Mapped[ExamType] = relationship()
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    sections: Mapped[list["ExamSection"]] = relationship(order_by="ExamSection.position", cascade="all, delete-orphan")


class ExamSection(Base):
    __tablename__ = "exam_sections"
    __table_args__ = (UniqueConstraint("exam_id", "position"), CheckConstraint("position > 0"))
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    position: Mapped[int] = mapped_column(Integer)
    questions: Mapped[list["Question"]] = relationship(order_by="Question.position", cascade="all, delete-orphan")


class Question(Base):
    __tablename__ = "exam_questions"
    __table_args__ = (
        UniqueConstraint("section_id", "position"),
        CheckConstraint("position > 0"),
        CheckConstraint("kind IN ('single', 'multiple')"),
        CheckConstraint("positive_marks > 0 AND negative_marks >= 0"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("exam_sections.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    prompt: Mapped[str] = mapped_column(Text)
    prompt_gu: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(12))
    positive_marks: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("1"))
    negative_marks: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    explanation: Mapped[str] = mapped_column(Text, default="")
    explanation_gu: Mapped[str | None] = mapped_column(Text)
    options: Mapped[list["QuestionOption"]] = relationship(order_by="QuestionOption.position", cascade="all, delete-orphan")


class QuestionOption(Base):
    __tablename__ = "exam_question_options"
    __table_args__ = (UniqueConstraint("question_id", "position"), CheckConstraint("position > 0"))
    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("exam_questions.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(Text)
    label_gu: Mapped[str | None] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)


class ExamAttempt(Base):
    __tablename__ = "exam_attempts"
    __table_args__ = (
        UniqueConstraint("exam_id", "student_id", "attempt_number", name="unique_exam_attempt_number"),
        Index("one_active_attempt_per_student_exam", "exam_id", "student_id", unique=True,
              postgresql_where=text("status = 'in_progress'"),
              sqlite_where=text("status = 'in_progress'")),
        CheckConstraint("status IN ('in_progress', 'submitted', 'expired')"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="in_progress", index=True)
    language: Mapped[str] = mapped_column(String(2), nullable=False, default="en", server_default="en")
    current_question_id: Mapped[int] = mapped_column(ForeignKey("exam_questions.id"))
    score: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    exam: Mapped[Exam] = relationship()
    responses: Mapped[list["ExamResponse"]] = relationship(cascade="all, delete-orphan")


class ExamResponse(Base):
    __tablename__ = "exam_responses"
    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id"),
        CheckConstraint("outcome IS NULL OR outcome IN ('correct', 'incorrect', 'unattempted')"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("exam_attempts.id"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("exam_questions.id"))
    visited: Mapped[bool] = mapped_column(Boolean, default=False)
    marked_for_review: Mapped[bool] = mapped_column(Boolean, default=False)
    outcome: Mapped[str | None] = mapped_column(String(16))
    awarded_marks: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    selections: Mapped[list["ExamSelection"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class ExamSelection(Base):
    __tablename__ = "exam_response_selections"
    response_id: Mapped[int] = mapped_column(ForeignKey("exam_responses.id"), primary_key=True)
    option_id: Mapped[int] = mapped_column(ForeignKey("exam_question_options.id"), primary_key=True)


def questions(exam):
    return [q for section in exam.sections for q in section.questions]


def selected(response):
    return sorted(s.option_id for s in response.selections)


def answer_key(question):
    return sorted(o.id for o in question.options if o.is_correct)


def finalize(attempt, auto, at):
    """Caller holds attempt row lock; finalization is idempotent."""
    if attempt.status != "in_progress":
        return
    q_by_id = {q.id: q for q in questions(attempt.exam)}
    total = Decimal("0")
    for response in attempt.responses:
        q = q_by_id[response.question_id]
        ids = selected(response)
        if not ids:
            response.outcome, points = "unattempted", Decimal("0")
        elif ids == answer_key(q):
            response.outcome, points = "correct", q.positive_marks
        else:
            response.outcome, points = "incorrect", -q.negative_marks
        response.awarded_marks = points
        total += points
    attempt.score = total
    attempt.status = "expired" if auto else "submitted"
    attempt.submitted_at = utc(attempt.deadline_at) if auto else at


def expire_if_due(attempt):
    at = now_utc()
    if attempt.status == "in_progress" and at >= utc(attempt.deadline_at):
        finalize(attempt, True, at)
        return True
    return False


def expire_due_attempts():
    """Background polling also handles students who close or lose their browser."""
    with SessionLocal() as db:
        due = list(db.scalars(select(ExamAttempt.id).where(
            ExamAttempt.status == "in_progress", ExamAttempt.deadline_at <= now_utc()
        ).order_by(ExamAttempt.deadline_at).limit(100)))
    for attempt_id in due:
        with SessionLocal() as db:
            attempt = db.scalar(select(ExamAttempt).where(ExamAttempt.id == attempt_id).with_for_update())
            if attempt and expire_if_due(attempt):
                db.commit()


async def deadline_worker():
    interval = bounded_int("EXAM_EXPIRY_POLL_SECONDS", 2, 1, 60)
    while True:
        try:
            await asyncio.to_thread(expire_due_attempts)
        except Exception:
            logging.getLogger(__name__).exception("Exam expiry job failed; retrying")
        await asyncio.sleep(interval)


def require_student(user: User = Depends(require_user)):
    if user.role != "student":
        raise HTTPException(403, "Student access required.")
    return user


router = APIRouter(prefix="/student", tags=["Student exams"], dependencies=[Depends(require_student)])


class StartRequest(BaseModel):
    agreed: bool
    language: Literal["en", "gu"] = "en"


class ResponseUpdate(BaseModel):
    question_id: int
    selected_option_ids: list[int] | None = Field(default=None, max_length=100)
    marked_for_review: bool | None = None


def locked_attempt(db, student_id, attempt_id):
    attempt = db.scalar(select(ExamAttempt).where(
        ExamAttempt.id == attempt_id, ExamAttempt.student_id == student_id
    ).with_for_update().execution_options(populate_existing=True))
    if not attempt:
        raise HTTPException(404, "Attempt not found.")
    return attempt


def gujarati_ready(exam):
    return all(q.prompt_gu and all(o.label_gu for o in q.options) for q in questions(exam))


# The bundled expanded sample includes the original seven questions. Keep the
# original identifiers for history without offering two new practice exams.
LEGACY_SAMPLE_CODE = "practice-01"
EXPANDED_SAMPLE_CODE = "practice-02"


def current_sample_code(db):
    return EXPANDED_SAMPLE_CODE if db.scalar(select(Exam.id).where(Exam.code == EXPANDED_SAMPLE_CODE)) is not None else LEGACY_SAMPLE_CODE


def retired_sample(code, current):
    return code == LEGACY_SAMPLE_CODE and current == EXPANDED_SAMPLE_CODE


def sample_display_title(code, title, current):
    if code == current:
        return "Sample test"
    if retired_sample(code, current):
        return "Previous sample test (history)"
    return title


def exam_summary(exam, attempt=None, attempt_count=0, current_sample=None):
    qs = questions(exam)
    retired = retired_sample(exam.code, current_sample)
    return {
        "id": exam.id, "title": sample_display_title(exam.code, exam.title, current_sample), "description": exam.description,
        "is_sample": exam.code == current_sample, "sample_retired": retired,
        "exam_type": exam.exam_type_code, "exam_type_name": exam.exam_type.name,
        "allows_retakes": exam.exam_type.allows_retakes and not retired,
        "requires_access": exam.exam_type.requires_access,
        "attempt_count": attempt_count,
        "duration_minutes": exam.duration_minutes, "question_count": len(qs),
        "maximum_marks": float(sum(q.positive_marks for q in qs)),
        "sections": [{"id": s.id, "title": s.title, "question_count": len(s.questions)} for s in exam.sections],
        "attempt_id": attempt.id if attempt else None,
        "status": attempt.status if attempt else "available",
        "available_languages": ["en", "gu"] if gujarati_ready(exam) else ["en"],
        "language": attempt.language if attempt else None,
    }


def attempt_state(attempt, db):
    finished = attempt.status != "in_progress"
    language = attempt.language
    def localized(english, gujarati):
        return gujarati or english if language == "gu" else english
    response_by_id = {r.question_id: r for r in attempt.responses}
    sections = []
    for section in attempt.exam.sections:
        rows = []
        for q in section.questions:
            r = response_by_id[q.id]
            row = {
                "id": q.id, "prompt": localized(q.prompt, q.prompt_gu), "kind": q.kind,
                "positive_marks": float(q.positive_marks), "negative_marks": float(q.negative_marks),
                "options": [{"id": o.id, "label": localized(o.label, o.label_gu)} for o in q.options],
                "selected_option_ids": selected(r), "visited": r.visited, "marked_for_review": r.marked_for_review,
            }
            if finished:
                row.update(correct_option_ids=answer_key(q), explanation=localized(q.explanation, q.explanation_gu),
                           outcome=r.outcome, awarded_marks=float(r.awarded_marks))
            rows.append(row)
        sections.append({"id": section.id, "title": section.title, "questions": rows})
    current_sample = current_sample_code(db) if attempt.exam.code == LEGACY_SAMPLE_CODE else EXPANDED_SAMPLE_CODE
    payload = {
        "id": attempt.id, "exam_id": attempt.exam_id, "title": sample_display_title(attempt.exam.code, attempt.exam.title, current_sample),
        "attempt_number": attempt.attempt_number,
        "exam_type": attempt.exam.exam_type_code,
        "allows_retakes": attempt.exam.exam_type.allows_retakes and not retired_sample(attempt.exam.code, current_sample),
        "language": language,
        "status": attempt.status, "started_at": utc(attempt.started_at),
        "deadline_at": utc(attempt.deadline_at), "server_now": now_utc(),
        "submitted_at": utc(attempt.submitted_at) if attempt.submitted_at else None,
        "current_question_id": attempt.current_question_id, "sections": sections,
        "maximum_marks": float(sum(q.positive_marks for q in questions(attempt.exam))),
    }
    if finished:
        counts = {k: sum(r.outcome == k for r in attempt.responses) for k in ("correct", "incorrect", "unattempted")}
        answered = counts["correct"] + counts["incorrect"]
        # Rank uses competition ranking (ties share a rank); results include only finalized attempts.
        comparisons = (ExamAttempt.exam_id == attempt.exam_id, ExamAttempt.status.in_(["submitted", "expired"]))
        total = db.scalar(select(func.count()).select_from(ExamAttempt).where(*comparisons))
        higher = db.scalar(select(func.count()).select_from(ExamAttempt).where(*comparisons, ExamAttempt.score > attempt.score))
        lower = db.scalar(select(func.count()).select_from(ExamAttempt).where(*comparisons, ExamAttempt.score < attempt.score))
        payload.update(score=float(attempt.score), **counts,
                       accuracy=round(100 * counts["correct"] / answered, 2) if answered else 0,
                       rank=higher + 1, participants=total, percentile=round(100 * lower / total, 2) if total else 0)
    return payload


def purchased_exam_access(db: Session, student_id: int, exam_id: int) -> bool:
    """Only a paid course enrollment with this exam grants premium exam access."""
    from .catalogue import Course, CourseExam, Enrollment
    return db.scalar(
        select(Enrollment.student_id)
        .join(Course, Course.id == Enrollment.course_id)
        .join(CourseExam, CourseExam.course_id == Course.id)
        .where(Enrollment.student_id == student_id, CourseExam.exam_id == exam_id,
               Course.access_type == "paid")
        .limit(1)
    ) is not None


@router.get("/exams")
def list_exams(student: User = Depends(require_student), db: Session = Depends(get_db)):
    result = []
    current = current_sample_code(db)
    for exam in db.scalars(select(Exam).where(Exam.published.is_(True)).order_by(Exam.id)).all():
        attempts = list(db.scalars(select(ExamAttempt).where(
            ExamAttempt.exam_id == exam.id, ExamAttempt.student_id == student.id
        ).order_by(ExamAttempt.attempt_number.desc()).with_for_update()))
        latest = attempts[0] if attempts else None
        if latest and expire_if_due(latest):
            db.commit()
        if retired_sample(exam.code, current) and not attempts:
            continue
        summary = exam_summary(exam, latest, len(attempts), current)
        summary["access_granted"] = not exam.exam_type.requires_access or purchased_exam_access(db, student.id, exam.id)
        result.append(summary)
    return sorted(result, key=lambda e: e["sample_retired"])


@router.get("/exams/{exam_id}/attempts")
def exam_attempt_history(exam_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    exam = db.scalar(select(Exam).where(Exam.id == exam_id, Exam.published.is_(True)))
    if not exam:
        raise HTTPException(404, "Exam not found.")
    history = list(db.scalars(select(ExamAttempt).where(
        ExamAttempt.exam_id == exam_id, ExamAttempt.student_id == student.id
    ).order_by(ExamAttempt.attempt_number.desc()).with_for_update()))
    for attempt in history:
        if expire_if_due(attempt):
            db.commit()
    return [{"id": a.id, "attempt_number": a.attempt_number, "status": a.status,
             "score": float(a.score) if a.score is not None else None,
             "started_at": utc(a.started_at), "submitted_at": utc(a.submitted_at) if a.submitted_at else None,
             "language": a.language} for a in history]


@router.post("/exams/{exam_id}/start", dependencies=[Depends(verify_origin)])
def start_exam(exam_id: int, data: StartRequest, student: User = Depends(require_student), db: Session = Depends(get_db)):
    if not data.agreed:
        raise HTTPException(422, "Accept the instructions before starting.")
    # A student row lock serializes starts across browser tabs and processes.
    db.execute(select(User.id).where(User.id == student.id).with_for_update()).scalar_one()
    exam = db.scalar(select(Exam).where(Exam.id == exam_id, Exam.published.is_(True)).with_for_update(read=True))
    if not exam:
        raise HTTPException(404, "Exam not available.")
    previous = db.scalar(select(ExamAttempt).where(
        ExamAttempt.exam_id == exam_id, ExamAttempt.student_id == student.id
    ).order_by(ExamAttempt.attempt_number.desc()).with_for_update())
    if previous:
        if expire_if_due(previous):
            db.commit()
        if previous.status == "in_progress":
            return attempt_state(previous, db)
    if exam.code == LEGACY_SAMPLE_CODE and retired_sample(exam.code, current_sample_code(db)):
        raise HTTPException(409, "This sample has been replaced. Try the current sample test instead.")
    if exam.exam_type.requires_access and not purchased_exam_access(db, student.id, exam.id):
        raise HTTPException(403, "Purchase an exam set containing this exam to gain access.")
    if previous and not exam.exam_type.allows_retakes:
        raise HTTPException(409, "This exam allows only one attempt.")
    qs = questions(exam)
    if data.language == "gu" and not gujarati_ready(exam):
        raise HTTPException(409, "Gujarati translation is not available for this exam.")
    if not qs or any(len(q.options) < 2 or not answer_key(q) or
                     (q.kind == "single" and len(answer_key(q)) != 1) for q in qs):
        raise HTTPException(409, "Exam is not ready.")
    at = now_utc()
    attempt = ExamAttempt(exam_id=exam.id, student_id=student.id,
                          attempt_number=previous.attempt_number + 1 if previous else 1,
                          started_at=at, deadline_at=at + timedelta(minutes=exam.duration_minutes),
                          status="in_progress", language=data.language, current_question_id=qs[0].id)
    attempt.responses = [ExamResponse(question_id=q.id, visited=(q.id == qs[0].id), marked_for_review=False) for q in qs]
    db.add(attempt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(ExamAttempt).where(
            ExamAttempt.exam_id == exam_id, ExamAttempt.student_id == student.id,
            ExamAttempt.status == "in_progress").order_by(ExamAttempt.attempt_number.desc()))
        if existing:
            return attempt_state(existing, db)
        raise
    return attempt_state(attempt, db)


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    attempt = locked_attempt(db, student.id, attempt_id)
    if expire_if_due(attempt):
        db.commit()
    return attempt_state(attempt, db)


@router.post("/attempts/{attempt_id}/response", dependencies=[Depends(verify_origin)])
def update_response(attempt_id: int, update: ResponseUpdate, student: User = Depends(require_student), db: Session = Depends(get_db)):
    attempt = locked_attempt(db, student.id, attempt_id)
    if expire_if_due(attempt):
        db.commit()
    if attempt.status != "in_progress":
        return attempt_state(attempt, db)
    q = next((q for q in questions(attempt.exam) if q.id == update.question_id), None)
    if not q:
        raise HTTPException(404, "Question not in this exam.")
    response = next(r for r in attempt.responses if r.question_id == q.id)
    if update.selected_option_ids is not None:
        ids = update.selected_option_ids
        allowed = {o.id for o in q.options}
        if len(ids) != len(set(ids)) or not set(ids) <= allowed or (q.kind == "single" and len(ids) > 1):
            raise HTTPException(422, "Invalid answer choices for this question.")
        # Keep unchanged selections to avoid duplicate primary-key inserts.
        response.selections[:] = [s for s in response.selections if s.option_id in ids]
        existing = set(selected(response))
        response.selections.extend(ExamSelection(option_id=o) for o in ids if o not in existing)
    if update.marked_for_review is not None:
        response.marked_for_review = update.marked_for_review
    response.visited = True
    attempt.current_question_id = q.id
    db.commit()
    return attempt_state(attempt, db)


@router.post("/attempts/{attempt_id}/submit", dependencies=[Depends(verify_origin)])
def submit_exam(attempt_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    attempt = locked_attempt(db, student.id, attempt_id)
    if not expire_if_due(attempt):
        finalize(attempt, False, now_utc())
    db.commit()
    return attempt_state(attempt, db)
