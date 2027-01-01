"""Idle expiry and transactionally recorded management operations (isolated DB)."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class SessionAuditTests(unittest.TestCase):
    def test_idle_sessions_and_admin_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp)/'audit.db'}",
                       JWT_SECRET="local-session-audit-test-" + "x"*40,
                       ADMIN_EMAIL="owner@example.com", ADMIN_PASSWORD="local-admin-password",
                       COOKIE_SECURE="false", SEED_DEMO_USERS="false", SEED_DEMO_EXAM="false",
                       FRONTEND_ORIGIN="http://localhost:3000")
            code = """
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from app.main import app, SessionLocal, COOKIE_NAME, session_now
from app.audit_trail import AuditEntry

def check(response, status):
    assert response.status_code == status, (response.request.method, response.request.url, response.status_code, response.text)
    return response.json() if response.content else None

def login(client, role):
    return check(client.post('/auth/login',json={'identifier':role+'@example.com','password':'local-'+('admin' if role=='owner' else 'user')+'-password'}),200)

with TestClient(app) as admin, TestClient(app) as teacher, TestClient(app) as student, TestClient(app) as guest, TestClient(app) as other:
    # Two browser logins are separate sessions; GET polling does not extend either.
    t0=session_now()
    with patch('app.main.session_now',return_value=t0):
        login(admin,'owner')
        for role in ['teacher','student']:
            check(admin.post('/admin/users',json={'email':role+'@example.com','role':role,'password':'local-user-password'}),201)
        teacher_user=login(teacher,'teacher')
        login(student,'student')
        login(other,'teacher')
        assert check(teacher.get('/auth/session'),200)['remaining_seconds']==300
        check(teacher.post('/auth/activity',json={'elapsed_seconds':0},headers={'Origin':'https://evil.example'}),403)
    with patch('app.main.session_now',return_value=t0+299):
        assert check(teacher.get('/auth/session'),200)['remaining_seconds']==1
        check(teacher.get('/staff/subjects'),200)
        # Genuine activity, delivered 2 seconds after the event, records that event.
        assert check(teacher.post('/auth/activity',json={'elapsed_seconds':2}),200)['remaining_seconds']==298
        # A stale delayed activity signal cannot move the last-active value backward.
        assert check(teacher.post('/auth/activity',json={'elapsed_seconds':15}),200)['remaining_seconds']==298
    with patch('app.main.session_now',return_value=t0+300):
        check(other.get('/auth/me'),401); check(other.post('/auth/activity',json={}),401)
        check(student.get('/auth/me'),401); check(admin.get('/admin/audit'),401)
        check(teacher.get('/auth/me'),200)
    with patch('app.main.session_now',return_value=t0+597):
        check(teacher.get('/auth/me'),401)
        check(teacher.post('/auth/activity',json={}),401)
    # Fresh logins; logout deletes only this login and rejects replay of its cookie.
    login(admin,'owner'); login(teacher,'teacher'); login(other,'teacher'); login(student,'student')
    cookie=other.cookies.get(COOKIE_NAME)
    check(other.post('/auth/logout'),200)
    other.cookies.set(COOKIE_NAME,cookie)
    check(other.get('/auth/me'),401); check(teacher.get('/auth/me'),200)
    assert guest.get('/admin/audit').status_code==401
    assert teacher.get('/admin/audit').status_code==403
    assert student.get('/admin/audit').status_code==403
    check(admin.post('/admin/audit',json={}),405)

    def audit():
        return check(admin.get('/admin/audit?limit=100'),200)['entries']
    def count():
        with SessionLocal() as db:
            return db.scalar(select(func.count()).select_from(AuditEntry))
    def latest(action,kind,name):
        hit=next(e for e in audit() if e['action']==action and e['entity_type']==kind and name in e['description'])
        assert hit['actor_id']==teacher_user['id'], hit
        assert hit['actor_role']=='teacher' and hit['created_at'].endswith('+00:00'), hit
        return hit

    s=check(teacher.post('/staff/subjects',json={'name':'Audit maths'}),201)
    latest('create','subject','Audit maths')
    check(teacher.put('/staff/subjects/'+str(s['id']),json={'name':'Audit algebra'}),200)
    latest('edit','subject','Audit algebra')
    before=count()
    check(teacher.post('/staff/subjects',json={'name':'Audit algebra'}),409)
    check(student.post('/staff/subjects',json={'name':'Forbidden'}),403)
    assert count()==before, 'failed operations must not create successful audit rows'

    cat=check(teacher.post('/staff/exam-categories',json={'name':'Audit GPSC'}),201)
    cid=cat['id']
    check(teacher.put(f'/staff/exam-categories/{cid}',json={'name':'Audit GPSC 2'}),200)
    latest('create','exam_category','Audit GPSC'); latest('edit','exam_category','Audit GPSC 2')
    status_url=f'/staff/exam-categories/{cid}/status'
    before=count()
    check(teacher.put(status_url,json={'active':False}),403)
    assert count()==before
    check(admin.put(status_url,json={'active':False}),200)
    archive=next(e for e in audit() if e['entity_type']=='exam_category' and 'Archived exam category "Audit GPSC 2"' in e['description'])
    assert archive['actor_role']=='admin' and archive['action']=='edit'
    assert count()==before+1
    check(admin.put(status_url,json={'active':False}),200)
    assert count()==before+1, 'repeated archive should not create duplicate activity'
    check(admin.put(status_url,json={'active':True}),200)
    restore=next(e for e in audit() if e['entity_type']=='exam_category' and 'Restored exam category "Audit GPSC 2"' in e['description'])
    assert restore['actor_role']=='admin' and restore['action']=='edit'
    assert count()==before+2

    paper=check(teacher.post('/staff/catalogue/papers',json={'title':'Audit paper','category_id':cid,'year':2024,'source_name':'Example','source_url':'https://example.org/paper'}),201)
    check(teacher.delete('/staff/catalogue/papers/'+str(paper['id'])),204)
    latest('create','previous_paper','Audit paper'); latest('delete','previous_paper','Audit paper')
    q={'prompt':'SECRET QUESTION TEXT','kind':'single','positive_marks':'1','negative_marks':'0','options':[{'label':'SECRET ANSWER','is_correct':True},{'label':'Wrong'}]}
    content={'title':'Audit GPSC exam','category_id':cid,'duration_minutes':5,'sections':[{'subject_id':s['id'],'questions':[q]}]}
    exam=check(teacher.post('/staff/exams',json=content),201)
    eid=exam['id']; latest('create','exam','Audit GPSC exam')
    exam=check(teacher.put(f'/staff/exams/{eid}',json={**content,'title':'Audit GPSC exam 2','revision':exam['revision']}),200)
    latest('edit','exam','Audit GPSC exam 2')
    # Draft creation without exams, intentionally invisible to public/student catalogue.
    payload={'title':'Audit exam set','category_id':cid,'exam_ids':[],'published':False}
    course=check(teacher.post('/staff/exam-sets',json=payload),201)
    set_id=course['id']
    def visible(client,path):return any(x['id']==set_id for x in check(client.get(path),200)['courses'])
    assert not visible(guest,'/catalogue') and not visible(student,'/student/catalogue')
    assert visible(teacher,'/staff/exam-sets')
    latest('create','exam_set','Audit exam set')
    course=check(teacher.put(f'/staff/exam-sets/{set_id}',json={**payload,'exam_ids':[eid],'title':'Audit exam set 2','revision':course['revision']}),200)
    latest('edit','exam_set','Audit exam set 2')
    before=count()
    check(teacher.put(f'/staff/exam-sets/{set_id}',json={**payload,'exam_ids':[eid],'published':True,'revision':course['revision']}),422)
    check(teacher.delete(f'/staff/exams/{eid}?revision={exam["revision"]}'),409)
    assert count()==before
    exam=check(teacher.post(f'/staff/exams/{eid}/publish',json={'revision':exam['revision']}),200)
    latest('publish','exam','Audit GPSC exam 2')
    course=check(teacher.put(f'/staff/exam-sets/{set_id}',json={**payload,'title':'Audit exam set 2','exam_ids':[eid],'published':True,'revision':course['revision']}),200)
    assert visible(guest,'/catalogue') and visible(student,'/student/catalogue')
    latest('publish','exam_set','Audit exam set 2')
    course=check(teacher.put(f'/staff/exam-sets/{set_id}/presentation',json={'revision':course['revision'],'description':'Updated promotion'}),200)
    latest('edit','exam_set','Edited presentation')
    check(teacher.delete(f'/staff/exam-sets/{set_id}?revision={course["revision"]}'),204)
    latest('delete','exam_set','Audit exam set 2')
    check(teacher.delete(f'/staff/exams/{eid}?revision={exam["revision"]}'),204)
    latest('delete','exam','Audit GPSC exam 2')
    check(teacher.delete(f'/staff/subjects/{s["id"]}'),204); latest('delete','subject','Audit algebra')
    check(teacher.delete(f'/staff/exam-categories/{cid}'),204); latest('delete','exam_category','Audit GPSC 2')

    # Admin CRUD records and historical actors survive deletion (after authored exams are gone).
    check(admin.put(f'/admin/users/{teacher_user["id"]}',json={'email':'teacher-edited@example.com','role':'teacher','password':'local-new-user-password'}),200)
    check(teacher.get('/auth/me'),401)
    check(admin.delete(f'/admin/users/{teacher_user["id"]}'),204)
    assert latest('create','subject','Audit maths')['actor_label']=='teacher@example.com'
    entries=audit()
    assert any(e['action']=='delete' and e['entity_type']=='user' and e['entity_id']==str(teacher_user['id']) for e in entries)
    text=str(entries)
    assert 'SECRET QUESTION TEXT' not in text and 'SECRET ANSWER' not in text and 'local-new-user-password' not in text
    first=check(admin.get('/admin/audit?limit=3'),200)
    second=check(admin.get('/admin/audit?limit=3&before_id='+str(first['next_before_id'])),200)
    assert first['entries'][-1]['id']>second['entries'][0]['id']
    filtered=check(admin.get('/admin/audit?action=delete&entity_type=subject&q=algebra'),200)['entries']
    assert len(filtered)==1 and filtered[0]['entity_type']=='subject'

    # Losing a session does not submit, erase or extend a student's exam.
    resume_subject=check(admin.post('/staff/subjects',json={'name':'Resume subject'}),201)
    resume_cat=check(admin.post('/staff/exam-categories',json={'name':'Resume category'}),201)
    resume_exam=check(admin.post('/staff/exams',json={'title':'Resume exam','category_id':resume_cat['id'],
        'duration_minutes':20,'sections':[{'subject_id':resume_subject['id'],'questions':[q]}]}),201)
    check(admin.post(f'/staff/exams/{resume_exam["id"]}/publish',json={'revision':resume_exam['revision']}),200)
    login(student,'student')
    started=check(student.post(f'/student/exams/{resume_exam["id"]}/start',json={'agreed':True}),200)
    attempt_path=f'/student/attempts/{started["id"]}'
    question=started['sections'][0]['questions'][0]
    choice=question['options'][0]['id']
    check(student.post(attempt_path+'/response',json={'question_id':question['id'],'selected_option_ids':[choice],'marked_for_review':True}),200)
    with patch('app.main.session_now',return_value=session_now()+300):
        check(student.get(attempt_path),401)
    login(student,'student')
    resumed=check(student.get(attempt_path),200)
    assert resumed['status']=='in_progress' and resumed['deadline_at']==started['deadline_at']
    assert resumed['sections'][0]['questions'][0]['selected_option_ids']==[choice]
    assert resumed['sections'][0]['questions'][0]['marked_for_review']
    assert check(student.post(f'/student/exams/{resume_exam["id"]}/start',json={'agreed':True}),200)['id']==started['id']

"""
            result = subprocess.run([sys.executable, "-c", code], env=env,
                                    cwd=Path(__file__).resolve().parents[1], text=True,
                                    capture_output=True, timeout=240)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
