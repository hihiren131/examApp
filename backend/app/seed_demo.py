"""Original sample questions for local development; safe to run repeatedly."""
from decimal import Decimal

from sqlalchemy import select, text

from .main import SessionLocal
from .exams import Exam, ExamSection, Question, QuestionOption, Subject


def question(pos, prompt, options, correct, explanation, multiple=False, points="1", penalty="0.25", translation=None):
    return Question(position=pos, prompt=prompt, prompt_gu=translation[0] if translation else None, kind="multiple" if multiple else "single",
                    positive_marks=Decimal(points), negative_marks=Decimal(penalty),
                    explanation=explanation, explanation_gu=translation[2] if translation else None, options=[
                        QuestionOption(position=i+1, label=label, label_gu=translation[1][i] if translation else None, is_correct=i in correct)
                        for i, label in enumerate(options)])


DEMO_TRANSLATIONS = [
    [
        "પુસ્તકની કિંમત ₹800 છે અને તેના પર 15% છૂટ આપવામાં આવે છે. નવી કિંમત કેટલી થશે?",
        [
            "₹680",
            "₹700",
            "₹720",
            "₹785"
        ],
        "800 ના 15% એટલે 120; 800 માંથી 120 બાદ કરો."
    ],
    [
        "6 વડે નિઃશેષ ભાગી શકાય તેવી બધી સંખ્યાઓ પસંદ કરો.",
        [
            "12",
            "18",
            "20",
            "30"
        ],
        "6 નો ગુણાકાર 2 અને 3 બંને વડે નિઃશેષ ભાગી શકાય છે."
    ],
    [
        "6, 10, 14 અને 18 ની સરેરાશ કેટલી છે?",
        [
            "10",
            "12",
            "14",
            "16"
        ],
        "આ સંખ્યાઓનો સરવાળો 48 છે; તેને 4 વડે ભાગો."
    ],
    [
        "શ્રેણીનું આગળનું પદ શોધો: 3, 6, 12, 24, …",
        [
            "28",
            "36",
            "42",
            "48"
        ],
        "દરેક પદ તેના અગાઉના પદ કરતાં બમણું છે."
    ],
    [
        "પક્ષી : માળો જેવો જ સંબંધ ધરાવતી બધી જોડીઓ પસંદ કરો.",
        [
            "મધમાખી : મધપૂડો",
            "કૂતરો : કૂતરાનું ઘર",
            "માછલી : સાઇકલ",
            "કીડી : કીડીનો રાફડો"
        ],
        "દરેક સાચી જોડી પ્રાણી અને તેના સામાન્ય રહેઠાણનો સંબંધ દર્શાવે છે."
    ],
    [
        "ગુજરાતમાં ગરબા સાથે સામાન્ય રીતે કયો તહેવાર સંકળાયેલો છે?",
        [
            "હોળી",
            "નવરાત્રી",
            "દિવાળી",
            "ઈદ"
        ],
        "ગરબા પરંપરાગત રીતે નવરાત્રી દરમિયાન રમવામાં આવે છે."
    ],
    [
        "ગુજરાતના કયા શહેરમાં રાણીની વાવ આવેલી છે?",
        [
            "રાજકોટ",
            "સુરત",
            "પાટણ",
            "જામનગર"
        ],
        "રાણીની વાવ પાટણમાં આવેલી છે."
    ]
]


