"""Payment feature flag, adapter contracts, entitlement, and signature invariants.

All provider HTTP calls are mocked. No real payments or network requests.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class PaymentTests(unittest.TestCase):
    def test_checkout_lifecycle_and_admin_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(tmp)/'payments.db'}",
                       JWT_SECRET="payments-test-secret-"+"x"*48,
                       ADMIN_EMAIL="owner@example.com", ADMIN_PASSWORD="admin-test-password",
                       COOKIE_SECURE="false", SEED_DEMO_USERS="false", SEED_DEMO_EXAM="false",
                       FRONTEND_ORIGIN="http://localhost:3000")
            code = r"""
import base64
import hashlib
import hmac
import json
import os
import time
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app,SessionLocal
from app.catalogue import Course,CoursePresentation,CourseExam,ExamCategory,Enrollment
from app.exams import Exam
from app.payments import PROVIDERS,PaymentOrder,PaymentSettings
from sqlalchemy import select

with TestClient(app) as admin,TestClient(app) as student,TestClient(app) as teacher:
    assert admin.post("/auth/login",json={"identifier":"owner@example.com","password":"admin-test-password"}).status_code==200
    for role,client in (("student",student),("teacher",teacher)):
        assert admin.post("/admin/users",json={"email":role+"@example.com","role":role,"password":"user-test-password"}).status_code==201
        assert client.post("/auth/login",json={"identifier":role+"@example.com","password":"user-test-password"}).status_code==200
    settings=admin.get("/admin/payments/settings").json()
    assert settings["is_payment_enabled"] is False and settings["provider"]=="razorpay"
    assert student.get("/admin/payments/settings").status_code==403
    assert student.put("/admin/payments/settings",json={"is_payment_enabled":True,"provider":"razorpay"}).status_code==403
    assert admin.put("/admin/payments/settings",json={"is_payment_enabled":True,"provider":"bogus"}).status_code==422
    assert admin.put("/admin/payments/settings",json={"is_payment_enabled":True,"provider":"razorpay"}).status_code==409
    assert student.get("/payments/settings").json()["is_payment_enabled"] is False

    with SessionLocal() as db:
        category=db.scalar(select(ExamCategory).where(ExamCategory.active.is_(True)).limit(1))
        course=Course(category_id=category.id,title="Premium test set",description="",
                      access_type="paid",published=True,revision=1)
        db.add(course);db.flush()
        course_id=course.id
        db.add(CoursePresentation(course_id=course_id,price_paise=25000,sale_price_paise=19900,
                                  tags=[],highlights=[]))
        exam=Exam(code="premium-fixture-01",title="Premium test",description="",
                  duration_minutes=30,exam_type_code="paid",published=True,revision=1)
        db.add(exam);db.flush()
        eid=exam.id
        db.add(CourseExam(course_id=course_id,exam_id=eid,position=1))
        db.commit()
    path=f"/student/payments/courses/{course_id}/checkout"
    assert student.post(path).status_code==403
    assert student.post(f"/student/exams/{eid}/start",json={"agreed":True}).status_code==403

    with patch.object(PROVIDERS["razorpay"],"ready",return_value=True),patch.object(
            PROVIDERS["razorpay"],"create_order",return_value=(
              "order_test_1",{"checkout":"razorpay","key_id":"rzp_test_key","order_id":"order_test_1"})):
        assert admin.put("/admin/payments/settings",json={"is_payment_enabled":True,"provider":"razorpay"}).status_code==200
        assert student.get("/payments/settings").json()["is_payment_enabled"] is True
        assert teacher.post(path).status_code==403
        created=student.post(path)
        assert created.status_code==200,created.text
        order=created.json()
        assert order["amount_paise"]==19900 and order["checkout"]["checkout"]=="razorpay"
        oid=order["payment_id"]
        assert student.get(f"/student/payments/{oid}").json()["status"]=="pending"
        assert student.get(f"/student/payments/courses/{course_id}/latest").json()=={"payment_id":oid,"status":"pending"}
        assert student.post(path).status_code==409
        assert teacher.get(f"/student/payments/courses/{course_id}/latest").status_code==403
        assert admin.get(f"/student/payments/{oid}").status_code==403
        with patch.object(PROVIDERS["razorpay"],"verify",return_value=(False,None)):
            assert student.post(f"/student/payments/{oid}/confirm",json={}).json()["status"]=="pending"
        with patch.object(PROVIDERS["razorpay"],"verify",return_value=(True,"pay_test")):
            response=student.post(f"/student/payments/{oid}/confirm",json={})
            assert response.status_code==200,response.text
            assert response.json()["status"]=="paid"
            assert student.post(f"/student/payments/{oid}/confirm",json={}).json()["status"]=="paid"
        assert student.get("/student/catalogue").json()["enrolled_ids"]==[course_id]
        premium=next(e for e in student.get("/student/exams").json() if e["id"]==eid)
        assert premium["access_granted"] is True
        assert student.post(f"/student/exams/{eid}/start",json={"agreed":True}).status_code==409
        assert student.post(path).status_code==409
        assert student.get(f"/student/payments/courses/{course_id}/latest").json()["payment_id"] is None
        assert admin.put("/admin/payments/settings",json={"is_payment_enabled":False,"provider":"cashfree"}).status_code==200
        assert student.get("/payments/settings").json()["is_payment_enabled"] is False
        assert student.get("/student/catalogue").json()["enrolled_ids"]==[course_id]
    with SessionLocal() as db:
        assert db.get(Enrollment,(course_id, db.scalar(select(PaymentOrder.student_id).where(PaymentOrder.id==oid)))) is not None
        assert db.get(PaymentSettings,1).is_payment_enabled is False
        assert db.scalar(select(PaymentOrder).where(PaymentOrder.id==oid)).provider_payment_id=="pay_test"

    # Verify the actual HMAC webhook parsers, without contacting the providers.
    razor=PROVIDERS["razorpay"]
    payload=json.dumps({"event":"payment.captured","payload":{"payment":{"entity":{"order_id":"order_test_1"}}}}).encode()
    with patch.dict(os.environ,{"RAZORPAY_WEBHOOK_SECRET":"webhook-fixture-secret"}):
        signature=hmac.new(b"webhook-fixture-secret",payload,hashlib.sha256).hexdigest()
        assert razor.webhook(payload,{"x-razorpay-signature":signature})=="order_test_1"
        try:razor.webhook(payload,{"x-razorpay-signature":"invalid"})
        except Exception as exc:assert exc.status_code==400
        else:raise AssertionError("Bad webhook signature accepted")

    cashfree=PROVIDERS["cashfree"]
    payload=json.dumps({"type":"PAYMENT_SUCCESS_WEBHOOK","data":{"order":{"order_id":"order_test_2"}}}).encode()
    timestamp=str(int(time.time()))
    with patch.dict(os.environ,{"CASHFREE_CLIENT_SECRET":"cashfree-fixture-secret"}):
        signature=base64.b64encode(hmac.new(b"cashfree-fixture-secret",timestamp.encode()+payload,hashlib.sha256).digest()).decode()
        assert cashfree.webhook(payload,{"x-webhook-timestamp":timestamp,"x-webhook-signature":signature})=="order_test_2"
        try:cashfree.webhook(payload,{"x-webhook-timestamp":timestamp,"x-webhook-signature":"invalid"})
        except Exception as exc:assert exc.status_code==400
        else:raise AssertionError("Bad Cashfree webhook signature accepted")
"""
            completed = subprocess.run([sys.executable,"-c",code],env=env,cwd=str(Path(__file__).resolve().parents[1]),
                                      capture_output=True,text=True,timeout=75)
            self.assertEqual(completed.returncode,0,completed.stdout+"\n"+completed.stderr)


if __name__=="__main__":
    unittest.main()
