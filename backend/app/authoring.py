"""Subject catalogue and staff-only exam authoring."""
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .main import User, get_db, require_user, verify_origin
from .audit_trail import record_activity, renamed
from .exams import Subject, Exam, ExamType, ExamSection, Question, QuestionOption, ExamAttempt, LEGACY_SAMPLE_CODE, EXPANDED_SAMPLE_CODE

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
    label_gu: str | None = Field(default=None, max_length=2000)
    is_correct: bool = False


class QuestionInput(StrictInput):
    prompt: str = Field(min_length=1, max_length=10000)
    prompt_gu: str | None = Field(default=None, max_length=10000)
    kind: Literal["single", "multiple"]
    positive_marks: Decimal = Field(gt=0, le=100000, max_digits=8, decimal_places=2)
    negative_marks: Decimal = Field(ge=0, le=100000, max_digits=8, decimal_places=2)
    explanation: str = Field(default="", max_length=10000)
    explanation_gu: str | None = Field(default=None, max_length=10000)
    options: list[OptionInput] = Field(min_length=2, max_length=20)

    @model_validator(mode="after")
    def valid_choices(self):
        correct = sum(o.is_correct for o in self.options)
        if correct == 0 or (self.kind == "single" and correct != 1):
            raise ValueError("Single-select requires exactly one correct option; multi-select requires at least one.")
        if len({name_key(o.label) for o in self.options}) != len(self.options):
            raise ValueError("Answer options must be distinct.")
        if self.prompt_gu or self.explanation_gu or any(o.label_gu for o in self.options):
            if not self.prompt_gu or any(not o.label_gu for o in self.options):
                raise ValueError("Gujarati translations require a question and every answer option.")
            if len({name_key(o.label_gu) for o in self.options}) != len(self.options):
                raise ValueError("Gujarati answer options must be distinct.")
        return self


class SectionInput(StrictInput):
    subject_id: int = Field(gt=0)
    questions: list[QuestionInput] = Field(default_factory=list, max_length=500)


class ExamInput(StrictInput):
    exam_type_code: str = Field(default="free", min_length=1, max_length=32)
    category_id: int | None = Field(default=None, gt=0)
    set_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=3000)
    duration_minutes: int = Field(ge=1, le=1440)
    sections: list[SectionInput] = Field(default_factory=list, max_length=100)
    # Editor-reported workflow metadata, not proof of file provenance.
    excel_imported: bool = False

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


def save_subject(db, subject, data, user, action):
    old_name = subject.name if action == "edit" else None
    subject.name = " ".join(data.name.split())
    subject.name_key = name_key(data.name)
    subject.description = data.description
    try:
        db.flush()
        record_activity(db, user, action, "subject", subject.id,
                        f'{"Created" if action == "create" else "Edited"} subject {renamed(old_name, subject.name)}.')
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A subject with this name already exists.")
    return subject_data(subject)


@router.get("/subjects")
def list_subjects(db: Session = Depends(get_db)):
    return [subject_data(s) for s in db.scalars(select(Subject).order_by(Subject.id))]


