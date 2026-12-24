"""Load test for the answer-scoring pipeline.

Each simulated user registers, logs in, then repeatedly records an answer and
waits for it to be scored. Three things are measured:

  POST answers/          time for the API to accept a recording
  GET  answers/{id}/     each poll
  E2E  answer scored     submit -> score available (what a learner experiences)

Run against the Compose stack (cookies need AUTH_COOKIE_SECURE=0 over http):

    pip install locust
    locust -f loadtest/locustfile.py --host http://localhost:8000 \
           --headless -u 20 -r 2 -t 3m --csv results/async

The same script also works against the pre-async API (commit cff3249), where the
GET itself runs inference, so the two designs can be compared like for like.
"""
import base64
import io
import time
import uuid
import wave

from locust import HttpUser, between, task

PHRASE_ID = 4  # "The sun is shining" (seeded by `manage.py seed_phrases`)
POLL_INTERVAL = 0.5
POLL_TIMEOUT = 120


def make_wav_b64(seconds: float = 2.0, rate: int = 16000) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return base64.b64encode(buf.getvalue()).decode()


AUDIO = make_wav_b64()


class Learner(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        email = f"load-{uuid.uuid4().hex[:12]}@example.com"
        password = "load-test-password-1"
        self.client.post("/api/v1/register/", json={"name": "Load", "email": email, "password": password})
        self.client.post("/api/v1/login/", json={"email": email, "password": password})

    @task
    def record_and_wait_for_score(self):
        started = time.perf_counter()
        with self.client.post(
            "/api/v1/answers/",
            json={"question": PHRASE_ID, "audio_base64": AUDIO},
            catch_response=True,
        ) as response:
            if response.status_code not in (201, 202):
                response.failure(f"unexpected status {response.status_code}")
                return
            answer_id = response.json()["id"]

        deadline = started + POLL_TIMEOUT
        while time.perf_counter() < deadline:
            with self.client.get(f"/api/v1/answers/{answer_id}/", name="/api/v1/answers/[id]/", catch_response=True) as poll:
                body = poll.json() if poll.status_code == 200 else {}
                if poll.status_code != 200:
                    poll.failure(f"poll status {poll.status_code}")
                    return
                if body.get("status") == "failed":
                    poll.failure("scoring failed")
                    return
                if body.get("status") == "done" or "comparison_results" in body:
                    break
            time.sleep(POLL_INTERVAL)
        else:
            self._report("answer scored", started, TimeoutError("scoring timed out"))
            return
        self._report("answer scored", started)

    def _report(self, name, started, exception=None):
        self.environment.events.request.fire(
            request_type="E2E",
            name=name,
            response_time=(time.perf_counter() - started) * 1000,
            response_length=0,
            exception=exception,
            context={},
        )
