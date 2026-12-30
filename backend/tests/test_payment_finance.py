"""Financial controls: balanced ledger, refunds, support, disputes and review-only settlement evidence."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class FinanceControlsTests(unittest.TestCase):
    def test_financial_records_are_balanced_and_never_self_attested(self):
        with tempfile.TemporaryDirectory() as temp:
            env=dict(os.environ,DATABASE_URL=f"sqlite:///{Path(temp)/'finance.db'}",
                     JWT_SECRET="finance-test-only-"+("x"*48),
                     ADMIN_EMAIL="owner@example.com",ADMIN_PASSWORD="admin-test-password",
                     COOKIE_SECURE="false",SEED_DEMO_EXAM="false",SEED_DEMO_USERS="false",
                     FRONTEND_ORIGIN="http://localhost:3000",
                     RAZORPAY_KEY_ID="rzp_test_fixture",RAZORPAY_KEY_SECRET="fake_test_secret",
                     RAZORPAY_WEBHOOK_SECRET="fake_webhook_secret")
            source=r"""
from unittest.mock import patch
from sqlalchemy import select,func
from fastapi.testclient import TestClient
from app.main import app,SessionLocal
from app.catalogue import Course,CoursePresentation,ExamCategory,Enrollment
from app.payments import PROVIDERS
from app.payment_finance import (FinanceJournal,FinancePosting,PaymentRefund,
    PaymentAudit,PaymentOutbox,PaymentDispute,SettlementEntry,PaymentSupportCase,PaymentAlert,
    balance_journal,run_finance_checks)

