"""Bounded, staff-only XLSX preview/import and question export (no stored files)."""
from collections import OrderedDict
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import PurePosixPath
import re
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from fastapi import Depends, HTTPException, Query, Request, Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .authoring import QuestionInput, SectionInput, get_exam, name_key, router, write_guard
from .exams import Subject
from .main import get_db

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 32 * 1024 * 1024
MAX_QUESTIONS = 500
MAX_SECTIONS = 100
LETTERS = "ABCDEFGHIJKLMNOPQRST"
OPTIONS = [f"Option {letter}" for letter in LETTERS]
EN_REQUIRED = ["#", "Subject", "Question", *OPTIONS[:4], "Correct Answers"]
EN_OPTIONAL = ["Question Type", "Positive Marks", "Negative Marks", "Explanation"]
GU_REQUIRED = ["#", "Question", *OPTIONS[:4]]
GU_OPTIONAL = ["Explanation"]


class Issues:
    def __init__(self):
        self.errors = []

    def add(self, sheet, row, column, message):
        if len(self.errors) < 100:
            self.errors.append({"msg": f"{sheet}, row {row}, {column}: {message}",
                                "sheet": sheet, "row": row, "column": column})

    def check(self):
        if self.errors:
            raise HTTPException(422, self.errors)


async def read_upload(request: Request):
    """Cap bytes before buffering even when Content-Length is absent."""
    if request.headers.get("content-type", "").split(";")[0].lower() not in (MEDIA_TYPE, "application/octet-stream"):
        raise HTTPException(415, "Upload an .xlsx workbook.")
    length = request.headers.get("content-length")
    if length and (not length.isdecimal() or int(length) > MAX_BYTES):
        raise HTTPException(413, "Excel workbook must be 5 MiB or smaller.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Excel workbook must be 5 MiB or smaller.")
        data.extend(chunk)
    return bytes(data)


def open_safe_workbook(data):
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413 if data else 422, "Choose a nonempty .xlsx workbook (maximum 5 MiB).")
    try:
        with ZipFile(BytesIO(data)) as z:
            entries = z.infolist()
            names = [entry.filename for entry in entries]
            if (len(entries) > 150 or len(set(names)) != len(names)
                    or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES):
                raise HTTPException(422, "Workbook is too complex or too large when unpacked.")
            for entry in entries:
                path = PurePosixPath(entry.filename.lower())
                if (path.is_absolute() or ".." in path.parts or entry.flag_bits & 1
                        or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                        or str(path).startswith(("xl/externallinks/", "xl/embeddings/", "xl/activex/"))
                        or "vbaproject" in str(path)):
                    raise HTTPException(422, "Only plain, unencrypted Excel workbooks without macros, embedded objects or external links are supported.")
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise HTTPException(422, "Use a valid .xlsx workbook, not a renamed file.")
        # Read-only streaming, no formulas evaluated, no external workbook links.
        return load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    except HTTPException:
        raise
    except Exception as exc:
        # The parser may raise XML, ZIP or OOXML parsing errors. Do not expose
        # arbitrary worksheet text or filesystem details as error messages.
        raise HTTPException(422, "Cannot read this .xlsx workbook. Download the sample format and try again.") from exc


def cell_text(cell, issues, sheet, row, column):
    if cell.value is None:
        return ""
    if cell.data_type in ("f", "e", "b") or not isinstance(cell.value, (str, int, float)):
        issues.add(sheet, row, column, "Use plain text or a number, not a formula, error, boolean or date.")
        return ""
    value = str(cell.value).strip()
    if "\x00" in value:
        issues.add(sheet, row, column, "Invalid character in cell.")
    return value


