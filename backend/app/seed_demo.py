"""Original sample questions for local development; safe to run repeatedly."""
from decimal import Decimal

from sqlalchemy import select

from .main import SessionLocal
from .exams import Exam, ExamSection, Question, QuestionOption, Subject


def question(pos, prompt, options, correct, explanation, multiple=False, points="1", penalty="0.25"):
    return Question(position=pos, prompt=prompt, kind="multiple" if multiple else "single",
                    positive_marks=Decimal(points), negative_marks=Decimal(penalty),
                    explanation=explanation, options=[
                        QuestionOption(position=i+1, label=label, is_correct=i in correct)
                        for i, label in enumerate(options)])


def seed_demo():
    with SessionLocal() as db:
        if db.scalar(select(Exam.id).where(Exam.code == "practice-01")):
            return
        subjects = {s.code: s for s in db.scalars(select(Subject))}
        exam = Exam(code="practice-01", title="Foundation practice test",
                    description="Practice arithmetic, reasoning and cultural heritage with instant feedback.",
                    duration_minutes=10, published=True, sections=[
            ExamSection(title=subjects["maths"].name, subject_id=subjects["maths"].id, position=1, questions=[
                question(1, "A book priced at ₹800 is discounted by 15%. What is the new price?",
                         ["₹680", "₹700", "₹720", "₹785"], [0], "15% of 800 is 120; subtract 120 from 800."),
                question(2, "Select all numbers that are divisible by 6.", ["12", "18", "20", "30"],
                         [0, 1, 3], "A multiple of 6 is divisible by both 2 and 3.", True, "2", "0.5"),
                question(3, "What is the mean of 6, 10, 14 and 18?", ["10", "12", "14", "16"],
                         [1], "The sum is 48; divide by 4."),
            ]),
            ExamSection(title=subjects["reasoning"].name, subject_id=subjects["reasoning"].id, position=2, questions=[
                question(1, "Find the next term: 3, 6, 12, 24, …", ["28", "36", "42", "48"], [3],
                         "Each term is double the previous term."),
                question(2, "Select all pairs that have the same relationship as bird : nest.",
                         ["Bee : hive", "Dog : kennel", "Fish : bicycle", "Ant : anthill"],
                         [0, 1, 3], "Each correct pair identifies an animal and its typical dwelling.", True, "2", "0.5"),
            ]),
            ExamSection(title=subjects["heritage"].name, subject_id=subjects["heritage"].id, position=3, questions=[
                question(1, "Which festival is commonly associated with garba in Gujarat?", ["Holi", "Navratri", "Diwali", "Eid"],
                         [1], "Garba is traditionally performed during Navratri."),
                question(2, "ગુજરાતના કયા શહેરમાં રાણીની વાવ આવેલી છે?", ["રાજકોટ", "સુરત", "પાટણ", "જામનગર"],
                         [2], "રાણીની વાવ પાટણમાં આવેલી છે."),
            ]),
        ])
        db.add(exam)
        db.commit()


if __name__ == "__main__":
    seed_demo()
