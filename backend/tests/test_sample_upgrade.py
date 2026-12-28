"""Expanded sample creation preserves a historic exam and both attempt states."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

class SampleUpgradeTests(unittest.TestCase):
    def test_existing_sample_survives(self):
        with tempfile.TemporaryDirectory() as temp:
            env=dict(os.environ,DATABASE_URL=f"sqlite:///{Path(temp)/'sample.db'}",
                     JWT_SECRET="sample-upgrade-local-tests-"+"x"*40,
                     ADMIN_EMAIL="owner@example.com",ADMIN_PASSWORD="local-admin-password",
                     SEED_DEMO_USERS="false",SEED_DEMO_EXAM="false",COOKIE_SECURE="false")
            p=subprocess.run([sys.executable,"-c",r"""
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app,SessionLocal
from app.exams import Exam,Subject,ExamAttempt
from app.seed_demo import seed_demo,build_original_sample
from app.catalogue import ExamCategory,ExamCategoryLink
with TestClient(app) as admin, TestClient(app) as student, TestClient(app) as newcomer:
    assert admin.get('/catalogue').json()['exams']==[]
    with SessionLocal() as db:
        old=build_original_sample({s.code:s for s in db.scalars(select(Subject))})
        db.add(old);db.flush();old_id=old.id
        category=db.scalar(select(ExamCategory.id).where(ExamCategory.name=='GPSC'))
        db.add(ExamCategoryLink(exam_id=old_id,category_id=category))
        db.commit()
        original=[q.id for section in old.sections for q in section.questions]
    assert admin.post('/auth/login',json={'identifier':'owner@example.com','password':'local-admin-password'}).status_code==200
    assert admin.post('/admin/users',json={'email':'student@example.com','role':'student','password':'sample-password'}).status_code==201
    assert student.post('/auth/login',json={'identifier':'student@example.com','password':'sample-password'}).status_code==200
    start=student.post(f'/student/exams/{old_id}/start',json={'agreed':True}).json()
    aid=start['id']
    q=start['sections'][0]['questions'][0]
    assert student.post(f'/student/attempts/{aid}/response',json={'question_id':q['id'],'selected_option_ids':[q['options'][0]['id']]}).status_code==200
    seed_demo(create_if_absent=False)
    seed_demo(create_if_absent=False)
    exams=student.get('/student/exams').json()
    assert sorted(e['question_count'] for e in exams)==[7,17]
    assert exams[0]['title']=='Sample test' and exams[0]['is_sample'] and exams[0]['allows_retakes']
    assert exams[1]['sample_retired'] and not exams[1]['allows_retakes']
    public=admin.get('/catalogue').json()['exams']
    assert len(public)==1 and public[0]['title']=='Sample test' and public[0]['question_count']==17
    staff=admin.get('/admin/catalogue').json()['exams']
    assert len(staff)==2 and next(e for e in staff if e['id']==old_id)['sample_retired']
    assert admin.post('/admin/users',json={'email':'new@example.com','role':'student','password':'sample-password'}).status_code==201
    assert newcomer.post('/auth/login',json={'identifier':'new@example.com','password':'sample-password'}).status_code==200
    assert newcomer.get('/student/catalogue').json()['exams']==public
    visible=newcomer.get('/student/exams').json()
    assert len(visible)==1 and visible[0]['question_count']==17
    assert newcomer.post(f'/student/exams/{old_id}/start',json={'agreed':True}).status_code==409
    assert newcomer.post(f'/student/exams/{visible[0]["id"]}/start',json={'agreed':True,'language':'gu'}).status_code==200
    assert student.post(f'/student/exams/{old_id}/start',json={'agreed':True}).json()['id']==aid
    assert newcomer.get(f'/student/attempts/{aid}').status_code==404
    with SessionLocal() as db:
        old=db.get(Exam,old_id)
        assert [q.id for s in old.sections for q in s.questions]==original
        new=db.scalar(select(Exam).where(Exam.code=='practice-02'))
        assert db.get(ExamCategoryLink,new.id).category_id==category
    resumed=student.get(f'/student/attempts/{aid}').json()
    assert len([q for s in resumed['sections'] for q in s['questions']])==7
    assert resumed['sections'][0]['questions'][0]['selected_option_ids']==[q['options'][0]['id']]
    final=student.post(f'/student/attempts/{aid}/submit').json()
    assert final['score']==1 and final['unattempted']==6 and not final['allows_retakes']
    assert student.post(f'/student/exams/{old_id}/start',json={'agreed':True}).status_code==409
    assert len(student.get(f'/student/exams/{old_id}/attempts').json())==1
    assert admin.post('/admin/catalogue/courses',json={'title':'Retired sample course','category_id':category,'exam_ids':[old_id],'published':False}).status_code==422
    seed_demo(create_if_absent=False)
    assert student.get(f'/student/attempts/{aid}').json()['score']==1
"""],cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr)