def read_sheet(ws, english, issues):
    """Return (option headers, ID -> (Excel row, values)), preserving row order."""
    required = EN_REQUIRED if english else GU_REQUIRED
    optional = EN_OPTIONAL if english else GU_OPTIONAL
    allowed = {name_key(h): h for h in [*required, *optional, *OPTIONS]}
    if (ws.max_row or 0) > MAX_QUESTIONS + 1 or (ws.max_column or 0) > len(allowed):
        issues.add(ws.title, 1, "Worksheet", "Too many rows or columns; use the sample layout (500 question rows maximum).")
        return [], {}
    # Don't trust the dimension reported by third-party XLSX writers.
    ws.reset_dimensions()
    rows = ws.iter_rows()
    header_row = next(rows, ())
    headers = []
    for i, cell in enumerate(header_row, 1):
        column = get_column_letter(i)
        text = cell_text(cell, issues, ws.title, 1, column)
        header = allowed.get(name_key(text))
        if not header:
            issues.add(ws.title, 1, column, "Unknown or blank header. Use the sample column names.")
        elif header in headers:
            issues.add(ws.title, 1, header, "Duplicate column.")
        headers.append(header)
    for h in required:
        if h not in headers:
            issues.add(ws.title, 1, h, "Required column is missing.")
    option_headers = [h for h in OPTIONS if h in headers]
    if option_headers != OPTIONS[:len(option_headers)]:
        issues.add(ws.title, 1, "Options", "Option columns must be consecutive from A.")
    if any(h not in headers for h in required) or any(h is None for h in headers) or len(set(headers)) != len(headers):
        return option_headers, {}
    result = {}
    for row_num, row in enumerate(rows, 2):
        if row_num > MAX_QUESTIONS + 1:
            issues.add(ws.title, row_num, "Worksheet", "At most 500 question rows are supported.")
            break
        if any(c.value is not None for c in row[len(headers):]):
            issues.add(ws.title, row_num, "Worksheet", "Unexpected data beyond the header columns.")
        values = {header: cell_text(cell, issues, ws.title, row_num, header)
                  for header, cell in zip(headers, row)}
        if not any(values.values()):
            continue
        raw_id = values.get("#", "")
        if not re.fullmatch(r"[0-9]{1,9}", raw_id) or int(raw_id) < 1:
            issues.add(ws.title, row_num, "#", "Enter a unique positive whole-number question ID (up to 9 digits).")
            continue
        question_id = int(raw_id)
        if question_id in result:
            issues.add(ws.title, row_num, "#", f"Duplicate question ID; first used on row {result[question_id][0]}.")
            continue
        result[question_id] = (row_num, values)
    return option_headers, result


def marks(value, default, positive, issues, row, column):
    try:
        number = Decimal(value) if value else default
        if (not number.is_finite() or number < 0 or (positive and number == 0)
                or number > 100000 or number != number.quantize(Decimal("0.01"))):
            raise ValueError
        return number
    except (InvalidOperation, ValueError):
        issues.add("English", row, column, "Use a valid " + ("positive" if positive else "nonnegative") + " number up to 100000 with at most 2 decimal places.")
        return default


def check_text(value, required, max_length, issues, sheet, row, column):
    if required and not value:
        issues.add(sheet, row, column, "Required value is missing.")
    elif len(value) > max_length:
        issues.add(sheet, row, column, f"Text exceeds {max_length} characters.")