def build_original_sample(subjects):
    """Fresh copy of the original seven questions; never mutate a saved exam."""
    exam = Exam(code="practice-01", title="Foundation practice test",
                description="Practice arithmetic, reasoning and cultural heritage with instant feedback.",
                duration_minutes=10, published=True, sections=[
        ExamSection(title=subjects["maths"].name, subject_id=subjects["maths"].id, position=1, questions=[
            question(1, "A book priced at ₹800 is discounted by 15%. What is the new price?",
                     ["₹680", "₹700", "₹720", "₹785"], [0], "15% of 800 is 120; subtract 120 from 800.", translation=DEMO_TRANSLATIONS[0]),
            question(2, "Select all numbers that are divisible by 6.", ["12", "18", "20", "30"],
                     [0, 1, 3], "A multiple of 6 is divisible by both 2 and 3.", True, "2", "0.5", translation=DEMO_TRANSLATIONS[1]),
            question(3, "What is the mean of 6, 10, 14 and 18?", ["10", "12", "14", "16"],
                     [1], "The sum is 48; divide by 4.", translation=DEMO_TRANSLATIONS[2]),
        ]),
        ExamSection(title=subjects["reasoning"].name, subject_id=subjects["reasoning"].id, position=2, questions=[
            question(1, "Find the next term: 3, 6, 12, 24, …", ["28", "36", "42", "48"], [3],
                     "Each term is double the previous term.", translation=DEMO_TRANSLATIONS[3]),
            question(2, "Select all pairs that have the same relationship as bird : nest.",
                     ["Bee : hive", "Dog : kennel", "Fish : bicycle", "Ant : anthill"],
                     [0, 1, 3], "Each correct pair identifies an animal and its typical dwelling.", True, "2", "0.5", translation=DEMO_TRANSLATIONS[4]),
        ]),
        ExamSection(title=subjects["heritage"].name, subject_id=subjects["heritage"].id, position=3, questions=[
            question(1, "Which festival is commonly associated with garba in Gujarat?", ["Holi", "Navratri", "Diwali", "Eid"],
                     [1], "Garba is traditionally performed during Navratri.", translation=DEMO_TRANSLATIONS[5]),
            question(2, "In which city of Gujarat is Rani ki Vav located?", ["Rajkot", "Surat", "Patan", "Jamnagar"],
                     [2], "Rani ki Vav is located in Patan.", translation=DEMO_TRANSLATIONS[6]),
        ]),
    ])
    return exam

def fixed_language_question(pos, prompt, options, correct, explanation):
    """Language subjects must test the original language in both exam modes."""
    return question(pos, prompt, options, [correct], explanation,
                    translation=(prompt, options, explanation))


