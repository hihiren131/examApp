"""Exam integration assertions run using the temporary database in test_auth."""
from datetime import timedelta

from fastapi.testclient import TestClient


def check_student_exam_flow(test, app, admin):
    from app.main import SessionLocal
    from app.exams import ExamAttempt, now_utc, expire_due_attempts
    from app.seed_demo import seed_demo

    seed_demo()
    seed_demo()  # Seeding is idempotent.
    test.assertEqual(admin.get("/student/exams").status_code, 403)
    with TestClient(app, raise_server_exceptions=True) as student, TestClient(app) as other:
        def sign_in(client, email, role="student"):
            return client.post("/auth/login", json={"email":email,"password":"user-test-password","role":role})

        test.assertEqual(student.get("/student/exams").status_code, 401)
        test.assertEqual(sign_in(student, "teacher@example.com", "teacher").status_code, 200)
        test.assertEqual(student.get("/student/exams").status_code, 403)
        test.assertEqual(sign_in(student, "student@example.com").status_code, 200)
        exams = student.get("/student/exams").json()
        test.assertEqual(len(exams), 1)
        exam_id = exams[0]["id"]
        test.assertEqual(exams[0]["status"], "available")
        test.assertEqual(exams[0]["question_count"], 17)
        test.assertEqual(exams[0]["exam_type"], "free")
        test.assertTrue(exams[0]["allows_retakes"])
        test.assertEqual(exams[0]["attempt_count"], 0)
        test.assertEqual(exams[0]["available_languages"], ["en", "gu"])
        test.assertEqual([s["question_count"] for s in exams[0]["sections"]], [3,6,2,3,3])
        test.assertEqual(student.post(f"/student/exams/{exam_id}/start", json={"agreed":False}).status_code, 422)
        state = student.post(f"/student/exams/{exam_id}/start", json={"agreed":True}).json()
        test.assertEqual(state["status"], "in_progress")
        test.assertEqual(state["attempt_number"], 1)
        test.assertEqual(state["language"], "en")
        aid = state["id"]
        path = f"/student/attempts/{aid}"
        repeat = student.post(f"/student/exams/{exam_id}/start", json={"agreed":True}).json()
        test.assertEqual(repeat["id"], aid)
        test.assertEqual(repeat["language"], "en")
        test.assertEqual(repeat["deadline_at"], state["deadline_at"])
        qs = [q for s in state["sections"] for q in s["questions"]]
        test.assertTrue(qs[0]["visited"])
        test.assertFalse(qs[1]["visited"])
        test.assertNotIn("score", state)
        test.assertNotIn("correct_option_ids", qs[0])
        test.assertNotIn("explanation", qs[0])
        test.assertNotIn("is_correct", qs[0]["options"][0])
        test.assertEqual(qs[10]["prompt"], "In which city of Gujarat is Rani ki Vav located?")
        test.assertEqual(qs[10]["options"][2]["label"], "Patan")

        def update(q, **kwargs):
            return student.post(path+"/response", json={"question_id":q["id"], **kwargs})

        test.assertEqual(update(qs[0], selected_option_ids=[o["id"] for o in qs[0]["options"][:2]]).status_code, 422)
        test.assertEqual(update(qs[0], selected_option_ids=[qs[1]["options"][0]["id"]]).status_code, 422)
        test.assertEqual(update(qs[1], selected_option_ids=[qs[1]["options"][0]["id"]]*2).status_code, 422)
        test.assertEqual(update({"id":999999}, selected_option_ids=[]).status_code, 404)

        # Correct single, partially correct multiple, incorrect single and flagged blank.
        test.assertEqual(update(qs[0], selected_option_ids=[qs[0]["options"][0]["id"]]).status_code, 200)
        test.assertEqual(update(qs[0], marked_for_review=True).status_code, 200)
        test.assertEqual(update(qs[1], selected_option_ids=[qs[1]["options"][0]["id"]]).status_code, 200)
        test.assertEqual(update(qs[2], selected_option_ids=[qs[2]["options"][0]["id"]]).status_code, 200)
        test.assertEqual(update(qs[3], marked_for_review=True).status_code, 200)
        test.assertEqual(update(qs[4], selected_option_ids=[qs[4]["options"][0]["id"],qs[4]["options"][1]["id"]]).status_code, 200)
        test.assertEqual(update(qs[4], selected_option_ids=[qs[4]["options"][1]["id"],qs[4]["options"][3]["id"]]).status_code, 200)
        test.assertEqual(update(qs[4], selected_option_ids=[]).status_code, 200)
        resumed = student.get(path).json()
        test.assertEqual(resumed["current_question_id"], qs[4]["id"])
        test.assertEqual(resumed["sections"][0]["questions"][0]["selected_option_ids"], [qs[0]["options"][0]["id"]])
        test.assertTrue(resumed["sections"][0]["questions"][0]["marked_for_review"])
        test.assertFalse(resumed["sections"][1]["questions"][1]["selected_option_ids"])

        # A second student cannot read or write the first student's attempt.
        test.assertEqual(admin.post("/admin/users", json={"email":"another-student@example.com","password":"user-test-password","role":"student"}).status_code, 201)
        test.assertEqual(sign_in(other, "another-student@example.com").status_code, 200)
        test.assertEqual(other.get(path).status_code, 404)
        test.assertEqual(other.get(f"/student/exams/{exam_id}/attempts").json(), [])
        test.assertEqual(other.post(path+"/response", json={"question_id":qs[0]["id"],"selected_option_ids":[]}).status_code, 404)
        test.assertEqual(other.post(path+"/submit").status_code, 404)

        final = student.post(path+"/submit").json()
        test.assertEqual(final["status"], "submitted")
        test.assertEqual(final["score"], 0.25)
        test.assertEqual(final["correct"], 1)
        test.assertEqual(final["incorrect"], 2)
        test.assertEqual(final["unattempted"], 14)
        test.assertEqual(final["accuracy"], 33.33)
        test.assertEqual(final["sections"][0]["questions"][0]["correct_option_ids"], [qs[0]["options"][0]["id"]])
        test.assertEqual(final["sections"][0]["questions"][0]["awarded_marks"], 1)
        test.assertEqual(final["sections"][0]["questions"][1]["awarded_marks"], -0.5)
        test.assertEqual(update(qs[0], selected_option_ids=[]).json()["score"], 0.25)
        test.assertEqual(student.post(path+"/submit").json()["score"], 0.25)
        retake = student.post(f"/student/exams/{exam_id}/start", json={"agreed":True}).json()
        test.assertEqual(retake["status"], "in_progress")
        test.assertEqual(retake["attempt_number"], 2)
        test.assertNotEqual(retake["id"], aid)
        test.assertEqual(student.get(path).json()["status"], "submitted")
        test.assertEqual([a["attempt_number"] for a in student.get(f"/student/exams/{exam_id}/attempts").json()], [2, 1])
        test.assertEqual(student.get("/student/exams").json()[0]["attempt_count"], 2)
        # Repeated start requests resume the new live attempt, not attempt three.
        test.assertEqual(student.post(f"/student/exams/{exam_id}/start", json={"agreed":True}).json()["id"], retake["id"])
        # Previous answers and scores remain untouched.
        test.assertEqual(student.get(path).json()["score"], 0.25)

        second = other.post(f"/student/exams/{exam_id}/start", json={"agreed":True, "language":"gu"}).json()
        test.assertEqual(second["language"], "gu")
        gu_questions = [q for section in second["sections"] for q in section["questions"]]
        test.assertIn("પુસ્તકની કિંમત", gu_questions[0]["prompt"])
        test.assertEqual(gu_questions[10]["options"][2]["label"], "પાટણ")
        test.assertNotIn("correct_option_ids", gu_questions[0])
        test.assertEqual(qs[11]["prompt"], "સમાસ ઓળખાવો: પગરખું")
        test.assertEqual(gu_questions[11]["prompt"], qs[11]["prompt"])
        test.assertEqual(gu_questions[14]["prompt"], qs[14]["prompt"])
        test.assertIn("એક વ્યક્તિ", gu_questions[5]["prompt"])
        test.assertEqual(qs[5]["options"][0]["label"], "25")
        # Verify the ten new questions' scoring keys using the actual saved result.
        expected = {5:0,6:3,7:2,8:0,11:3,12:0,13:2,14:2,15:3,16:3}
        for index, choice in expected.items():
            test.assertEqual([q for s in final["sections"] for q in s["questions"]][index]["correct_option_ids"],
                             [qs[index]["options"][choice]["id"]])
        gu_resume = other.get(f"/student/attempts/{second['id']}").json()
        test.assertEqual(gu_resume["language"], "gu")
        test.assertEqual(other.post(f"/student/exams/{exam_id}/start", json={"agreed":True, "language":"en"}).json()["language"], "gu")
        second_path = f"/student/attempts/{second['id']}"
        test.assertEqual(other.post(second_path+"/response", json={"question_id":qs[1]["id"],"selected_option_ids":[qs[1]["options"][i]["id"] for i in [3,1,0]]}).status_code, 200)
        with SessionLocal() as db:
            a = db.get(ExamAttempt, second["id"])
            a.deadline_at = now_utc() - timedelta(seconds=1)
            db.commit()
        # Finalize without a request from the second student's browser.
        expire_due_attempts()
        with SessionLocal() as db:
            a = db.get(ExamAttempt, second["id"])
            test.assertEqual(a.status, "expired")
            test.assertEqual(float(a.score), 2)
        late = other.post(second_path+"/response", json={"question_id":qs[1]["id"],"selected_option_ids":[]}).json()
        test.assertEqual(late["status"], "expired")
        test.assertEqual(late["score"], 2)
        test.assertEqual(late["rank"], 1)
        test.assertEqual(student.get(path).json()["rank"], 2)
        test.assertEqual(other.get("/student/exams").json()[0]["status"], "expired")

        from app.exams import Exam, ExamSection, Subject
        from sqlalchemy import select
        from app.seed_demo import question
        with SessionLocal() as db:
            test_exam = Exam(code="deadline-test", title="Deadline test", description="", duration_minutes=1,
                             published=True, sections=[ExamSection(title="Math", subject_id=db.scalar(select(Subject.id).where(Subject.code == "maths")), position=1, questions=[
                                 question(1, "2 + 2?", ["4", "5"], [0], "Two plus two is four.")
                             ])])
            db.add(test_exam)
            db.commit()
            test_exam_id = test_exam.id
        timeout = other.post(f"/student/exams/{test_exam_id}/start", json={"agreed":True}).json()
        tq = timeout["sections"][0]["questions"][0]
        with SessionLocal() as db:
            row = db.get(ExamAttempt, timeout["id"])
            row.deadline_at = now_utc() - timedelta(seconds=1)
            db.commit()
        response = other.post(f"/student/attempts/{timeout['id']}/response", json={
            "question_id":tq["id"],"selected_option_ids":[tq["options"][0]["id"]]
        }).json()
        test.assertEqual(response["status"], "expired")
        test.assertEqual(response["score"], 0)
        test.assertEqual(response["unattempted"], 1)