def parse_questions(data, subjects, default_positive=Decimal("1"), default_negative=Decimal("0.25")):
    issues = Issues()
    book = open_safe_workbook(data)
    try:
        if set(book.sheetnames) != {"English", "Gujarati"}:
            raise HTTPException(422, "Workbook must have exactly two worksheets named English and Gujarati.")
        en_options, english = read_sheet(book["English"], True, issues)
        gu_options, gujarati = read_sheet(book["Gujarati"], False, issues)
        if en_options != gu_options:
            issues.add("Gujarati", 1, "Options", "Option headers must match the English worksheet.")
        if not english:
            issues.add("English", 2, "#", "Add at least one question.")
        if gujarati:
            for identifier, (row, _) in gujarati.items():
                if identifier not in english:
                    issues.add("Gujarati", row, "#", f"Question ID {identifier} has no matching English row.")
            for identifier, (row, _) in english.items():
                if identifier not in gujarati:
                    issues.add("English", row, "#", f"Question ID {identifier} is missing from Gujarati. Add a row with this ID or leave the whole Gujarati sheet empty for English-only import.")
        issues.check()
        names = {name_key(s.name): s.id for s in subjects}
        sections = OrderedDict()
        translated = 0
        for identifier, (row, values) in english.items():
            before = len(issues.errors)
            subject_id = names.get(name_key(values.get("Subject", "")))
            if subject_id is None:
                issues.add("English", row, "Subject", "Use the name of an existing subject from Subjects.")
            prompt, explanation = values.get("Question", ""), values.get("Explanation", "")
            check_text(prompt, True, 10000, issues, "English", row, "Question")
            check_text(explanation, False, 10000, issues, "English", row, "Explanation")
            labels = [values.get(h, "") for h in en_options]
            num_options = max((i+1 for i, value in enumerate(labels) if value), default=0)
            if num_options < 2:
                issues.add("English", row, "Options", "At least two options (A and B) are required.")
            labels = labels[:num_options]
            for h, label in zip(en_options, labels):
                check_text(label, True, 2000, issues, "English", row, h)
            if len({name_key(label) for label in labels}) != len(labels):
                issues.add("English", row, "Options", "Answer options must be distinct.")
            answers = [a.strip().upper() for a in values.get("Correct Answers", "").split(",")]
            valid_letters = set(LETTERS[:num_options])
            if not answers or any(a not in valid_letters for a in answers) or len(set(answers)) != len(answers):
                issues.add("English", row, "Correct Answers", "Enter one or more distinct existing option letters, separated by commas (e.g. A,C).")
            raw_kind = values.get("Question Type", "").lower()
            kind = raw_kind or ("single" if len(answers) == 1 else "multiple")
            if kind not in ("single", "multiple"):
                issues.add("English", row, "Question Type", "Use single or multiple, or leave blank to infer from the answer key.")
            elif kind == "single" and len(answers) != 1:
                issues.add("English", row, "Question Type", "Single-select questions need exactly one correct answer.")
            positive = marks(values.get("Positive Marks", ""), default_positive, True, issues, row, "Positive Marks")
            negative = marks(values.get("Negative Marks", ""), default_negative, False, issues, row, "Negative Marks")
            gu_row, gu = gujarati.get(identifier, (row, {}))
            prompt_gu, explanation_gu = gu.get("Question", ""), gu.get("Explanation", "")
            gu_labels = [gu.get(h, "") for h in gu_options]
            has_gu = bool(prompt_gu or explanation_gu or any(gu_labels))
            if has_gu:
                check_text(prompt_gu, True, 10000, issues, "Gujarati", gu_row, "Question")
                check_text(explanation_gu, False, 10000, issues, "Gujarati", gu_row, "Explanation")
                for h, label in zip(gu_options[:num_options], gu_labels[:num_options]):
                    check_text(label, True, 2000, issues, "Gujarati", gu_row, h)
                for h, label in zip(gu_options[num_options:], gu_labels[num_options:]):
                    if label:
                        issues.add("Gujarati", gu_row, h, "No corresponding English option.")
                if len({name_key(label) for label in gu_labels[:num_options]}) != num_options:
                    issues.add("Gujarati", gu_row, "Options", "Gujarati options must be distinct.")
            if len(issues.errors) != before or len(issues.errors) >= 100:
                continue
            try:
                question = QuestionInput(prompt=prompt, prompt_gu=prompt_gu or None,
                    kind=kind, positive_marks=positive, negative_marks=negative,
                    explanation=explanation, explanation_gu=explanation_gu or None,
                    options=[{"label": label, "label_gu": gu_labels[i] if has_gu else None,
                              "is_correct": LETTERS[i] in answers} for i, label in enumerate(labels)])
            except ValidationError:
                issues.add("English", row, "Question", "Question violates the exam validation rules.")
                continue
            sections.setdefault(subject_id, []).append(question)
            translated += has_gu
        if len(sections) > MAX_SECTIONS:
            issues.add("English", 1, "Subject", "An exam may contain at most 100 subject sections.")
        issues.check()
        return {"sections": [SectionInput(subject_id=sid, questions=qs).model_dump(mode="json") for sid, qs in sections.items()],
                "question_count": len(english), "translated_count": translated,
                "single_count": sum(q.kind == "single" for qs in sections.values() for q in qs),
                "multiple_count": sum(q.kind == "multiple" for qs in sections.values() for q in qs)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "Cannot read this .xlsx workbook. Download the sample format and try again.") from exc
    finally:
        book.close()


