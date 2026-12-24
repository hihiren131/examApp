"""Add optional Gujarati question/answer translations and persist attempt language.

Revision ID: 0003_exam_languages
Revises: 0002_usernames
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_exam_languages"
down_revision = "0002_usernames"
branch_labels = None
depends_on = None

# Frozen local practice-exam translations. Only the original practice-01 rows
# are backfilled; staff-authored exams are never translated automatically.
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
        "Rani ki Vav is located in Patan.", translation=DEMO_TRANSLATIONS[6]
    ]
]

def upgrade():
    op.add_column("exam_questions", sa.Column("prompt_gu", sa.Text(), nullable=True))
    op.add_column("exam_questions", sa.Column("explanation_gu", sa.Text(), nullable=True))
    op.add_column("exam_question_options", sa.Column("label_gu", sa.Text(), nullable=True))
    op.add_column("exam_attempts", sa.Column("language", sa.String(2), nullable=False, server_default="en"))
    op.create_check_constraint("attempt_valid_language", "exam_attempts", "language IN ('en', 'gu')") if op.get_bind().dialect.name != "sqlite" else None

    bind = op.get_bind()
    # Select only the known seeded practice exam, preserving all other exams.
    rows = bind.execute(sa.text("""
        SELECT q.id, s.position AS section_position, q.position AS question_position,
               q.prompt
        FROM exam_questions q JOIN exam_sections s ON s.id=q.section_id
        JOIN exams e ON e.id=s.exam_id WHERE e.code='practice-01'
        ORDER BY s.position, q.position
    """)).mappings().all()
    sequence = {(1,1):0,(1,2):1,(1,3):2,(2,1):3,(2,2):4,(3,1):5,(3,2):6}
    known_prompts = {
      0:"A book priced at ₹800 is discounted by 15%. What is the new price?",
      1:"Select all numbers that are divisible by 6.",
      2:"What is the mean of 6, 10, 14 and 18?",
      3:"Find the next term: 3, 6, 12, 24, …",
      4:"Select all pairs that have the same relationship as bird : nest.",
      5:"Which festival is commonly associated with garba in Gujarat?",
      6:"ગુજરાતના કયા શહેરમાં રાણીની વાવ આવેલી છે?",
    }
    english_last = ("In which city of Gujarat is Rani ki Vav located?",
                    ["Rajkot", "Surat", "Patan", "Jamnagar"],
                    "Rani ki Vav is located in Patan.")
    explanations = {
      0:"15% of 800 is 120; subtract 120 from 800.",
      1:"A multiple of 6 is divisible by both 2 and 3.",
      2:"The sum is 48; divide by 4.",
      3:"Each term is double the previous term.",
      4:"Each correct pair identifies an animal and its typical dwelling.",
      5:"Garba is traditionally performed during Navratri.",
      6:"રાણીની વાવ પાટણમાં આવેલી છે.",
    }
    for row in rows:
        idx = sequence.get((row["section_position"],row["question_position"]))
        if idx is None or row["prompt"] != known_prompts[idx]:
            continue
        prompt_gu, labels_gu, explanation_gu = DEMO_TRANSLATIONS[idx]
        bind.execute(sa.text("""
            UPDATE exam_questions SET prompt_gu=:p, explanation_gu=:e
            WHERE id=:id
        """), dict(p=prompt_gu, e=explanation_gu, id=row["id"]))
        if idx == 6:
            # Original demo's seventh question was Gujarati-only.
            bind.execute(sa.text("UPDATE exam_questions SET prompt=:p, explanation=:e WHERE id=:id"),
                         dict(p=english_last[0],e=english_last[2],id=row["id"]))
        options = bind.execute(sa.text("SELECT id, position, label FROM exam_question_options WHERE question_id=:id ORDER BY position"),
                               dict(id=row["id"])).mappings().all()
        if len(options)!=len(labels_gu):
            continue
        for opt, gu in zip(options, labels_gu):
            data=dict(id=opt["id"], gu=gu)
            if idx == 6 and opt["label"] == labels_gu[opt["position"]-1]:
                data["en"] = english_last[1][opt["position"]-1]
                bind.execute(sa.text("UPDATE exam_question_options SET label_gu=:gu, label=:en WHERE id=:id"),data)
            else:
                bind.execute(sa.text("UPDATE exam_question_options SET label_gu=:gu WHERE id=:id"),data)

def downgrade():
    raise RuntimeError("Language migration is intentionally irreversible; restore a backup instead.")
