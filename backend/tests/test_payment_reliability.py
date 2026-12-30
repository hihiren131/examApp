"""Payment reliability: idempotency, durable inbox, recovery and transition rules."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class PaymentReliabilityTests(unittest.TestCase):
    def test_idempotent_order_and_reconciliation(self):
        with tempfile.TemporaryDirectory() as temp:
            env=dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp)/'reliability.db'}",
                     JWT_SECRET="payment-reliability-test-"+"x"*50,
                     ADMIN_EMAIL="owner@example.com",ADMIN_PASSWORD="admin-test-password",
                     COOKIE_SECURE="false",SEED_DEMO_EXAM="false",SEED_DEMO_USERS="false",
                     FRONTEND_ORIGIN="http://localhost:3000")
            code=r"""
import hashlib,hmac,json
from datetime import timedelta
from unittest.mock import patch
from sqlalchemy import select,func
from fastapi.testclient import TestClient
from app.main import app,SessionLocal
from app.catalogue import Course,CoursePresentation,ExamCategory,Enrollment
from app.payments import (PaymentOrder,PaymentTransition,PaymentWebhookEvent,
    PROVIDERS,transition,reconcile_due,utcnow)

with TestClient(app) as admin,TestClient(app) as student:
    assert admin.post("/auth/login",json={"identifier":"owner@example.com","password":"admin-test-password"}).status_code==200
    assert admin.post("/admin/users",json={"email":"student@example.com","role":"student","password":"student-password"}).status_code==201
    assert student.post("/auth/login",json={"identifier":"student@example.com","password":"student-password"}).status_code==200
    with SessionLocal() as db:
        cat=db.scalar(select(ExamCategory).where(ExamCategory.active.is_(True)).limit(1))
        course=Course(category_id=cat.id,title="Paid test set",description="",
                      access_type="paid",published=True,revision=1)
        db.add(course);db.flush();cid=course.id
        db.add(CoursePresentation(course_id=cid,price_paise=20000,
                                  sale_price_paise=None,tags=[],highlights=[]))
        db.commit()
    provider=PROVIDERS["razorpay"]
    with patch.object(provider,"ready",return_value=True),patch.object(
          provider,"create_order",return_value=("order_123",{"checkout":"razorpay",
                                            "order_id":"order_123","key_id":"rzp_test_fixture"})),patch.object(
          provider,"resume",return_value={"checkout":"razorpay",
                                             "order_id":"order_123","key_id":"rzp_test_fixture"}):
        enabled=admin.put("/admin/payments/settings",json={
            "is_payment_enabled":True,"provider":"razorpay"})
        assert enabled.status_code==200,enabled.text
        endpoint=f"/student/payments/courses/{cid}/checkout"
        key="idem_key_for_same_student_001"
        headers={"Idempotency-Key":key}
        initial=student.post(endpoint,headers=headers)
        assert initial.status_code==200,initial.text
        assert admin.get("/admin/payments/orders").status_code==200
        assert student.get("/admin/payments/orders").status_code==403
        assert student.post("/admin/payments/orders/"+initial.json()["payment_id"]+"/reconcile").status_code==403
        assert student.post(endpoint,headers=headers).json()==initial.json()
        assert student.post(endpoint,headers={"Idempotency-Key":"another_valid_key_001"}).status_code==409
        payment_id=initial.json()["payment_id"]
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(PaymentOrder))==1
            assert db.scalar(select(func.count()).select_from(PaymentTransition))==1
            assert db.get(PaymentOrder,payment_id).request_key==key
        payload=json.dumps({"event":"payment.captured","payload":{
            "payment":{"entity":{"order_id":"order_123"}}}}).encode()
        with patch.dict(__import__('os').environ,{"RAZORPAY_WEBHOOK_SECRET":"webhook-fixture"}):
            signature=hmac.new(b"webhook-fixture",payload,hashlib.sha256).hexdigest()
            webhook="/payments/webhooks/razorpay"
            h={"x-razorpay-signature":signature,"x-razorpay-event-id":"event-0001"}
            assert student.post(webhook,data=payload,headers=h).status_code==200
            assert student.post(webhook,data=payload,headers=h).status_code==200
            assert student.post(webhook,data=payload,headers={
                "x-razorpay-signature":"wrong","x-razorpay-event-id":"bad"}).status_code==400
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(PaymentWebhookEvent))==1
            assert db.get(PaymentOrder,payment_id).status=="pending"
        with patch.object(provider,"verify",return_value=(False,None)):
            reconcile_due()
        with SessionLocal() as db:
            assert db.get(PaymentOrder,payment_id).status=="pending"
            event=db.scalar(select(PaymentWebhookEvent));event.next_attempt_at=utcnow()-timedelta(seconds=1)
            order=db.get(PaymentOrder,payment_id);order.next_check_at=utcnow()-timedelta(seconds=1)
            db.commit()
        with patch.object(provider,"verify",return_value=(True,"pay_unique")):
            reconcile_due()
            reconcile_due()
        with SessionLocal() as db:
            assert db.get(PaymentOrder,payment_id).status=="paid"
            assert db.scalar(select(func.count()).select_from(Enrollment))==1
            assert db.scalar(select(func.count()).select_from(PaymentTransition))==2
            assert db.scalar(select(PaymentWebhookEvent).limit(1)).status=="processed"
        assert student.get(f"/student/payments/{payment_id}").json()["status"]=="paid"
        assert student.post(endpoint,headers=headers).status_code==409
        # Even a correctly authenticated old webhook must not roll back PAID.
        with patch.dict(__import__('os').environ,{"RAZORPAY_WEBHOOK_SECRET":"webhook-fixture"}):
            stale=json.dumps({"event":"order.paid","payload":{
                "order":{"entity":{"id":"order_123"}}}}).encode()
            h={"x-razorpay-signature":hmac.new(b"webhook-fixture",stale,hashlib.sha256).hexdigest(),
               "x-razorpay-event-id":"event-0002"}
            assert student.post(webhook,data=stale,headers=h).status_code==200
        reconcile_due()
        with SessionLocal() as db:
            assert db.get(PaymentOrder,payment_id).status=="paid"
            assert db.scalar(select(func.count()).select_from(Enrollment))==1
            assert db.scalar(select(func.count()).select_from(PaymentTransition))==2
            try:
                transition(db,db.get(PaymentOrder,payment_id),"pending","illegal")
            except RuntimeError:pass
            else:raise AssertionError("State machine allowed paid -> pending")

    # Simulate provider create timeout after external order was actually created.
    with SessionLocal() as db:
        cat=db.scalar(select(ExamCategory).where(ExamCategory.active.is_(True)).limit(1))
        second=Course(category_id=cat.id,title="Unknown payment order",description="",
                      access_type="paid",published=True,revision=1)
        db.add(second);db.flush()
        second_id=second.id
        db.add(CoursePresentation(course_id=second_id,price_paise=25000,tags=[],highlights=[]))
        db.commit()
    with patch.object(provider,"ready",return_value=True),patch.object(
         provider,"create_order",side_effect=RuntimeError("provider timeout")) as create:
        reply=student.post(f"/student/payments/courses/{second_id}/checkout",
             headers={"Idempotency-Key":"timeout_request_key_001"})
        assert reply.status_code==502,reply.text
        assert create.call_count==1
    with SessionLocal() as db:
        lost=db.scalar(select(PaymentOrder).where(PaymentOrder.course_id==second_id))
        assert lost.status=="initiated" and lost.provider_order_id is None
        lost.next_check_at=utcnow()-timedelta(seconds=1)
        db.commit()
    with patch.object(provider,"recover_order",return_value="order_lost"),patch.object(
         provider,"verify",return_value=(False,None)):
        reconcile_due()
    with SessionLocal() as db:
        lost=db.scalar(select(PaymentOrder).where(PaymentOrder.course_id==second_id))
        assert lost.status=="pending" and lost.provider_order_id=="order_lost"
        assert db.scalar(select(func.count()).select_from(Enrollment))==1
        lost.next_check_at=utcnow()-timedelta(seconds=1)
        db.commit()
    with patch.object(provider,"verify",return_value=(True,"pay_recovered")):
        reconcile_due()
    with SessionLocal() as db:
        lost=db.scalar(select(PaymentOrder).where(PaymentOrder.course_id==second_id))
        assert lost.status=="paid"
        assert db.scalar(select(func.count()).select_from(Enrollment))==2
"""
            p=subprocess.run([sys.executable,"-c",code],env=env,
                             cwd=str(Path(__file__).resolve().parents[1]),
                             capture_output=True,text=True,timeout=90)
            self.assertEqual(p.returncode,0,p.stdout+"\n"+p.stderr)


if __name__=="__main__":
    unittest.main()
