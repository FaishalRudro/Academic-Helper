"""
Locust load test for Academic Helper's hottest real endpoints.

Usage (headless, prints a summary table at the end):

    cd backend
    .venv/bin/locust -f scripts/loadtest.py --host http://localhost:8000 \\
        --users 20 --spawn-rate 5 --run-time 60s --headless \\
        --csv scripts/loadtest_results

Or with the web UI:

    .venv/bin/locust -f scripts/loadtest.py --host http://localhost:8000
    # then open http://localhost:8089

Env vars:
    LOAD_TEST_EMAIL / LOAD_TEST_PASSWORD  — an existing verified account to
        log in with (defaults to the dev super-admin from .env). Each
        simulated user logs in once and reuses the JWT for subsequent
        requests, same as the real frontend.
    LOAD_TEST_HIT_CHAT=1 — also exercise POST /api/v1/chat (default: off).
        Off by default because chat calls a real LLM (Gemini) per request —
        turning this on will consume real API quota/cost proportional to
        --users and --run-time. Keep --users small if you enable it.
"""
import os
import random
from locust import HttpUser, task, between


EMAIL = os.environ.get("LOAD_TEST_EMAIL", "admin@example.com")
PASSWORD = os.environ.get("LOAD_TEST_PASSWORD", "AdminTest1234!")
HIT_CHAT = os.environ.get("LOAD_TEST_HIT_CHAT") == "1"

SAMPLE_QUERIES = [
    "photosynthesis কি?",
    "What is Newton's second law?",
    "বাংলাদেশের মুক্তিযুদ্ধ কবে শুরু হয়?",
]


class AcademicHelperUser(HttpUser):
    wait_time = between(1, 3)
    token = None

    def on_start(self):
        resp = self.client.post(
            "/api/v1/auth/login",
            json={"email": EMAIL, "password": PASSWORD},
            name="/api/v1/auth/login",
        )
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")

    @property
    def _auth_headers(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @task(10)
    def health(self):
        self.client.get("/api/v1/health", name="/api/v1/health")

    @task(5)
    def list_subjects(self):
        if not self.token:
            return
        self.client.get("/api/v1/subjects", headers=self._auth_headers, name="/api/v1/subjects")

    @task(1)
    def chat(self):
        if not (self.token and HIT_CHAT):
            return
        self.client.post(
            "/api/v1/chat",
            json={"query": random.choice(SAMPLE_QUERIES), "top_k": 5},
            headers=self._auth_headers,
            name="/api/v1/chat",
            timeout=60,
        )