def build_expanded_sample(subjects):
    exam = build_original_sample(subjects)
    exam.code = "practice-02"
    exam.title = "Foundation practice test – expanded"
    exam.description = "Practice Maths, Reasoning, Cultural Heritage, Gujarati and English with instant feedback."
    exam.duration_minutes = 20
    reasoning = exam.sections[1]
    reasoning.questions.extend([
        question(3, "A person buys a bat for ₹80 and sells it for ₹100. What is the profit percentage?",
                 ["25", "50", "30", "20"], [0], "(100 − 80) / 80 × 100 = 25%.",
                 translation=("એક વ્યક્તિ ૮૦ રૂપિયામાં એક બેટ ખરીદે છે અને ૧૦૦ રૂપિયામાં વેચી દે છે તો તેને કેટલા ટકા નફો થશે?",
                              ["25", "50", "30", "20"], "(100 − 80) / 80 × 100 = 25%.")),
        question(4, "4+2+20-10", ["25", "27", "15", "16"], [3], "4 + 2 + 20 − 10 = 16.",
                 translation=("4+2+20-10", ["25", "27", "15", "16"], "4 + 2 + 20 − 10 = 16.")),
        question(5, "A person crosses a 600-metre-long street in 5 minutes. What is the speed in km/h?",
                 ["3.6", "8.4", "7.2", "10"], [2], "0.6 km ÷ (5/60 hour) = 7.2 km/h.",
                 translation=("એક વ્યક્તિ 5 મિનિટમાં 600 મીટર લાંબી શેરી પાર કરે છે. કિમી પ્રતિ કલાકમાં તેની ઝડપ કેટલી છે?",
                              ["3.6", "8.4", "7.2", "10"], "0.6 કિમી ÷ (5/60 કલાક) = 7.2 કિમી/કલાક.")),
        question(6, "A fruit seller sells 40% of his apples and still has 420 apples. How many did he originally have?",
                 ["700 apples", "672 apples", "588 apples", "600 apples"], [0], "420 is 60% of the original total; 420 / 0.60 = 700.",
                 translation=("એક ફળ વેચનાર પાસે કેટલાક સફરજન હતા. તે 40% સફરજન વેચે છે અને હજુ પણ તેની પાસે 420 સફરજન છે. મૂળરૂપે, તેની પાસે હતું:",
                              ["700 સફરજન", "672 સફરજન", "588 સફરજન", "600 સફરજન"], "420 એ મૂળ સંખ્યાના 60% છે. 420 / 0.60 = 700.")),
    ])
    exam.sections.extend([
        ExamSection(title=subjects["gujarati"].name, subject_id=subjects["gujarati"].id, position=4, questions=[
            fixed_language_question(1, "સમાસ ઓળખાવો: પગરખું",
                                    ["બહુવ્રિહી", "દ્વિગુ", "તત્પુરુષ", "ઉપપદ"], 3,
                                    "પગરખું એટલે પગ રાખનાર; ઉત્તરપદ ક્રિયાવાચક હોવાથી ઉપપદ સમાસ છે."),
            fixed_language_question(2, "સમાનાર્થી શબ્દ જણાવો: મયુર",
                                    ["મોર", "પવન", "સૂર્ય", "વાદળ"], 0, "મયૂરનો સમાનાર્થી શબ્દ મોર છે."),
            fixed_language_question(3, "વિરુદ્ધાર્થી શબ્દ જણાવો : દિવસ",
                                    ["અમાસ", "સવાર", "રાત", "પરોઢ"], 2, "દિવસનો વિરુદ્ધાર્થી શબ્દ રાત છે."),
        ]),
        ExamSection(title=subjects["english"].name, subject_id=subjects["english"].id, position=5, questions=[
            fixed_language_question(1, "he ____________ to school every day",
                                    ["had gone", "went", "goes", "is going"], 2, "Use the simple present for habits; he goes."),
            fixed_language_question(2, "Give Synonym: Show",
                                    ["open", "close", "hide", "display"], 3, "To show something is to display it."),
            fixed_language_question(3, "he is the ____________ student of the class",
                                    ["taller", "most tall", "tall", "tallest"], 3, "Use the superlative form tallest when comparing the whole class."),
        ]),
    ])
    return exam


def seed_demo(create_if_absent=True):
    """Insert an expanded free sample once; preserve original sample and attempts.

    Existing sample installations receive the expanded version even when fresh
    demo seeding is off. Empty installations still honor the opt-in flag.
    """
    with SessionLocal() as db:
        if db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(842071249)"))
        if db.scalar(select(Exam.id).where(Exam.code == "practice-02")):
            return
        legacy = db.scalar(select(Exam.id).where(Exam.code == "practice-01"))
        if not create_if_absent and not legacy:
            return
        subjects = {s.code: s for s in db.scalars(select(Subject))}
        for code, name in (("gujarati", "Gujarati"), ("english", "English")):
            found = db.scalar(select(Subject).where(Subject.name_key == name.casefold()))
            if not found:
                available_code = code if code not in subjects else "sample-" + code
                found = Subject(code=available_code, name=name, name_key=name.casefold(), description="")
                db.add(found)
                db.flush()
            subjects[code] = found
        exam = build_expanded_sample(subjects)
        # Keep the same category as the existing sample, if staff categorized it.
        db.add(exam)
        db.flush()
        if legacy:
            from .catalogue import ExamCategoryLink
            link = db.get(ExamCategoryLink, legacy)
            if link:
                db.add(ExamCategoryLink(exam_id=exam.id, category_id=link.category_id))
        db.commit()


if __name__ == "__main__":
    seed_demo()
