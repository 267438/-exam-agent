"""Real isolated Next.js -> FastAPI -> PostgreSQL; only a local fake vendor.

Requires a frontend production build and explicit TEST_DATABASE_URL bootstrap.
All accounts/content are invented. No production services/files are consulted.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from threading import Event, Lock, Thread
import time
import unittest

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"
sys.path.insert(0, str(BACKEND))
os.environ.update(DATABASE_URL="sqlite://", APP_ENV="production",
    AUTH_SECRET_KEY="synthetic-bff-postgresql-secret", LLM_API_KEY="local-fake-only",
    LLM_BASE_URL="http://127.0.0.1:1", REVIEW_LLM_API_KEY="",
    REVIEW_LLM_BASE_URL="", REVIEW_LLM_MODEL_NAME="", PASSWORD_PBKDF2_ITERATIONS="600000")

import httpx
from sqlalchemy import select, text
from app.services.security import hash_password
from scripts import postgresql_migration as migration
from tests.postgresql_fixture import temporary_postgresql, upgrade, application_role
from tests.test_postgresql_migration import create_source, make_row
from tests.test_custom_course_validate import make_outline


def unused_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def service_process(command, cwd, environment, log_path):
    with log_path.open("wb") as log:
        process = subprocess.Popen(command, cwd=cwd, env=environment,
            stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            diagnostic = os.environ.get("BFF_DIAGNOSTIC_DIR")
            if diagnostic:
                log.flush()
                shutil.copyfile(log_path, Path(diagnostic) / log_path.name)


def wait_ready(process, url):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Isolated test service failed to start")
        try:
            if httpx.get(url, timeout=1, trust_env=False).status_code in (200, 401):
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise RuntimeError("Isolated test service readiness timeout")


class FakeVendor:
    """A local OpenAI-compatible endpoint; never forwards model traffic."""
    def __init__(self):
        self.gate = Event()
        self.stream_finished = Event()
        self.lock = Lock()
        self.calls = 0
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with provider.lock:
                    provider.calls += 1
                if not provider.gate.wait(timeout=20):
                    self.send_error(504)
                    return
                usage = {"prompt_tokens": 4, "completion_tokens": 6, "total_tokens": 10}
                base = {"id": "synthetic-completion", "created": int(time.time()), "model": "mock"}
                if payload.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    def emit(value):
                        self.wfile.write(("data: " + json.dumps(value) + "\n\n").encode())
                        self.wfile.flush()
                    emit({**base, "object": "chat.completion.chunk", "choices": [
                        {"index": 0, "delta": {"role": "assistant", "content": "synthetic first"}, "finish_reason": None}]})
                    time.sleep(0.4)
                    emit({**base, "object": "chat.completion.chunk", "choices": [
                        {"index": 0, "delta": {"content": " second"}, "finish_reason": "stop"}]})
                    # Duplicate usage tails must produce exactly one ledger event.
                    for _ in range(2):
                        emit({**base, "object": "chat.completion.chunk", "choices": [], "usage": usage})
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    provider.stream_finished.set()
                else:
                    body = json.dumps({**base, "object": "chat.completion", "usage": usage,
                        "choices": [{"index": 0, "finish_reason": "stop", "message": {
                            "role": "assistant", "content": json.dumps(make_outline(), ensure_ascii=False)}}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_args):
        self.gate.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)


class PostgreSQLBFFTests(unittest.TestCase):
    def setUp(self):
        if not (FRONTEND / ".next" / "BUILD_ID").is_file():
            raise RuntimeError("Run the frontend production build before the BFF regression")
        node = os.environ.get("NODE_BINARY") or shutil.which("node")
        if not node:
            raise RuntimeError("Node binary required for the BFF regression")
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory(prefix="pg-bff-")))
        self.source = folder / "synthetic.db"
        self.password = "Invented-bff-test-password"
        self.password_hash = hash_password(self.password)
        rows = {table.name: [] for table in migration.TABLES}
        rows["users"] = [make_row("users", id=uid, display_name=uid,
            password_hash=self.password_hash, is_active=1, is_platform_admin=0,
            monthly_token_quota=1000000, token_used_month=0, token_usage_month="2026-10")
            for uid in ("fixture-owner", "fixture-other")]
        rows["custom_course"] = [make_row("custom_course", id=10, status="draft",
            user_id="fixture-other", outline=json.dumps(make_outline()))]
        create_source(self.source, rows)
        self.source_hash = migration.file_sha256(self.source)
        self.engine = self.stack.enter_context(temporary_postgresql())
        upgrade(self.engine)
        report = migration.migrate(self.source, self.engine, dry_run=False)
        migration.verify(self.source, self.engine, baseline_report=report)
        role_engine = self.stack.enter_context(application_role(self.engine))
        self.role = role_engine.url.username
        self.vendor = self.stack.enter_context(FakeVendor())
        backend_port, frontend_port = unused_port(), unused_port()
        while frontend_port == backend_port:
            frontend_port = unused_port()
        backend_url = f"http://127.0.0.1:{backend_port}"
        self.frontend_url = f"http://127.0.0.1:{frontend_port}"
        environment = {**os.environ, "DATABASE_URL": role_engine.url.render_as_string(hide_password=False),
            "APP_ENV": "production", "NODE_ENV": "production", "BACKEND_URL": backend_url,
            "SESSION_COOKIE_SECURE": "false", "LLM_MODEL_NAME": "mock",
            "LLM_BASE_URL": f"http://127.0.0.1:{self.vendor.server.server_port}/v1",
            "DB_POOL_SIZE": "5", "DB_MAX_OVERFLOW": "5", "REGISTRATION_OPEN": "false"}
        backend = self.stack.enter_context(service_process([
            sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
            "--port", str(backend_port), "--workers", "1"], BACKEND, environment, folder / "backend.log"))
        wait_ready(backend, backend_url + "/api/auth/config")
        frontend = self.stack.enter_context(service_process([
            node, str(FRONTEND / "node_modules/next/dist/bin/next"), "start",
            "--hostname", "127.0.0.1", "--port", str(frontend_port)],
            FRONTEND, environment, folder / "frontend.log"))
        wait_ready(frontend, self.frontend_url + "/api/auth/me")
        self.client = self.stack.enter_context(httpx.Client(base_url=self.frontend_url,
            timeout=30, trust_env=False, follow_redirects=True))
        self.other = self.stack.enter_context(httpx.Client(base_url=self.frontend_url,
            timeout=30, trust_env=False, follow_redirects=True))

    def login(self, client, uid):
        response = client.post("/api/auth/login", json={"username": uid, "password": self.password})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("token", response.json())
        cookie = response.headers.get("set-cookie", "").lower()
        self.assertTrue("httponly" in cookie and "samesite=lax" in cookie and "max-age=" in cookie)
        self.assertNotIn("; secure", cookie)

    def digest(self):
        with self.engine.connect() as connection:
            return migration.summarize(migration._target_rows(connection))

    def activity(self):
        with self.engine.connect() as connection:
            return tuple(connection.execute(text("""SELECT count(*),
                count(*) FILTER (WHERE state LIKE 'idle in transaction%'),
                count(*) FILTER (WHERE wait_event_type='Lock')
                FROM pg_stat_activity WHERE datname=current_database() AND usename=:role"""),
                {"role": self.role}).one())

    def test_real_bff_auth_readonly_sse_and_delayed_generation(self):
        self.assertEqual(self.client.get("/api/proxy/today").status_code, 401)
        self.assertEqual(self.client.get("/api/proxy/today", headers={
            "Authorization": "Bearer invented"}).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json={
            "username": "fixture-owner", "password": "incorrect"}).status_code, 401)
        self.login(self.client, "fixture-owner")
        self.login(self.other, "fixture-other")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        before = self.digest()
        self.assertEqual(self.client.get("/api/proxy/today").status_code, 200)
        self.assertEqual(self.client.get("/api/proxy/ai-learning/courses").status_code, 200)
        self.assertEqual(self.client.get("/api/proxy/custom-courses/10").status_code, 404)
        self.assertEqual(self.digest(), before)
        self.assertEqual(self.client.get("/api/proxy/auth/me").status_code, 404)
        profile = self.client.put("/api/proxy/profile/", json={"target_exam": "synthetic"})
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.json()["id"], 1)
        self.assertIsNone(self.other.get("/api/proxy/profile/").json())
        users = migration.Base.metadata.tables["users"]
        with self.engine.connect() as connection:
            self.assertTrue(all(value == self.password_hash for value in connection.scalars(select(users.c.password_hash))))

        samples = []
        stop = Event()
        monitor_errors = []
        def monitor():
            while not stop.wait(0.02):
                try:
                    samples.append(self.activity())
                except Exception:
                    monitor_errors.append(True)
                    return
        thread = Thread(target=monitor, daemon=True)
        thread.start()
        def stop_monitor():
            stop.set()
            thread.join(timeout=12)
        self.stack.callback(stop_monitor)
        starts = {}
        accepted_latencies = []
        completions = []
        count = 12
        started = time.monotonic()
        def create(index):
            stamp = time.monotonic()
            response = self.client.post("/api/proxy/custom-courses", json={
                "topic": f"synthetic-{index}", "target_days": 3})
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json()["status"], "generating")
            return response.json()["id"], stamp, time.monotonic() - stamp
        try:
            with ThreadPoolExecutor(max_workers=count) as pool:
                for course_id, stamp, latency in pool.map(create, range(count)):
                    starts[course_id] = stamp
                    accepted_latencies.append(latency)
            accepted_duration = time.monotonic() - started
            deadline = time.monotonic() + 15
            while self.vendor.calls < count and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(self.vendor.calls, count)
            waiting_samples = []
            hold_until = time.monotonic() + 1
            while time.monotonic() < hold_until:
                waiting_samples.append(self.activity())
                time.sleep(0.05)
            self.assertTrue(waiting_samples)
            self.assertTrue(all(idle == 0 and locks == 0 for _, idle, locks in waiting_samples))
            self.vendor.gate.set()
            pending = set(starts)
            deadline = time.monotonic() + 15
            while pending and time.monotonic() < deadline:
                for course_id in list(pending):
                    response = self.client.get(f"/api/proxy/custom-courses/{course_id}")
                    self.assertEqual(response.status_code, 200)
                    status = response.json()["status"]
                    self.assertIn(status, ("generating", "draft"))
                    if status == "draft":
                        completions.append(time.monotonic() - starts[course_id])
                        pending.remove(course_id)
                time.sleep(0.02)
            self.assertFalse(pending)
            duration = time.monotonic() - started
        finally:
            self.vendor.gate.set()
            stop_monitor()
        self.assertFalse(monitor_errors)
        self.assertTrue(samples)
        peak = max(row[0] for row in samples)
        self.assertLessEqual(peak, 10)
        percentile = lambda values: round(sorted(values)[math.ceil(len(values) * 0.95) - 1] * 1000, 2)
        metrics = {"concurrency": count, "model_hold_seconds": 1,
            "accepted_requests_per_second": round(count / accepted_duration, 2),
            "completed_generations_per_second": round(count / duration, 2),
            "response_p95_ms": percentile(accepted_latencies), "completion_p95_ms": percentile(completions),
            "error_rate": 0, "application_connections_peak": peak, "pool_capacity": 10,
            "lock_waiters_peak": max(row[2] for row in samples),
            "idle_transactions_during_model_wait": max(row[1] for row in waiting_samples)}

        with self.client.stream("POST", "/api/proxy/chat/stream", json={
            "module": "通用", "message": "synthetic question", "history": []}) as response:
            self.assertEqual(response.status_code, 200)
            lines = response.iter_lines()
            first = next(line for line in lines if line.startswith("data:"))
            self.assertIn("synthetic first", first)
            self.assertFalse(self.vendor.stream_finished.is_set())
            rest = list(lines)
            self.assertTrue(any("[DONE]" in line for line in rest))
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM llm_usage_event")), count + 1)
            self.assertEqual(connection.scalar(text("SELECT sum(total_tokens) FROM llm_usage_event")), (count + 1) * 10)
            self.assertEqual(connection.scalar(select(users.c.token_used_month).where(users.c.id == "fixture-owner")), (count + 1) * 10)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/proxy/today").status_code, 401)
        self.assertEqual(migration.file_sha256(self.source), self.source_hash)
        print("POSTGRESQL_BFF_METRICS " + json.dumps(metrics, sort_keys=True))
        report_path = os.environ.get("POSTGRESQL_METRICS_PATH")
        if report_path:
            Path(report_path).write_text(json.dumps(metrics, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