with TestClient(app) as admin,TestClient(app) as student:
    assert admin.post("/auth/login",json={"identifier":"owner@example.com","password":"admin-test-password"}).status_code==200
    assert admin.post("/admin/users",json={"email":"student@example.com","role":"student","password":"student-password"}).status_code==201
    assert student.post("/auth/login",json={"identifier":"student@example.com","password":"student-password"}).status_code==200
    with SessionLocal() as db:
        cat=db.scalar(select(ExamCategory).where(ExamCategory.active.is_(True)).limit(1))
        course=Course(category_id=cat.id,title="Paid set",description="",access_type="paid",
                      published=True,revision=1)
        db.add(course);db.flush();course_id=course.id
        db.add(CoursePresentation(course_id=course_id,price_paise=20000,
                                  tags=[],highlights=[]))
        db.commit()
    provider=PROVIDERS["razorpay"]
    with patch.object(provider,"ready",return_value=True),patch.object(
            provider,"create_order",return_value=("order_test",{"checkout":"razorpay",
                                      "order_id":"order_test","key_id":"test_key"})):
        assert admin.put("/admin/payments/settings",json={"is_payment_enabled":True,
                    "provider":"razorpay"}).status_code==200
        response=student.post(f"/student/payments/courses/{course_id}/checkout",
                              headers={"Idempotency-Key":"finance_key_test_001"})
        assert response.status_code==200,response.text
        oid=response.json()["payment_id"]
        with patch.object(provider,"verify",return_value=(True,"pay_test")):
            confirmed=student.post(f"/student/payments/{oid}/confirm",json={})
            assert confirmed.status_code==200,confirmed.text
            assert confirmed.json()["status"]=="paid"
            student.post(f"/student/payments/{oid}/confirm",json={})
        with SessionLocal() as db:
            journal=db.scalar(select(FinanceJournal).where(FinanceJournal.source_type=="capture"))
            assert journal.source_id==oid
            postings=list(db.scalars(select(FinancePosting).where(FinancePosting.journal_id==journal.id)))
            assert sum(p.amount_paise for p in postings if p.side=="debit")==20000
            assert sum(p.amount_paise for p in postings if p.side=="credit")==20000
            assert db.scalar(select(func.count()).select_from(FinanceJournal))==1
            assert db.scalar(select(func.count()).select_from(Enrollment))==1
            assert db.scalar(select(func.count()).select_from(PaymentOutbox))==1
            try:
                balance_journal(db,db.get(__import__('app.payments',fromlist=['PaymentOrder']).PaymentOrder,oid),
                                "bad","a","unbalanced",[("cash","debit",100)])
            except ValueError:pass
            else:raise AssertionError("Unbalanced entries were allowed")

    journals=admin.get("/admin/payments/journals")
    assert journals.status_code==200,journals.text
    assert journals.json()[0]["balanced"] is True
    assert student.get("/admin/payments/journals").status_code==403
    assert student.get("/admin/payments/finance").status_code==403
    assert student.post(f"/admin/payments/orders/{oid}/refunds",json={
        "amount_paise":5000,"provider_refund_id":"rf_123","reference":"refund_1234",
        "reason":"Student requested refund"}).status_code==403

    refund_payload={"amount_paise":5000,"provider_refund_id":"rf_123",
                    "reference":"refund_1234","reason":"Student requested refund"}
    refund=admin.post(f"/admin/payments/orders/{oid}/refunds",json=refund_payload)
    assert refund.status_code==200,refund.text
    rid=refund.json()["id"]
    assert admin.post(f"/admin/payments/orders/{oid}/refunds",json=refund_payload).json()["id"]==rid
    assert admin.post(f"/admin/payments/orders/{oid}/refunds",json={
        **refund_payload,"amount_paise":10000}).status_code==409
    assert admin.post(f"/admin/payments/orders/{oid}/refunds",json={
        "amount_paise":20000,"provider_refund_id":"rf_other","reference":"refund_other",
        "reason":"Duplicate excess refund"}).status_code==409

    with patch("app.payment_finance.request_json",return_value={
        "id":"rf_123","payment_id":"pay_test","amount":5000,"status":"processed"}):
        check=admin.post("/admin/payments/refunds/"+rid+"/verify")
        assert check.status_code==200,check.text
        assert check.json()["status"]=="succeeded"
        assert admin.post("/admin/payments/refunds/"+rid+"/verify").json()["status"]=="succeeded"
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(FinanceJournal))==2
        refund_journal=db.scalar(select(FinanceJournal).where(FinanceJournal.source_type=="refund"))
        postings=list(db.scalars(select(FinancePosting).where(FinancePosting.journal_id==refund_journal.id)))
        assert sum(p.amount_paise for p in postings if p.side=="debit")==5000
        assert sum(p.amount_paise for p in postings if p.side=="credit")==5000
        assert db.scalar(select(func.count()).select_from(PaymentOutbox))==2

    dispute=admin.post(f"/admin/payments/orders/{oid}/disputes",json={
        "provider_dispute_id":"disp_1","amount_paise":2000,"note":"Dispute dashboard"})
    assert dispute.status_code==200,dispute.text
    assert dispute.json()["status"]=="reported_unverified"
    assert admin.post(f"/admin/payments/orders/{oid}/disputes",json={
        "provider_dispute_id":"disp_1","amount_paise":2000,"note":"Duplicate"}).status_code==200

    settlement={"provider":"razorpay","external_reference":"settle_payment_1",
        "entry_type":"payment","payment_order_id":oid,"gross_paise":20000,
        "fee_paise":200,"tax_paise":36,"net_paise":19764,
        "settlement_reference":"settle_001"}
    assert admin.post("/admin/payments/settlements",json={**settlement,
        "net_paise":18000}).status_code==422
    saved=admin.post("/admin/payments/settlements",json=settlement)
    assert saved.status_code==200,saved.text
    assert saved.json()["status"]=="unverified"
    assert admin.post("/admin/payments/settlements",json=settlement).json()["id"]==saved.json()["id"]
    assert admin.post("/admin/payments/settlements",json={
        **settlement,"fee_paise":100,"net_paise":19864}).status_code==409

    history=student.get("/student/finance/history")
    assert history.status_code==200,history.text
    assert len(history.json())==1 and history.json()[0]["id"]==oid
    assert history.json()[0]["refunds"][0]["status"]=="succeeded"
    assert admin.get("/student/finance/history").status_code==403

    support=student.post(f"/student/payments/{oid}/support",json={
        "description":"Paid but checkout page was closed before returning."})
    assert support.status_code==200,support.text
    case_id=support.json()["case_id"]
    assert student.get("/admin/payments/support").status_code==403
    assert admin.get("/admin/payments/support").status_code==200
    assert admin.put(f"/admin/payments/support/{case_id}",json={
        "status":"resolved"}).json()["status"]=="resolved"
    assert admin.get(f"/admin/payments/orders/{oid}/audit").status_code==200
    assert student.get(f"/admin/payments/orders/{oid}/audit").status_code==403
    overview=admin.get("/admin/payments/finance")
    assert overview.status_code==200,overview.text
    data=overview.json()
    assert len(data["refunds"])==1 and len(data["disputes"])==1
    assert len(data["settlements"])==1 and len(data["alerts"])>=2
    aid=data["alerts"][0]["id"]
    assert admin.post(f"/admin/payments/alerts/{aid}/acknowledge").json()["status"]=="acknowledged"
"""
            completed=subprocess.run([sys.executable,"-c",source],
                                     env=env,cwd=str(Path(__file__).resolve().parents[1]),
                                     capture_output=True,text=True,timeout=100)
            self.assertEqual(completed.returncode,0,completed.stdout+"\n"+completed.stderr)


if __name__=="__main__":
    unittest.main()