@router.post("/subjects", status_code=201, dependencies=write_guard)
def create_subject(data: SubjectInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    subject = Subject(code="subject-" + uuid4().hex)
    db.add(subject)
    return save_subject(db, subject, data, user, "create")


@router.put("/subjects/{subject_id}", dependencies=write_guard)
def update_subject(subject_id: int, data: SubjectInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    subject = db.scalar(select(Subject).where(Subject.id == subject_id).with_for_update())
    if subject is None:
        raise HTTPException(404, "Subject not found.")
    return save_subject(db, subject, data, user, "edit")


def commit_deletion(db):
    """Commit guarded deletes, including FK races, without exposing database errors."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Related records prevent deletion. Refresh and try again. / સંબંધિત રેકોર્ડ હોવાથી કાઢી શકાતું નથી.")


@router.delete("/subjects/{subject_id}", status_code=204, dependencies=write_guard)
def delete_subject(subject_id: int, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    subject = db.scalar(select(Subject).where(Subject.id == subject_id).with_for_update())
    if subject is None:
        raise HTTPException(404, "Subject not found. / વિષય મળ્યો નથી.")
    if db.scalar(select(ExamSection.id).where(ExamSection.subject_id == subject_id).limit(1)) is not None:
        raise HTTPException(409, "This subject is used by an exam and cannot be deleted. / આ વિષય પરીક્ષામાં વપરાય છે.")
    record_activity(db, user, "delete", "subject", subject.id, f'Deleted subject "{subject.name}".')
    db.delete(subject)
    commit_deletion(db)


def attempt_count(db, exam_id):
    return db.scalar(select(func.count()).select_from(ExamAttempt).where(ExamAttempt.exam_id == exam_id))


@router.get("/exam-setup")
def exam_setup(user: User = Depends(require_staff), db: Session = Depends(get_db)):
    from .catalogue import categories, course_rows, exam_rows
    # Both staff roles manage shared draft exam sets.
    return {"categories": categories(db, False),
            "sets": [c for c in course_rows(db, exam_rows(db, False), False) if not c["published"]]}


@router.get("/exam-types")
def list_exam_types(db: Session = Depends(get_db)):
    return [{"code": t.code, "name": t.name, "allows_retakes": t.allows_retakes,
             "requires_access": t.requires_access} for t in db.scalars(select(ExamType).order_by(ExamType.name))]


def summary(db, exam):
    from .catalogue import ExamCategoryLink, ExamCategory, Course, CourseExam
    questions = [q for s in exam.sections for q in s.questions]
    category = db.scalar(select(ExamCategory).join(ExamCategoryLink).where(ExamCategoryLink.exam_id == exam.id))
    sets = [{"id": c.id, "title": c.title, "published": c.published}
            for c in db.scalars(select(Course).join(CourseExam).where(CourseExam.exam_id == exam.id).order_by(Course.id))]
    return {
        "id": exam.id, "title": exam.title, "description": exam.description, "duration_minutes": exam.duration_minutes,
        "exam_type_code": exam.exam_type_code, "exam_type_name": exam.exam_type.name,
        "category_id": category.id if category else None, "category_name": category.name if category else None, "sets": sets,
        "published": exam.published, "revision": exam.revision, "question_count": len(questions),
        "section_count": len(exam.sections), "maximum_marks": float(sum(q.positive_marks for q in questions)),
        "attempt_count": attempt_count(db, exam.id),
    }


def exam_data(db, exam):
    return {**summary(db, exam), "sections": [
        {"subject_id": s.subject_id, "title": s.title, "questions": [
            {"prompt": q.prompt, "prompt_gu": q.prompt_gu, "kind": q.kind, "positive_marks": float(q.positive_marks),
             "negative_marks": float(q.negative_marks), "explanation": q.explanation,
             "explanation_gu": q.explanation_gu,
             "options": [{"label": o.label, "label_gu": o.label_gu, "is_correct": o.is_correct} for o in q.options]}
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
    if db.get(ExamType, data.exam_type_code) is None:
        raise HTTPException(422, "Choose an existing exam type.")
    exam.exam_type_code = data.exam_type_code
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
            Question(position=j+1, kind=q.kind, prompt=q.prompt, prompt_gu=q.prompt_gu, positive_marks=q.positive_marks,
                     negative_marks=q.negative_marks, explanation=q.explanation, explanation_gu=q.explanation_gu, options=[
                         QuestionOption(position=k+1, label=o.label, label_gu=o.label_gu, is_correct=o.is_correct)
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
    from .catalogue import Course, CourseExam, active_category, assign_exam_category
    if data.category_id is None:
        raise HTTPException(422, "Choose an exam category.")
    active_category(db, data.category_id)
    target = None
    if data.set_id is not None:
        target = db.scalar(select(Course).where(Course.id == data.set_id).with_for_update())
        if not target or target.published or target.category_id != data.category_id:
            raise HTTPException(422, "Choose a draft exam set in the selected category.")
        exam_type = db.get(ExamType, data.exam_type_code)
        if target.access_type == "free" and exam_type and exam_type.requires_access:
            raise HTTPException(422, "Free exam sets cannot include paid exams.")
        if db.scalar(select(func.count()).select_from(CourseExam).where(CourseExam.course_id == target.id)) >= 100:
            raise HTTPException(422, "An exam set may contain at most 100 exams.")
    exam = Exam(code="exam-" + uuid4().hex, published=False, revision=1, created_by_id=user.id)
    apply_content(db, exam, data)
    db.add(exam)
    db.flush()
    assign_exam_category(db, exam.id, data.category_id)
    if target:
        position = db.scalar(select(func.coalesce(func.max(CourseExam.position), 0)).where(CourseExam.course_id == target.id)) + 1
        db.add(CourseExam(course_id=target.id, exam_id=exam.id, position=position))
        target.revision += 1
        record_activity(db, user, "edit", "exam_set", target.id,
                        f'Added exam "{exam.title}" to draft exam set "{target.title}".')
    record_activity(db, user, "create", "exam", exam.id,
                    f'Created draft exam "{exam.title}"; category #{data.category_id}; '
                    f'{len(data.sections)} sections, {sum(len(s.questions) for s in data.sections)} questions.'
                    + (" Excel import used in editor." if data.excel_imported else ""))
    db.commit()
    return exam_data(db, exam)


@router.put("/exams/{exam_id}", dependencies=write_guard)
def update_exam(exam_id: int, data: ExamUpdate, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    exam = get_exam(db, exam_id, lock=True)
    check_revision(exam, data.revision)
    if exam.published or attempt_count(db, exam.id):
        raise HTTPException(409, "Published or attempted exams cannot be edited. Return an unused exam to draft or duplicate it.")
    from .catalogue import assign_exam_category, ExamCategoryLink, Course, CourseExam
    if data.set_id is not None:
        raise HTTPException(422, "Manage membership of existing exams in Exam sets.")
    current = db.get(ExamCategoryLink, exam.id)
    category_id = data.category_id if data.category_id is not None else (current.category_id if current else None)
    if category_id is None:
        raise HTTPException(422, "Choose an exam category.")
    assign_exam_category(db, exam.id, category_id)
    kind = db.get(ExamType, data.exam_type_code)
    if kind and kind.requires_access and db.scalar(select(Course.id).join(CourseExam).where(CourseExam.exam_id == exam.id, Course.access_type == "free").limit(1)):
        raise HTTPException(409, "Remove this exam from free sets before changing it to paid.")
    old_title = exam.title
    apply_content(db, exam, data)
    exam.revision += 1
    record_activity(db, user, "edit", "exam", exam.id,
                    f'Edited exam {renamed(old_title, exam.title)}; category #{category_id}; '
                    f'{len(data.sections)} sections, {sum(len(s.questions) for s in data.sections)} questions; revision {exam.revision}.'
                    + (" Excel import used in editor." if data.excel_imported else ""))
    db.commit()
    return exam_data(db, exam)


@router.delete("/exams/{exam_id}", status_code=204, dependencies=write_guard)
def delete_exam(exam_id: int, revision: int = Query(ge=1), user: User = Depends(require_staff), db: Session = Depends(get_db)):
    from .catalogue import CourseExam, ExamCategoryLink
    exam = get_exam(db, exam_id, lock=True)
    if exam.revision != revision:
        raise HTTPException(409, "Exam was updated. Refresh before deleting. / પરીક્ષા બદલાઈ છે. ફરીથી લોડ કરો.")
    if exam.code in (LEGACY_SAMPLE_CODE, EXPANDED_SAMPLE_CODE):
        raise HTTPException(409, "Built-in sample exams cannot be deleted. / મૂળભૂત નમૂનાની પરીક્ષા કાઢી શકાતી નથી.")
    if attempt_count(db, exam.id):
        raise HTTPException(409, "This exam has student attempts and cannot be deleted. / આ પરીક્ષાના વિદ્યાર્થી પ્રયાસો છે.")
    if db.scalar(select(CourseExam.course_id).where(CourseExam.exam_id == exam.id).limit(1)) is not None:
        raise HTTPException(409, "Remove this exam from its exam sets before deleting it. / પહેલાં પરીક્ષાને પરીક્ષા સેટમાંથી દૂર કરો.")
    link = db.get(ExamCategoryLink, exam.id)
    if link is not None:
        db.delete(link)
    record_activity(db, user, "delete", "exam", exam.id, f'Deleted exam "{exam.title}" and its owned questions (revision {exam.revision}).')
    db.delete(exam)  # ORM deletes only this exam's owned sections, questions and options.
    commit_deletion(db)


@router.post("/exams/{exam_id}/publish", dependencies=write_guard)
def publish_exam(exam_id: int, data: RevisionInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    exam = get_exam(db, exam_id, lock=True)
    check_revision(exam, data.revision)
    if exam.published:
        return exam_data(db, exam)
    from .catalogue import ExamCategoryLink, active_category
    category = db.get(ExamCategoryLink, exam.id)
    if category is None:
        raise HTTPException(422, "Choose an exam category before publishing.")
    active_category(db, category.category_id)
    if not exam.sections or any(not s.questions for s in exam.sections):
        raise HTTPException(422, "Add at least one question to every section before publishing.")
    for section in exam.sections:
        for q in section.questions:
            correct = sum(o.is_correct for o in q.options)
            if len(q.options) < 2 or correct == 0 or (q.kind == "single" and correct != 1):
                raise HTTPException(422, "Every question must have valid answer options and a correct answer.")
    exam.published = True
    exam.revision += 1
    record_activity(db, user, "publish", "exam", exam.id, f'Published exam "{exam.title}"; revision {exam.revision}.')
    db.commit()
    return exam_data(db, exam)


@router.post("/exams/{exam_id}/return-to-draft", dependencies=write_guard)
def return_to_draft(exam_id: int, data: RevisionInput, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    exam = get_exam(db, exam_id, lock=True)
    check_revision(exam, data.revision)
    if attempt_count(db, exam.id):
        raise HTTPException(409, "Students have started this exam. Duplicate it to make changes.")
    from .catalogue import Course, CourseExam
    if db.scalar(select(Course.id).join(CourseExam, CourseExam.course_id == Course.id)
                 .where(CourseExam.exam_id == exam.id, Course.published.is_(True)).limit(1)) is not None:
        raise HTTPException(409, "This exam belongs to a published course. Duplicate it to make changes.")
    if exam.published:
        exam.published = False
        exam.revision += 1
        record_activity(db, user, "unpublish", "exam", exam.id, f'Returned exam "{exam.title}" to draft; revision {exam.revision}.')
        db.commit()
    return exam_data(db, exam)


@router.post("/exams/{exam_id}/duplicate", status_code=201, dependencies=write_guard)
def duplicate_exam(exam_id: int, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    source = get_exam(db, exam_id, lock=True)
    # Reuse content, but never copy attempts/results or published state.
    copied = ExamInput(title=(source.title[:193] + " (copy)"), description=source.description,
                       exam_type_code=source.exam_type_code,
                       duration_minutes=source.duration_minutes, sections=[
        SectionInput(subject_id=s.subject_id, questions=[
            QuestionInput(prompt=q.prompt, prompt_gu=q.prompt_gu, kind=q.kind, positive_marks=q.positive_marks,
                          negative_marks=q.negative_marks, explanation=q.explanation, explanation_gu=q.explanation_gu,
                          options=[OptionInput(label=o.label, label_gu=o.label_gu, is_correct=o.is_correct) for o in q.options])
            for q in s.questions]) for s in source.sections])
    exam = Exam(code="exam-" + uuid4().hex, published=False, revision=1, created_by_id=user.id)
    apply_content(db, exam, copied)
    db.add(exam)
    db.flush()
    from .catalogue import ExamCategoryLink, ExamCategory
    link = db.get(ExamCategoryLink, source.id)
    if link and db.get(ExamCategory, link.category_id).active:
        db.add(ExamCategoryLink(exam_id=exam.id, category_id=link.category_id))
    record_activity(db, user, "create", "exam", exam.id,
                    f'Duplicated exam "{source.title}" (#{source.id}) as draft "{exam.title}".')
    db.commit()
    return exam_data(db, exam)
