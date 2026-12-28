"""Staff authoring and migration checks in the shared isolated test database."""
from fastapi.testclient import TestClient


def check_authoring(test, app, admin):
    from app.authoring import DEFAULT_SUBJECTS
    from app.db_migrations import upgrade_database
    from app.main import SessionLocal
    from app.exams import Exam, Subject
    from sqlalchemy import select

    def login(client, role):
        return client.post("/auth/login", json={"email":f"{role}@example.com","password":"user-test-password","role":role})

    with TestClient(app) as teacher, TestClient(app) as student, TestClient(app) as guest:
        test.assertEqual(login(teacher,"teacher").status_code, 200)
        test.assertEqual(login(student,"student").status_code, 200)
        test.assertEqual(guest.get("/staff/subjects").status_code, 401)
        test.assertEqual(student.get("/staff/subjects").status_code, 403)
        test.assertEqual(student.post("/staff/subjects", json={"name":"Forbidden"}).status_code, 403)
        test.assertEqual(student.get("/staff/exams").status_code, 403)
        test.assertEqual(teacher.get("/admin/users").status_code, 403)

        types = teacher.get("/staff/exam-types").json()
        test.assertEqual({t["code"] for t in types}, {"free", "paid"})
        test.assertTrue(next(t for t in types if t["code"] == "free")["allows_retakes"])
        test.assertTrue(next(t for t in types if t["code"] == "paid")["requires_access"])
        test.assertEqual(student.get("/staff/exam-types").status_code, 403)
        subjects = teacher.get("/staff/subjects").json()
        test.assertEqual([s["name"] for s in subjects], [name for _,name in DEFAULT_SUBJECTS] + ["Gujarati", "English"])
        maths = subjects[0]
        history = subjects[1]
        with SessionLocal() as db:
            legacy = db.scalar(select(Exam).where(Exam.code=="legacy-draft"))
            test.assertEqual(legacy.revision, 1)
            test.assertEqual(legacy.sections[0].subject_id, maths["id"])
            test.assertEqual(legacy.sections[0].title, "Quantitative aptitude")
        new_subject = admin.post("/staff/subjects", json={"name":"Computer Science","description":"Computing concepts"})
        test.assertEqual(new_subject.status_code, 201)
        computer = new_subject.json()
        test.assertEqual(teacher.post("/staff/subjects", json={"name":" computer  SCIENCE "}).status_code, 409)
        renamed=teacher.put(f"/staff/subjects/{computer['id']}",json={"name":"Computer Applications","description":"Updated"})
        test.assertEqual(renamed.status_code, 200)
        test.assertEqual(renamed.json()["id"], computer["id"])
        test.assertEqual(teacher.put(f"/staff/subjects/{maths['id']}",json={"name":"Mathematics"}).status_code,200)
        upgrade_database()
        test.assertEqual(len(teacher.get("/staff/subjects").json()),12)
        test.assertIn("Mathematics",[s["name"] for s in teacher.get("/staff/subjects").json()])

        def q(kind="single", positive="1", negative="0.25"):
            return {"prompt":"Pick the matching option(s).","kind":kind,"positive_marks":positive,"negative_marks":negative,
                    "explanation":"Example solution","options":[{"label":"Alpha","is_correct":True},{"label":"Beta","is_correct":kind=="multiple"},{"label":"Gamma","is_correct":False}]}
        cid=next(c["id"] for c in teacher.get("/staff/exam-setup").json()["categories"] if c["name"]=="GPSC")
        data={"category_id":cid,"title":"Staff mock","description":"Test description","duration_minutes":30,
              "sections":[{"subject_id":maths["id"],"questions":[q()]},{"subject_id":history["id"],"questions":[q("multiple","2","0.5")]}]}
        test.assertEqual(student.post("/staff/exams",json=data).status_code,403)
        invalid={**data,"sections":[{"subject_id":999999,"questions":[q()]}]}
        test.assertEqual(teacher.post("/staff/exams",json=invalid).status_code,422)
        invalid={**data,"sections":[{"subject_id":maths["id"],"questions":[q(negative="-1")]}]}
        test.assertEqual(teacher.post("/staff/exams",json=invalid).status_code,422)
        wrong=q();wrong["options"][1]["is_correct"]=True
        test.assertEqual(teacher.post("/staff/exams",json={**data,"sections":[{"subject_id":maths["id"],"questions":[wrong]}]}).status_code,422)
        test.assertEqual(teacher.post("/staff/exams",json={**data,"sections":[data["sections"][0],data["sections"][0]]}).status_code,422)
        bilingual=q()
        bilingual["prompt_gu"]="સાચો વિકલ્પ પસંદ કરો."
        bilingual["explanation_gu"]="ઉદાહરણ ઉકેલ"
        bilingual["options"]=[{**o,"label_gu":t} for o,t in zip(bilingual["options"],["અલ્ફા","બીટા","ગામા"])]
        incomplete={**bilingual, "options":[{**bilingual["options"][0],"label_gu":None}, *bilingual["options"][1:]]}
        test.assertEqual(teacher.post("/staff/exams",json={**data,"sections":[{"subject_id":maths["id"],"questions":[incomplete]}]}).status_code,422)
        made=teacher.post("/staff/exams",json=data)
        test.assertEqual(made.status_code,201,made.text)
        draft=made.json(); eid=draft["id"]; path=f"/staff/exams/{eid}"
        test.assertFalse(draft["published"])
        test.assertEqual(draft["exam_type_code"], "free")
        test.assertEqual(draft["question_count"],2)
        test.assertEqual(draft["maximum_marks"],3)
        test.assertEqual(draft["sections"][0]["title"],"Mathematics")
        test.assertNotIn(eid,[e["id"] for e in student.get("/student/exams").json()])
        test.assertEqual(student.get(path).status_code,403)
        test.assertEqual(student.post(f"/student/exams/{eid}/start",json={"agreed":True}).status_code,404)
        test.assertEqual(admin.get(path).json()["sections"][0]["questions"][0]["options"][0]["is_correct"],True)
        edited={**data,"title":"Staff mock revised","duration_minutes":45,"revision":draft["revision"]}
        edited["sections"]=[{"subject_id":computer["id"],"questions":[q("multiple","3.5","0.75")]},
                            {"subject_id":maths["id"],"questions":[bilingual]}]
        update=admin.put(path,json=edited)
        test.assertEqual(update.status_code,200,update.text)
        updated=update.json()
        test.assertEqual(updated["maximum_marks"],4.5)
        test.assertEqual(updated["sections"][0]["title"],"Computer Applications")
        test.assertEqual(updated["sections"][1]["questions"][0]["prompt_gu"],"સાચો વિકલ્પ પસંદ કરો.")
        test.assertEqual(updated["sections"][1]["questions"][0]["options"][0]["label_gu"],"અલ્ફા")
        test.assertEqual(teacher.put(path,json=edited).status_code,409) # stale revision
        test.assertEqual(student.post(path+"/publish",json={"revision":updated["revision"]}).status_code,403)
        pub=teacher.post(path+"/publish",json={"revision":updated["revision"]})
        test.assertEqual(pub.status_code,200,pub.text)
        published=pub.json()
        test.assertTrue(published["published"])
        test.assertIn(eid,[e["id"] for e in student.get("/student/exams").json()])
        test.assertEqual(next(e for e in student.get("/student/exams").json() if e["id"]==eid)["available_languages"],["en"])
        test.assertEqual(admin.put(path,json={**edited,"revision":published["revision"]}).status_code,409)
        reverted=admin.post(path+"/return-to-draft",json={"revision":published["revision"]}).json()
        test.assertFalse(reverted["published"])
        republished=teacher.post(path+"/publish",json={"revision":reverted["revision"]}).json()
        attempt=student.post(f"/student/exams/{eid}/start",json={"agreed":True}).json()
        test.assertEqual(attempt["status"],"in_progress")
        question=attempt["sections"][0]["questions"][0]
        test.assertNotIn("is_correct",question["options"][0])
        test.assertNotIn("correct_option_ids",question)
        test.assertEqual(teacher.post(path+"/return-to-draft",json={"revision":republished["revision"]}).status_code,409)
        test.assertEqual(teacher.put(path,json={**edited,"revision":republished["revision"]}).status_code,409)
        # Renaming a subject does not rewrite the published exam section title.
        test.assertEqual(admin.put(f"/staff/subjects/{computer['id']}",json={"name":"Computing"}).status_code,200)
        test.assertEqual(student.get(f"/student/attempts/{attempt['id']}").json()["sections"][0]["title"],"Computer Applications")
        copied=teacher.post(path+"/duplicate")
        test.assertEqual(copied.status_code,201,copied.text)
        test.assertFalse(copied.json()["published"])
        test.assertEqual(copied.json()["attempt_count"],0)
        test.assertEqual(copied.json()["question_count"],2)
        test.assertEqual(copied.json()["sections"][1]["questions"][0]["explanation_gu"],"ઉદાહરણ ઉકેલ")
        test.assertEqual(copied.json()["sections"][0]["title"],"Computing")
        # A published paid exam is visible but cannot be attempted without access.
        paid_data={**data,"title":"Paid mock","exam_type_code":"paid"}
        paid=teacher.post("/staff/exams",json=paid_data)
        test.assertEqual(paid.status_code,201,paid.text)
        paid_id=paid.json()["id"]
        test.assertEqual(teacher.post(f"/staff/exams/{paid_id}/publish",
            json={"revision":paid.json()["revision"]}).status_code,200)
        paid_listing=next(e for e in student.get("/student/exams").json() if e["id"]==paid_id)
        test.assertTrue(paid_listing["requires_access"])
        test.assertFalse(paid_listing["allows_retakes"])
        test.assertEqual(student.post(f"/student/exams/{paid_id}/start",json={"agreed":True}).status_code,403)
        test.assertEqual(student.get(f"/student/exams/{paid_id}/attempts").json(),[])
        invalid_type={**data,"exam_type_code":"unknown"}
        test.assertEqual(teacher.post("/staff/exams",json=invalid_type).status_code,422)
        answer=student.post(f"/student/attempts/{attempt['id']}/response",json={"question_id":question["id"],"selected_option_ids":[question["options"][0]["id"],question["options"][1]["id"]]})
        test.assertEqual(answer.status_code,200)
        test.assertEqual(student.post(f"/student/attempts/{attempt['id']}/submit").json()["score"],3.5)
        empty=admin.post("/staff/exams",json={"category_id":cid,"title":"Empty draft","duration_minutes":10}).json()
        test.assertEqual(admin.post(f"/staff/exams/{empty['id']}/publish",json={"revision":empty["revision"]}).status_code,422)
