"""Opt-in synthetic exam workflow for a dedicated TEST deployment.

Creates a unique published exam and unique student accounts each run, via the
normal admin APIs. Retains all data for inspection. Never target live users.
Stdlib only; passwords are prompted or passed via environment, never printed.
"""
import argparse
import concurrent.futures
import getpass
import http.cookiejar
import json
import math
import os
import secrets
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


class Client:
    def __init__(self, origin):
        self.origin = origin
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.timings = []

    def req(self, method, route, data=None, expected=200):
        headers = {"Accept": "application/json", "Origin": self.origin}
        body = None
        if data is not None:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        start = time.monotonic()
        try:
            request = urllib.request.Request(self.origin + "/api" + route, data=body,
                                             headers=headers, method=method)
            with self.opener.open(request, timeout=90) as response:
                if response.status != expected:
                    raise RuntimeError(f"{method} {route}: expected {expected}, got {response.status}")
                return json.load(response)
        except urllib.error.HTTPError as error:
            # Route and status only; never print auth material or answer keys.
            raise RuntimeError(f"{method} {route}: HTTP {error.code}") from None
        finally:
            self.timings.append((method + " " + route.split("/")[-1], time.monotonic() - start))

    def login(self, identifier, password, role):
        result = self.req("POST", "/auth/login",
                          {"identifier": identifier, "password": password, "role": role})
        assert result["role"] == role


def question(i):
    multiple = i % 2 == 0
    return {"prompt": f"Synthetic load test question {i}", "kind": "multiple" if multiple else "single",
            "positive_marks": 1, "negative_marks": 0.25, "options": [
                {"label": "Choice A", "is_correct": True},
                {"label": "Choice B", "is_correct": multiple},
                {"label": "Choice C", "is_correct": False},
            ], "explanation": "Synthetic test answer."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Frontend origin (HTTPS or loopback HTTP)")
    parser.add_argument("--users", type=int, choices=(1, 5, 10, 25, 50, 100), default=10)
    parser.add_argument("--questions", type=int, default=10)
    parser.add_argument("--think-seconds", type=float, default=0.5)
    parser.add_argument("--admin", required=True, help="Admin username or email")
    parser.add_argument("--confirm-test-environment", action="store_true",
                        help="Required: agree to create persistent synthetic records")
    args = parser.parse_args()
    origin = args.url.rstrip("/")
    url = urllib.parse.urlsplit(origin)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username or url.password
            or url.path or url.query or url.fragment
            or (url.scheme == "http" and url.hostname not in ("localhost", "127.0.0.1", "::1"))):
        parser.error("Use an HTTPS frontend origin, or loopback HTTP for local tests.")
    if not args.confirm_test_environment:
        parser.error("This creates persistent test accounts/exams. Confirm a dedicated test deployment.")
    if not 1 <= args.questions <= 150 or not 0 <= args.think_seconds <= 60:
        parser.error("Questions must be 1–150; think time must be 0–60 seconds.")

    admin_password = os.getenv("LOAD_TEST_ADMIN_PASSWORD") or getpass.getpass("Test admin password: ")
    admin = Client(origin)
    admin.login(args.admin, admin_password, "admin")
    admin_password = None
    subjects = admin.req("GET", "/staff/subjects")
    run_id = secrets.token_hex(4)
    category = next(c for c in admin.req("GET", "/staff/exam-setup")["categories"] if c["active"])
    draft = admin.req("POST", "/staff/exams", {
        "category_id": category["id"],
        "title": f"Synthetic load test {run_id}", "description": "Testing only; not a real exam.",
        "duration_minutes": 120, "sections": [{"subject_id": subjects[0]["id"],
            "questions": [question(i) for i in range(1, args.questions + 1)]}]}, expected=201)
    eid = draft["id"]
    admin.req("POST", f"/staff/exams/{eid}/publish", {"revision": draft["revision"]})
    print(f"Creating {args.users} synthetic accounts and exam {eid} (run {run_id}).", flush=True)
    accounts = []
    for i in range(args.users):
        username = f"load-{run_id}-{i+1}"
        password = secrets.token_urlsafe(20)
        admin.req("POST", "/admin/users", {"username": username, "email": username + "@example.com",
                                           "password": password, "role": "student"}, expected=201)
        accounts.append((username, password))

    gate = threading.Barrier(args.users)
    def student(account):
        client = Client(origin)
        try:
            gate.wait(timeout=30)
            client.login(*account, "student")
            listing = client.req("GET", "/student/exams")
            assert any(row["id"] == eid and row["status"] == "available" for row in listing)
            attempt = client.req("POST", f"/student/exams/{eid}/start", {"agreed": True})
            path = f"/student/attempts/{attempt['id']}"
            for q in attempt["sections"][0]["questions"]:
                assert "correct_option_ids" not in q
                selected = [option["id"] for option in q["options"][:(2 if q["kind"] == "multiple" else 1)]]
                result = client.req("POST", path + "/response",
                                    {"question_id": q["id"], "selected_option_ids": selected})
                assert result["status"] == "in_progress"
                time.sleep(args.think_seconds)
            state = client.req("GET", path)
            assert state["id"] == attempt["id"]
            result = client.req("POST", path + "/submit")
            assert result["status"] == "submitted" and result["score"] == args.questions
            client.req("POST", "/auth/logout")
            return True, client.timings, None
        except Exception as exc:
            message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            return False, client.timings, message

    start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.users) as executor:
        results = list(executor.map(student, accounts))
    elapsed = time.monotonic() - start
    successful = sum(ok for ok, _, _ in results)
    timings = sorted(t for _, samples, _ in results for _, t in samples)
    p95 = timings[max(0, math.ceil(len(timings) * 0.95) - 1)] if timings else 0
    print(f"Completed: {successful}/{args.users}; elapsed {elapsed:.2f}s; requests {len(timings)}")
    if timings:
        print(f"Latency: median {statistics.median(timings):.3f}s, p95 {p95:.3f}s, max {max(timings):.3f}s")
    for ok, _, error in results:
        if not ok:
            print("Failed workflow:", error)
    print("Synthetic exam/accounts/attempts remain in the test database. Back up or reset only this test environment when done.")
    return 0 if successful == args.users else 1


if __name__ == "__main__":
    sys.exit(main())
