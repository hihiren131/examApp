"""Isolated auth feature toggle and OTP/CAPTCHA end-to-end API tests."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class SecurityTests(unittest.TestCase):
    def test_security_flags_otp_captcha_and_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp) / 'security.db'}",
                       JWT_SECRET="isolated-security-test-" + "x" * 40,
                       ADMIN_EMAIL="owner@example.com", ADMIN_PASSWORD="owner-local-test-password",
                       FRONTEND_ORIGIN="http://localhost:3000", COOKIE_SECURE="false",
                       SEED_DEMO_USERS="false", SEED_DEMO_EXAM="false",
                       BREVO_API_KEY="", BREVO_SENDER_EMAIL="", TURNSTILE_SITE_KEY="", TURNSTILE_SECRET_KEY="")
            result = subprocess.run([sys.executable, "-c", """
import os, re
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app, SessionLocal, User
from app import security

password = 'owner-local-test-password'
sample = dict(username='student_one', name='Test Student', email='student@example.com',
              phone='9876543210', password='student-local-password', country='IN', state='IN-GJ')
settings = '/admin/security-settings'
flags = '/auth/security-settings'
def update(client, otp, captcha, pw=password):
    return client.put(settings, json=dict(enable_otp=otp, enable_captcha=captcha, password=pw))
def reg(client, **kwargs):
    return client.post('/auth/register', json={**sample, **kwargs})
sent = {}
def fake_post(url, payload, headers):
    if 'brevo.com' in url:
        assert headers['api-key'] == 'fake-test-key'
        code = re.search(r'code is ([0-9]{6})', payload['textContent']).group(1)
        sent[payload['to'][0]['email']] = code
        return {'messageId': 'fake-local-message'}
    token = payload['response']
    return {'success': token != 'bad', 'action': token.split(':')[0],
            'hostname': 'wrong.example' if token.endswith(':wrong') else 'localhost'}
with TestClient(app) as admin, TestClient(app) as guest:
    assert guest.get(flags).json() == dict(enable_otp=False, enable_captcha=False, captcha_site_key='')
    assert guest.get(settings).status_code == 401
    assert update(guest, True, True).status_code == 401
    assert admin.post('/auth/login', json=dict(identifier='owner@example.com', password=password)).status_code == 200
    assert update(admin, True, False).status_code == 409
    assert update(admin, False, True).status_code == 409
    os.environ.update(BREVO_API_KEY='fake-test-key', BREVO_SENDER_EMAIL='sender@example.com',
                      TURNSTILE_SITE_KEY='test-public-site-key', TURNSTILE_SECRET_KEY='test-private-secret')
    assert update(admin, True, False, 'incorrect-password').status_code == 403
    assert update(admin, True, False).status_code == 200
    assert guest.get(flags).json()['enable_otp'] is True
    assert reg(guest).status_code == 400
    with patch.object(security, 'post_json', side_effect=fake_post):
        assert guest.post('/auth/signup-code', json={'email':sample['email']}).status_code == 202
        assert guest.post('/auth/signup-code', json={'email':sample['email']}).status_code == 429
        code = sent[sample['email']]
        with SessionLocal() as db:
            challenge = db.get(security.EmailChallenge, security.challenge_key('signup', sample['email']))
            assert challenge.digest != code and challenge.attempts == 5
        wrong = '000000' if code != '000000' else '111111'
        assert reg(guest, otp=wrong).status_code == 400
        assert reg(guest, otp=code).status_code == 201
        assert reg(guest, otp=code, username='otheruser').status_code == 400
        with SessionLocal() as db:
            row = db.scalar(select(User).where(User.email == sample['email']))
            assert row.email_verified_at is not None
        assert guest.post('/auth/login', json={'identifier':sample['username'],'password':sample['password']}).status_code == 200
        assert guest.get(settings).status_code == 403
        assert update(guest, False, False).status_code == 403
        # Password recovery requires a verified email and invalidates existing sessions.
        assert guest.post('/auth/reset-code', json={'email':sample['email']}).status_code == 202
        reset_code = sent[sample['email']]
        new_password = 'new-local-test-password'
        assert guest.post('/auth/reset-password', json=dict(email=sample['email'],otp=reset_code,password=new_password)).status_code == 200
        assert guest.get('/auth/me').status_code == 401
        assert guest.post('/auth/reset-password', json=dict(email=sample['email'],otp=reset_code,password=new_password)).status_code == 400
        assert guest.post('/auth/login', json={'identifier':sample['username'],'password':new_password}).status_code == 200
        # CAPTCHA on, OTP off: direct API calls cannot bypass CAPTCHA.
        assert update(admin, False, True).status_code == 200
        assert guest.get(flags).json() == dict(enable_otp=False, enable_captcha=True, captcha_site_key='test-public-site-key')
        other = dict(username='student_two', email='other@example.com')
        assert reg(guest, **other).status_code == 400
        assert reg(guest, **other, captcha_token='bad').status_code == 400
        assert reg(guest, **other, captcha_token='signup:wrong').status_code == 400
        assert reg(guest, **other, captcha_token='login:1').status_code == 400
        assert reg(guest, **other, captcha_token='signup:1').status_code == 201
        assert reg(guest, username='student_three', email='another@example.com', captcha_token='signup:1').status_code == 400
        assert guest.post('/auth/login', json={'identifier':sample['username'],'password':new_password}).status_code == 400
        assert guest.post('/auth/login', json={'identifier':sample['username'],'password':new_password,'captcha_token':'login:2'}).status_code == 200
        assert guest.post('/auth/reset-code', json={'email':sample['email']}).status_code == 409
        # Both enabled: separate challenges and purpose-bound verification code.
        assert update(admin, True, True).status_code == 200
        third = dict(username='student_three', email='another@example.com')
        assert guest.post('/auth/signup-code',json={'email':third['email']}).status_code == 400
        assert guest.post('/auth/signup-code',json={'email':third['email'],'captcha_token':'signup_send:3'}).status_code == 202
        assert reg(guest, **third, otp=sent[third['email']]).status_code == 400
        assert reg(guest, **third, otp=sent[third['email']],captcha_token='signup:3').status_code == 201
        assert update(admin, False, False).status_code == 200
        assert guest.get(flags).json()['enable_captcha'] is False
        assert reg(guest,username='student_four',email='four@example.com').status_code == 201
        assert guest.post('/auth/signup-code',json={'email':'four@example.com'}).status_code == 409
        assert 'four@example.com' not in sent
        assert guest.post('/auth/login',json={'identifier':'student_four','password':sample['password']}).status_code == 200
        # Rate limiting stays on with both switches off.
        for i in range(5):
            assert guest.post('/auth/login',json={'identifier':'student_four','password':'wrong'}).status_code == 401
        assert guest.post('/auth/login',json={'identifier':'student_four','password':sample['password']}).status_code == 429
"""], cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