def append_plain(ws, values):
    """Write all strings as literal text, including prompts beginning with '='."""
    ws.append(values)
    for cell in ws[ws.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def workbook_bytes(rows, option_count=4):
    book = Workbook()
    en = book.active
    en.title = "English"
    gu = book.create_sheet("Gujarati")
    count = max(4, option_count)
    en_headers = ["#", "Subject", "Question", *OPTIONS[:count],
                  "Correct Answers", "Question Type", "Positive Marks", "Negative Marks", "Explanation"]
    gu_headers = ["#", "Question", *OPTIONS[:count], "Explanation"]
    for ws, headers in ((en, en_headers), (gu, gu_headers)):
        append_plain(ws, headers)
        ws.freeze_panes = "C2" if ws is en else "B2"
        for cell in ws[1]:
            cell.fill = PatternFill("solid", fgColor="124E61")
            cell.font = Font(bold=True, color="FFFFFF")
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            ws.column_dimensions[cell.column_letter].width = (
                10 if cell.value == "#" else 54 if cell.value in ("Question", "Explanation") else
                32 if cell.value == "Subject" else 21)
        ws.row_dimensions[1].height = 32
    for number, (subject, q) in enumerate(rows, 1):
        labels = [o["label"] for o in q["options"]]
        gu_labels = [o.get("label_gu") or "" for o in q["options"]]
        answers = ",".join(LETTERS[i] for i, o in enumerate(q["options"]) if o["is_correct"])
        append_plain(en, [number, subject, q["prompt"], *labels, *([""]*(count-len(labels))),
                          answers, q["kind"], float(q["positive_marks"]), float(q["negative_marks"]), q.get("explanation") or ""])
        append_plain(gu, [number, q.get("prompt_gu") or "", *gu_labels, *([""]*(count-len(gu_labels))), q.get("explanation_gu") or ""])
    for ws in (en, gu):
        ws.auto_filter.ref = ws.dimensions
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
    target = BytesIO()
    book.save(target)
    book.close()
    return target.getvalue()


def attachment(data, filename):
    return Response(data, media_type=MEDIA_TYPE, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/exam-workbook/template")
def template(db: Session = Depends(get_db)):
    subjects = list(db.scalars(select(Subject).order_by(Subject.id)))
    subject = next((s.name for s in subjects if s.code == "maths"), subjects[0].name if subjects else "Maths")
    samples = [
        (subject, dict(prompt="What is 5 × 5?", prompt_gu="5 × 5 કેટલા થાય?", kind="single",
                       positive_marks="1", negative_marks="0.25", explanation="5 × 5 = 25.",
                       explanation_gu="5 × 5 = 25.", options=[
                          dict(label=str(n), label_gu=str(n), is_correct=n == 25) for n in (10, 25, 30, 35)])),
        (subject, dict(prompt="Select the prime numbers.", prompt_gu="અવિભાજ્ય સંખ્યાઓ પસંદ કરો.", kind="multiple",
                       positive_marks="2", negative_marks="0.5", explanation="2 and 7 are prime.",
                       explanation_gu="2 અને 7 અવિભાજ્ય સંખ્યાઓ છે.", options=[
                          dict(label=str(n), label_gu=str(n), is_correct=n in (2, 7)) for n in (2, 4, 7, 9)])),
    ]
    return attachment(workbook_bytes(samples), "Exam_Template.xlsx")


@router.post("/exam-workbook/preview", dependencies=write_guard)
def preview_workbook(data: bytes = Depends(read_upload),
                     default_positive: Decimal = Query(default=Decimal("1"), gt=0, le=100000, decimal_places=2),
                     default_negative: Decimal = Query(default=Decimal("0.25"), ge=0, le=100000, decimal_places=2),
                     db: Session = Depends(get_db)):
    return parse_questions(data, list(db.scalars(select(Subject))), default_positive, default_negative)


@router.get("/exams/{exam_id}/workbook")
def export_workbook(exam_id: int, db: Session = Depends(get_db)):
    exam = get_exam(db, exam_id)
    subjects = {s.id: s.name for s in db.scalars(select(Subject))}
    rows = [(subjects[section.subject_id], dict(prompt=q.prompt, prompt_gu=q.prompt_gu, kind=q.kind,
             positive_marks=q.positive_marks, negative_marks=q.negative_marks,
             explanation=q.explanation, explanation_gu=q.explanation_gu,
             options=[dict(label=o.label, label_gu=o.label_gu, is_correct=o.is_correct) for o in q.options]))
            for section in exam.sections for q in section.questions]
    if not rows:
        raise HTTPException(422, "This exam has no saved questions to export.")
    return attachment(workbook_bytes(rows, max(len(q["options"]) for _, q in rows)), f"Exam_{exam_id}_Questions.xlsx")
