"""Catalogue discovery and role/access invariants on an isolated database."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path

class CatalogueTests(unittest.TestCase):
    def test_discovery_course_publication_and_enrollment(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp)/'catalogue.db'}",
                       JWT_SECRET="local-catalogue-tests-only-"+ "x"*40,
                       ADMIN_EMAIL="owner@example.com", ADMIN_PASSWORD="local-admin-password",
                       COOKIE_SECURE="false", SEED_DEMO_USERS="false", SEED_DEMO_EXAM="false",
                       FRONTEND_ORIGIN="http://localhost:3000")
            p=subprocess.run([sys.executable,"-c", """
from fastapi.testclient import TestClient
from app.main import app, SessionLocal
from app.exams import Exam, ExamSection, Question, QuestionOption, Subject
from sqlalchemy import select
from decimal import Decimal
with TestClient(app) as admin, TestClient(app) as guest, TestClient(app) as student, TestClient(app) as teacher:
    assert admin.post('/auth/login',json={'identifier':'owner@example.com','password':'local-admin-password'}).status_code==200
    for client, role in ((student,'student'),(teacher,'teacher')):
        assert admin.post('/admin/users',json={'email':role+'@example.com','role':role,'password':'local-user-password'}).status_code==201
        assert client.post('/auth/login',json={'identifier':role+'@example.com','password':'local-user-password'}).status_code==200
    base='/admin/catalogue'
    assert guest.get(base).status_code==401
    assert teacher.get(base).status_code==403
    assert student.get(base).status_code==403
    initial=guest.get('/catalogue').json()
    assert {c['name'] for c in initial['categories']}=={'GPSC','GSSSB','GPSSB','GPRB','SEB (TET/TAT)','Gujarat High Court'}
    assert len(initial['papers'])==12 and all(p['source_url'].startswith('https://') for p in initial['papers'])
    assert len({p['category_id'] for p in initial['papers']})==6
    archived=next(c for c in admin.get(base).json()['categories'] if c['name']=='Banking')
    assert not archived['active']
    cat=admin.post(base+'/categories',json={'name':'Practice Category','description':'A new category'}).json()
    cid=cat['id']
    assert admin.post(base+'/categories',json={'name':'practice category'}).status_code==409
    paper={'category_id':cid,'title':'Test paper','year':2024,'source_name':'Test source','source_url':'https://example.org/paper','published':False}
    assert teacher.post(base+'/papers',json=paper).status_code==403
    assert admin.post(base+'/papers',json={**paper,'source_url':'javascript:alert(1)'}).status_code==422
    assert admin.post(base+'/papers',json={**paper,'source_url':'https://example.org@evil.org/a'}).status_code==422
    assert admin.post(base+'/papers',json={**paper,'category_id':999999}).status_code==422
    result=admin.post(base+'/papers',json=paper)
    assert result.status_code==201,result.text
    pid=result.json()['id']
    assert all(p['id']!=pid for p in guest.get('/catalogue').json()['papers'])
    assert admin.put(base+'/papers/'+str(pid),json={**paper,'published':True}).status_code==200
    assert any(p['id']==pid for p in guest.get('/catalogue').json()['papers'])
    status_url=f'/staff/exam-categories/{cid}/status'
    assert guest.put(status_url,json={'active':False}).status_code==401
    assert student.put(status_url,json={'active':False}).status_code==403
    assert teacher.put(status_url,json={'active':False}).status_code==403
    assert admin.put(status_url,json={'active':False},headers={'Origin':'https://bad.example'}).status_code==403
    assert admin.put(status_url,json={'active':'false'}).status_code==422
    assert admin.put(status_url,json={'active':False,'name':'Unexpected rename'}).status_code==422
    assert admin.put('/staff/exam-categories/999999/status',json={'active':False}).status_code==404
    before_category=next(c for c in admin.get('/staff/exam-categories').json() if c['id']==cid)
    archived_response=admin.put(status_url,json={'active':False})
    assert archived_response.status_code==200,archived_response.text
    assert archived_response.json()=={**before_category,'active':False}
    assert all(p['id']!=pid for p in guest.get('/catalogue').json()['papers'])
    assert any(c['id']==cid and not c['active'] for c in teacher.get('/staff/exam-categories').json())
    assert teacher.put(status_url,json={'active':True}).status_code==403
    restored_response=admin.put(status_url,json={'active':True})
    assert restored_response.status_code==200 and restored_response.json()==before_category
    assert any(p['id']==pid for p in guest.get('/catalogue').json()['papers'])

    assert admin.put(base+'/categories/'+str(cid),json={'name':'Practice Series','description':''}).status_code==200
    assert teacher.post(base+'/categories',json={'name':'Forbidden'}).status_code==403
    staffcats='/staff/exam-categories'
    assert guest.get(staffcats).status_code==401
    assert student.get(staffcats).status_code==403
    assert guest.post(staffcats,json={'name':'Guest category'}).status_code==401
    assert student.post(staffcats,json={'name':'Student category'}).status_code==403
    assert admin.get(staffcats).status_code==200
    assert teacher.get(staffcats).status_code==200
    assert teacher.post(staffcats,json={'name':'Wrong origin'},headers={'Origin':'https://bad.example'}).status_code==403
    assert teacher.post(staffcats,json={'name':'   '}).status_code==422
    assert teacher.post(staffcats,json={'name':'Teacher hidden','active':False}).status_code==403
    tc=teacher.post(staffcats,json={'name':'Teacher-created category','description':'Example'})
    assert tc.status_code==201,tc.text
    tid=tc.json()['id']
    assert teacher.post(staffcats,json={'name':'  TEACHER-CREATED CATEGORY  '}).status_code==409
    assert student.put(staffcats+'/'+str(tid),json={'name':'Forbidden'}).status_code==403
    assert teacher.put(staffcats+'/'+str(tid),json={'name':'Teacher-edited category','description':'Updated'}).status_code==200
    assert any(c['id']==tid and c['name']=='Teacher-edited category' for c in guest.get('/catalogue').json()['categories'])
    assert teacher.put(staffcats+'/'+str(tid),json={'name':'Teacher-edited category','active':False}).status_code==403
    assert admin.put(staffcats+'/'+str(tid),json={'name':'Teacher-edited category','active':False}).status_code==200
    assert not any(c['id']==tid for c in guest.get('/catalogue').json()['categories'])
    assert teacher.put(staffcats+'/'+str(tid),json={'name':'Archived teacher category','active':True}).status_code==403
    assert teacher.put(staffcats+'/'+str(tid),json={'name':'Archived teacher category','active':False}).status_code==200
    assert admin.put(staffcats+'/'+str(tid),json={'name':'Restored teacher category','active':True}).status_code==200
    assert teacher.put(staffcats+'/999999',json={'name':'Missing'}).status_code==404

    assert admin.post(base+'/categories',json={'name':'Bad origin'},headers={'Origin':'https://bad.example'}).status_code==403
    with SessionLocal() as db:
        subject=db.scalar(select(Subject))
        def make(title, code, published, kind):
            exam=Exam(code=code,title=title,description='Metadata',duration_minutes=10,exam_type_code=kind,published=published)
            exam.sections=[ExamSection(subject_id=subject.id,title='Maths',position=1,questions=[
                Question(position=1,prompt='SECRET QUESTION',kind='single',positive_marks=Decimal(1),negative_marks=Decimal(0),explanation='SECRET ANSWER',options=[
                    QuestionOption(position=1,label='A',is_correct=True),QuestionOption(position=2,label='B',is_correct=False)])])]
            db.add(exam);db.flush();return exam.id
        free=make('Free exam','free-test',True,'free')
        paid=make('Paid exam','paid-test',True,'paid')
        draft=make('Draft exam','draft-test',False,'free')
        db.commit()
    for eid in (free,paid,draft):
        assert admin.put(base+'/exams/'+str(eid),json={'category_id':cid}).status_code==200
    assert admin.put(base+'/exams/'+str(free),json={'category_id':999999}).status_code==422
    public=guest.get('/catalogue')
    assert public.status_code==200 and 'SECRET' not in public.text
    assert {e['id'] for e in public.json()['exams']}=={free,paid}
    assert next(e for e in public.json()['exams'] if e['id']==free)['category_id']==cid
    assert teacher.put(staffcats+'/'+str(cid),json={'name':'Renamed Practice Series','description':'Updated by teacher'}).status_code==200
    assert next(e for e in guest.get('/catalogue').json()['exams'] if e['id']==free)['category_id']==cid
    assert any(p['id']==pid and p['category_id']==cid for p in guest.get('/catalogue').json()['papers'])
    payload={'title':'Free test series','description':'Original study plan','category_id':cid,'access_type':'free','exam_ids':[free],'published':False}
    assert admin.post(base+'/courses',json={**payload,'exam_ids':[free,free]}).status_code==422
    assert admin.post(base+'/courses',json={**payload,'published':True,'exam_ids':[draft]}).status_code==422
    assert admin.post(base+'/courses',json={**payload,'published':True,'exam_ids':[paid]}).status_code==422
    assert student.post(base+'/courses',json=payload).status_code==403
    assert guest.get('/staff/exam-sets').status_code==401
    assert student.get('/staff/exam-sets').status_code==403
    assert teacher.get('/staff/exam-sets').status_code==200
    assert teacher.post('/staff/exam-sets',json=payload,headers={'Origin':'https://bad.example'}).status_code==403
    assert teacher.post('/staff/exam-sets',json={**payload,'exam_ids':[paid]}).status_code==422
    other=next(c['id'] for c in initial['categories'] if c['name']=='GPSC')
    assert teacher.post('/staff/exam-sets',json={**payload,'category_id':other}).status_code==422
    setup=teacher.get('/staff/exam-setup').json()
    assert any(c['id']==cid for c in setup['categories'])
    assert student.get('/staff/exam-setup').status_code==403
    empty=teacher.post('/staff/exam-sets',json={**payload,'title':'GPSC Set 1','exam_ids':[]}).json()
    create={'title':'New exam','duration_minutes':10,'category_id':cid,'set_id':empty['id']}
    assert teacher.post('/staff/exams',json={**create,'category_id':other}).status_code==422
    assert teacher.post('/staff/exams',json={**create,'exam_type_code':'paid'}).status_code==422
    assert teacher.post('/staff/exams',json={'title':'No category','duration_minutes':10}).status_code==422
    made=[]
    for i in range(5):
        result=teacher.post('/staff/exams',json={**create,'title':f'Exam {i+1}'})
        assert result.status_code==201,result.text
        made.append(result.json()['id'])
        assert result.json()['category_id']==cid and result.json()['sets'][0]['id']==empty['id']
    member=next(c for c in teacher.get('/staff/exam-sets').json()['courses'] if c['id']==empty['id'])
    assert member['exam_ids']==made and member['revision']==empty['revision']+5
    assert teacher.put('/staff/exams/'+str(made[0]),json={**create,'set_id':None,'category_id':other,'revision':1}).status_code==409
    assert teacher.put('/staff/exams/'+str(made[0]),json={**create,'set_id':None,'exam_type_code':'paid','revision':1}).status_code==409
    assert teacher.put('/staff/exam-sets/'+str(empty['id']),json={**payload,'exam_ids':made,'revision':member['revision'],'published':True}).status_code==422
    c=teacher.post('/staff/exam-sets',json=payload)
    assert c.status_code==201,c.text
    course=c.json()['id']; revision=c.json()['revision']
    assert guest.get('/catalogue').json()['courses']==[]
    target=base+'/courses/'+str(course)
    assert admin.put(target,json={**payload,'revision':0,'published':True}).status_code==409
    assert admin.put(target,json={**payload,'revision':revision,'published':True}).status_code==200
    assert admin.put(target,json={**payload,'revision':revision+1,'published':True}).status_code==409
    assert admin.post('/staff/exams/'+str(free)+'/return-to-draft',json={'revision':2}).status_code==409
    assert guest.get('/catalogue').json()['courses'][0]['exam_ids']==[free]
    from PIL import Image
    from io import BytesIO
    import base64
    stream=BytesIO()
    Image.new('RGB',(800,450),'#176b60').save(stream,'PNG')
    image=base64.b64encode(stream.getvalue()).decode()
    paid_promo={**payload,'title':'Promotional set','access_type':'paid','exam_ids':[free,paid],
                'price_paise':49900,'sale_price_paise':29900,'tags':['New','Topic-wise'],
                'highlights':['Detailed solutions','Bilingual questions'],'cover_base64':image}
    for invalid in ({'sale_price_paise':50000},{'price_paise':None},{'tags':['New','new']},{'tags':['x'*25]},
                    {'cover_base64':'not-base64'}, {'price_paise':1.5},{'access_type':'free','exam_ids':[free]}):
        resp=teacher.post('/staff/exam-sets',json={**paid_promo,**invalid})
        assert resp.status_code==422,(invalid,resp.text)
    promo=teacher.post('/staff/exam-sets',json=paid_promo)
    assert promo.status_code==201,promo.text
    promo_id=promo.json()['id']
    cover=f'/staff/exam-sets/{promo_id}/cover'
    public_cover=f'/catalogue/exam-sets/{promo_id}/cover'
    assert guest.get(cover).status_code==401
    assert student.get(cover).status_code==403
    assert guest.get(public_cover).status_code==404
    assert teacher.get(cover).status_code==200
    assert teacher.get(cover).headers['content-type']=='image/webp'
    row=next(x for x in teacher.get('/staff/exam-sets').json()['courses'] if x['id']==promo_id)
    assert row['price_paise']==49900 and row['sale_price_paise']==29900 and row['tags']==['New','Topic-wise']
    assert 'cover_base64' not in row and row['cover_url'].startswith('/api/staff/exam-sets/')
    resp=teacher.put(f'/staff/exam-sets/{promo_id}',json={**paid_promo,'cover_base64':None,'published':True,'revision':promo.json()['revision']})
    assert resp.status_code==200,resp.text
    assert guest.get(public_cover).status_code==200
    visible=next(x for x in guest.get('/catalogue').json()['courses'] if x['id']==promo_id)
    assert visible['cover_url'].startswith('/api/catalogue/exam-sets/') and visible['price_paise']==49900
    edit_url=f'/staff/exam-sets/{promo_id}/presentation'
    edit={'revision':resp.json()['revision'],'description':'Updated public details','price_paise':59900,'sale_price_paise':39900,'remove_cover':True}
    assert student.put(edit_url,json=edit).status_code==403
    assert teacher.put(edit_url,json=edit,headers={'Origin':'https://evil.example'}).status_code==403
    assert teacher.put(edit_url,json={**edit,'revision':0}).status_code==409
    assert teacher.put(edit_url,json={**edit,'exam_ids':[]}).status_code==422
    assert teacher.put(edit_url,json=edit).status_code==200
    changed=next(x for x in guest.get('/catalogue').json()['courses'] if x['id']==promo_id)
    assert changed['exam_ids']==[free,paid] and changed['sale_price_paise']==39900 and changed['cover_url'] is None
    assert guest.get(public_cover).status_code==404
    assert teacher.put(f'/staff/exam-sets/{course}/presentation',json={'revision':revision+1,'price_paise':100}).status_code==422

    pay=admin.post(base+'/courses',json={**payload,'title':'Paid test series','access_type':'paid','exam_ids':[free,paid],'published':True}).json()['id']
    url='/student/catalogue/courses/'+str(course)+'/enroll'
    assert guest.post(url).status_code==401
    assert teacher.post(url).status_code==403
    assert student.post('/student/catalogue/courses/'+str(pay)+'/enroll').status_code==403
    assert student.post(url).status_code==200 and student.post(url).status_code==200
    assert student.get('/student/catalogue').json()['enrolled_ids']==[course]
    assert 'enrolled_ids' not in guest.get('/catalogue').json()
    assert student.post('/student/exams/'+str(paid)+'/start',json={'agreed':True}).status_code==403
    start=student.post('/student/exams/'+str(free)+'/start',json={'agreed':True})
    assert start.status_code==200,start.text
    assert free in student.get('/student/catalogue').json()['in_progress_exam_ids']
    attempt=start.json()['id']
    assert student.post('/student/attempts/'+str(attempt)+'/submit').status_code==200
    assert free in student.get('/student/catalogue').json()['completed_exam_ids']
"""],cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr)
