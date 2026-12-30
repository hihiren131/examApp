"""Staff dashboard deletion, permissions and history protection on an isolated DB."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class StaffDeletionTests(unittest.TestCase):
    def test_staff_permissions_and_deletion_safeguards(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp)/'delete.db'}",
                       JWT_SECRET="local-staff-deletion-test-" + "x"*40,
                       ADMIN_EMAIL="owner@example.com", ADMIN_PASSWORD="local-admin-password",
                       COOKIE_SECURE="false", SEED_DEMO_USERS="false", SEED_DEMO_EXAM="false",
                       FRONTEND_ORIGIN="http://localhost:3000")
            code = """
from fastapi.testclient import TestClient
from sqlalchemy import event, select, func
from app.main import app, engine, SessionLocal, User
from app.exams import Exam, ExamSection, Question, QuestionOption, ExamAttempt
from app.catalogue import Course, CourseExam, CoursePresentation, CourseCover
from app.payments import PaymentOrder

def check(response, status):
    assert response.status_code == status, (response.request.method, response.request.url, response.status_code, response.text)
    return response.json() if response.content else None

with TestClient(app) as admin, TestClient(app) as teacher, TestClient(app) as student, TestClient(app) as guest:
    # Enable FK checks on all connections after the SQLite migration setup.
    @event.listens_for(engine, "checkout")
    def foreign_keys(connection, *_):
        connection.execute("PRAGMA foreign_keys=ON")
    check(admin.post('/auth/login',json={'identifier':'owner@example.com','password':'local-admin-password'}),200)
    for client, role in ((teacher,'teacher'),(student,'student')):
        check(admin.post('/admin/users',json={'email':role+'@example.com','role':role,'password':'local-user-password'}),201)
        check(client.post('/auth/login',json={'identifier':role+'@example.com','password':'local-user-password'}),200)

    staff_paths=['/staff/subjects','/staff/exams','/staff/exam-categories','/staff/exam-sets','/staff/catalogue']
    for path in staff_paths:
        for c,status in ((admin,200),(teacher,200),(student,403),(guest,401)):
            check(c.get(path),status)
    check(teacher.get('/admin/users'),403)
    check(teacher.get('/admin/catalogue'),403)
    check(guest.get('/catalogue'),200)
    check(student.get('/student/catalogue'),200)

    # Both staff roles can manage and delete their shared resources.
    for staff in (admin,teacher):
        subject=check(staff.post('/staff/subjects',json={'name':'Disposable subject'}),201)
        sid=subject['id']
        cat=check(staff.post('/staff/exam-categories',json={'name':'Disposable category'}),201)
        cid=cat['id']
        paper_data={'title':'Disposable paper','category_id':cid,'year':2024,'source_name':'Test','source_url':'https://example.org/paper','published':True}
        paper=check(staff.post('/staff/catalogue/papers',json=paper_data),201)
        pid=paper['id']
        check(staff.put(f'/staff/catalogue/papers/{pid}',json={**paper_data,'title':'Edited paper'}),200)
        q={'prompt':'Test question','kind':'single','positive_marks':'1','negative_marks':'0','options':[{'label':'A','is_correct':True},{'label':'B'}]}
        content={'title':'Disposable exam','category_id':cid,'duration_minutes':5,'sections':[{'subject_id':sid,'questions':[q]}]}
        exam=check(staff.post('/staff/exams',json=content),201)
        eid=exam['id']
        payload={'title':'Disposable set','category_id':cid,'exam_ids':[eid],'published':False}
        course=check(staff.post('/staff/exam-sets',json=payload),201)
        set_id=course['id']
        paths=[
            f'/staff/subjects/{sid}',
            f'/staff/exam-categories/{cid}',
            f'/staff/exams/{eid}?revision={exam["revision"]}',
            f'/staff/exam-sets/{set_id}?revision={course["revision"]}',
            f'/staff/catalogue/papers/{pid}',
            f'/staff/catalogue/exams/{eid}?category_id={cid}',
        ]
        for path in paths:
            check(student.delete(path),403)
            check(guest.delete(path),401)
            check(staff.delete(path,headers={'Origin':'https://evil.example'}),403)
        for path, data in (
            (paths[0],{'name':'Forbidden'}),(paths[1],{'name':'Forbidden'}),
            (paths[2].split('?')[0],{**content,'revision':exam['revision']}),
            (paths[3].split('?')[0],{**payload,'revision': course['revision']}),
            (paths[4],paper_data),(paths[5].split('?')[0],{'category_id':cid}),
        ):
            check(student.put(path,json=data),403)
            check(guest.put(path,json=data),401)
        check(staff.delete(paths[0]),409)
        check(staff.delete(paths[1]),409)
        check(staff.delete(paths[2]),409) # still a set member
        check(staff.delete(paths[5]),409) # still a set member
        check(staff.delete(f'/staff/exam-sets/{set_id}?revision={course["revision"]+1}'),409)
        check(staff.delete(paths[3]),204)
        with SessionLocal() as db:
            assert db.get(Course,set_id) is None
            assert db.get(CourseExam,(set_id,eid)) is None
            assert db.get(CoursePresentation,set_id) is None
            assert db.get(CourseCover,set_id) is None
            assert db.get(Exam,eid) is not None
        check(staff.delete(f'/staff/catalogue/exams/{eid}?category_id={cid+10000}'),409)
        check(staff.delete(paths[5]),204)
        updated=check(staff.get(f'/staff/exams/{eid}'),200)
        assert updated['category_id'] is None and updated['revision']==exam['revision']+1
        check(staff.put(f'/staff/catalogue/exams/{eid}',json={'category_id':cid}),200)
        check(staff.delete(paths[2]),409) # stale revision
        updated=check(staff.get(f'/staff/exams/{eid}'),200)
        with SessionLocal() as db:
            section=db.scalar(select(ExamSection).where(ExamSection.exam_id==eid))
            section_id=section.id
            question_id=section.questions[0].id
            options=[o.id for o in section.questions[0].options]
        check(staff.delete(f'/staff/exams/{eid}?revision={updated["revision"]}'),204)
        check(staff.get(f'/staff/exams/{eid}'),404)
        with SessionLocal() as db:
            assert db.get(ExamSection, section_id) is None
            assert db.get(Question, question_id) is None
            assert all(db.get(QuestionOption,o) is None for o in options)
        check(staff.delete(paths[0]),204)
        check(staff.delete(paths[1]),409) # still a paper category
        check(staff.delete(paths[4]),204)
        assert all(p['id']!=pid for p in guest.get('/catalogue').json()['papers'])
        check(staff.delete(paths[1]),204)
        check(staff.delete(paths[1]),404)
        check(staff.delete(paths[0]),404)

    # Keep historical attempts and enrollment/payment records, even on failing orders.
    subject=check(admin.post('/staff/subjects',json={'name':'History test subject'}),201)
    cat=check(admin.post('/staff/exam-categories',json={'name':'History test category'}),201)
    exam=check(admin.post('/staff/exams',json={**content,'category_id':cat['id'],'sections':[{'subject_id':subject['id'],'questions':[q]}]}),201)
    eid=exam['id']
    pub=check(admin.post(f'/staff/exams/{eid}/publish',json={'revision':exam['revision']}),200)
    attempt=check(student.post(f'/student/exams/{eid}/start',json={'agreed':True,'language':'en'}),200)
    check(teacher.delete(f'/staff/exams/{eid}?revision={pub["revision"]}'),409)
    attempt_id=attempt['id']
    check(student.post(f'/student/attempts/{attempt_id}/submit'),200)
    check(admin.delete(f'/staff/exams/{eid}?revision={pub["revision"]}'),409)
    check(student.get(f'/student/attempts/{attempt_id}'),200)
    payload={'title':'Enrolled set','category_id':cat['id'],'exam_ids':[eid],'published':True}
    course=check(admin.post('/staff/exam-sets',json=payload),201)
    check(student.post(f'/student/catalogue/courses/{course["id"]}/enroll'),200)
    for staff in (admin,teacher):
        check(staff.delete(f'/staff/exam-sets/{course["id"]}?revision={course["revision"]}'),409)
    paid=check(admin.post('/staff/exam-sets',json={**payload,'title':'Payment set','access_type':'paid','price_paise':100}),201)
    with SessionLocal() as db:
        sid=db.scalar(select(User.id).where(User.role=='student'))
        db.add(PaymentOrder(id='test-payment',student_id=sid,course_id=paid['id'],provider='razorpay',amount_paise=100,currency='INR',status='failed'))
        db.commit()
    for staff in (admin,teacher):
        check(staff.delete(f'/staff/exam-sets/{paid["id"]}?revision={paid["revision"]}'),409)
    with SessionLocal() as db:
        assert db.get(PaymentOrder,'test-payment') is not None
        assert db.get(ExamAttempt,attempt_id) is not None
"""
            result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
