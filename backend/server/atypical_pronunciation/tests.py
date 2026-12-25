import base64
import datetime
import io
import tempfile
import wave
from unittest import mock

import jwt
from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import scoring
from .tasks import score_answer
from .models import Answer, Module, Phrase, Progress, User


def make_wav_b64(seconds: float = 0.1, rate: int = 16000) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return base64.b64encode(buf.getvalue()).decode()


class ScoringTests(TestCase):
    def test_exact_match_scores_100(self):
        r = scoring.compare_transcripts("the cat sleeps", "the cat sleeps")
        self.assertEqual([w["similarity"] for w in r["words"]], [100.0] * 3)
        self.assertEqual(r["overall_score"], 100.0)

    def test_skipped_word_does_not_shift_the_rest(self):
        r = scoring.compare_transcripts("the cat sleeps on the bed", "the cat sleeps the bed")
        by_word = [(w["native_word"], w["similarity"]) for w in r["words"]]
        self.assertEqual(by_word[3], ("on", 0.0))
        self.assertTrue(all(sim == 100.0 for word, sim in by_word if word != "on"))

    def test_extra_words_are_reported_separately(self):
        r = scoring.compare_transcripts("hello world", "hello big world")
        self.assertEqual(r["extra_words"], ["big"])
        self.assertEqual(len(r["words"]), 2)

    def test_mispronounced_word_gets_partial_credit(self):
        r = scoring.compare_transcripts("water", "wader")
        self.assertGreater(r["words"][0]["similarity"], 0)
        self.assertLess(r["words"][0]["similarity"], 100)

    def test_empty_learner_transcript(self):
        r = scoring.compare_transcripts("hello world", "")
        self.assertEqual(r["overall_score"], 0.0)
        self.assertEqual(len(r["words"]), 2)


class ModelTests(TestCase):
    def test_progress_scores_use_difficulty_counts(self):
        user = User.objects.create_user(email="a@example.com", password="pass-12345", name="A")
        easy, hard = Module.objects.create(diff="Easy"), Module.objects.create(diff="Hard")
        p1 = Phrase.objects.create(phrase="one", module=easy)
        p2 = Phrase.objects.create(phrase="two", module=easy)
        p3 = Phrase.objects.create(phrase="three", module=hard)
        progress = Progress.objects.create(user=user)
        progress.completed_phrases.add(p1, p2, p3)
        progress.update_scores()
        self.assertEqual((progress.score_easy, progress.score_medium, progress.score_hard), (2, 0, 1))


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="apd-test-media-"))
class ApiTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email="me@example.com", password="correct-horse-1", name="Me")
        self.other = User.objects.create_user(email="you@example.com", password="correct-horse-2", name="You")
        self.module = Module.objects.create(diff="Easy")
        self.phrase = Phrase.objects.create(phrase="the cat sleeps", module=self.module)
        # Never load the real model in tests.
        patcher = mock.patch("atypical_pronunciation.tasks.asr.transcribe", return_value="the cat sleep")
        self.transcribe = patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, email="me@example.com", password="correct-horse-1"):
        return self.client.post("/api/v1/login/", {"email": email, "password": password}, format="json")


class AuthTests(ApiTestCase):
    def test_register_hides_password(self):
        r = self.client.post("/api/v1/register/", {"name": "N", "email": "n@example.com", "password": "long-enough-1"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertNotIn("password", r.json())
        self.assertTrue(User.objects.get(email="n@example.com").check_password("long-enough-1"))

    def test_register_rejects_short_password(self):
        r = self.client.post("/api/v1/register/", {"name": "N", "email": "n@example.com", "password": "short"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_login_sets_httponly_cookie(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        cookie = r.cookies[settings.AUTH_COOKIE_NAME]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], settings.AUTH_COOKIE_SAMESITE)

    def test_bad_login_is_401_with_generic_message(self):
        wrong_pw = self.login(password="nope")
        unknown = self.login(email="ghost@example.com")
        self.assertEqual(wrong_pw.status_code, 401)
        self.assertEqual(wrong_pw.json(), unknown.json())

    def test_protected_endpoints_require_auth(self):
        for url in ["/api/v1/user/", "/api/v1/get_progress/", "/api/v1/phrases/", f"/api/v1/answers/1/"]:
            self.assertEqual(self.client.get(url).status_code, 401, url)

    def test_user_endpoint_returns_current_user(self):
        self.login()
        r = self.client.get("/api/v1/user/")
        self.assertEqual(r.json()["email"], "me@example.com")

    def test_token_signed_with_old_hardcoded_secret_is_rejected(self):
        forged = jwt.encode({"id": self.user.id, "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)}, "secret", algorithm="HS256")
        self.client.cookies[settings.AUTH_COOKIE_NAME] = forged
        self.assertEqual(self.client.get("/api/v1/user/").status_code, 401)

    def test_expired_token_is_rejected(self):
        expired = jwt.encode({"id": self.user.id, "exp": datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)}, settings.SECRET_KEY, algorithm="HS256")
        self.client.cookies[settings.AUTH_COOKIE_NAME] = expired
        self.assertEqual(self.client.get("/api/v1/user/").status_code, 401)

    def test_logout_clears_cookie(self):
        self.login()
        r = self.client.post("/api/v1/logout/")
        self.assertEqual(r.cookies[settings.AUTH_COOKIE_NAME].value, "")


class AnswerTests(ApiTestCase):
    def post_answer(self, audio_b64, run_worker=True):
        """Submit an answer; with run_worker, the on-commit task runs eagerly."""
        with self.captureOnCommitCallbacks(execute=run_worker):
            return self.client.post("/api/v1/answers/", {"question": self.phrase.id, "audio_base64": audio_b64}, format="json")

    def test_create_answer_is_accepted_and_owned_by_caller(self):
        self.login()
        r = self.post_answer(make_wav_b64(), run_worker=False)
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.json()["status"], "pending")
        self.assertNotIn("audio_base64", r.json())
        answer = Answer.objects.get(pk=r.json()["id"])
        self.assertEqual(answer.user, self.user)
        self.assertTrue(answer.audio.name.endswith(".wav"))

    def test_post_enqueues_exactly_one_scoring_job_after_commit(self):
        self.login()
        with mock.patch("atypical_pronunciation.views.score_answer.delay") as delay:
            r = self.post_answer(make_wav_b64())
        delay.assert_called_once_with(r.json()["id"])

    def test_get_while_pending_has_no_score_and_does_not_run_the_model(self):
        self.login()
        answer_id = self.post_answer(make_wav_b64(), run_worker=False).json()["id"]
        body = self.client.get(f"/api/v1/answers/{answer_id}/").json()
        self.assertEqual(body["status"], "pending")
        self.assertNotIn("comparison_results", body)
        self.transcribe.assert_not_called()

    def test_legacy_post_path_still_works(self):
        self.login()
        r = self.client.post("/api/v1/answers/post/", {"question": self.phrase.id, "audio_base64": make_wav_b64()}, format="json")
        self.assertEqual(r.status_code, 202)

    def test_rejects_invalid_base64(self):
        self.login()
        self.assertEqual(self.post_answer("not base64!!").status_code, 400)

    def test_rejects_non_wav_payload(self):
        self.login()
        self.assertEqual(self.post_answer(base64.b64encode(b"hello world, not audio").decode()).status_code, 400)

    def test_requires_auth(self):
        self.assertEqual(self.post_answer(make_wav_b64()).status_code, 401)

    def test_worker_scores_answer(self):
        self.login()
        answer_id = self.post_answer(make_wav_b64()).json()["id"]
        r = self.client.get(f"/api/v1/answers/{answer_id}/")
        body = r.json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(body["status"], "done")
        self.assertEqual(body["learner_transcript"], "the cat sleep")
        self.assertEqual([w["native_word"] for w in body["comparison_results"]], ["the", "cat", "sleeps"])
        self.assertIn("overall_score", body)
        self.transcribe.assert_called_once()

    def test_scoring_is_idempotent_for_redelivered_messages(self):
        self.login()
        answer_id = self.post_answer(make_wav_b64()).json()["id"]
        score_answer(answer_id)  # same message delivered again
        self.transcribe.assert_called_once()

    def test_model_error_marks_answer_failed(self):
        self.transcribe.side_effect = RuntimeError("boom")
        self.login()
        answer_id = self.post_answer(make_wav_b64()).json()["id"]
        body = self.client.get(f"/api/v1/answers/{answer_id}/").json()
        self.assertEqual(body["status"], "failed")
        self.assertIn("error", body)
        self.assertNotIn("boom", body["error"])  # internals aren't leaked
        self.assertIn("RuntimeError", Answer.objects.get(pk=answer_id).error)

    def test_missing_answer_task_is_a_noop(self):
        score_answer(999999)

    def test_cannot_read_another_users_answer(self):
        self.login()
        answer_id = self.post_answer(make_wav_b64()).json()["id"]
        other = APIClient()
        other.post("/api/v1/login/", {"email": "you@example.com", "password": "correct-horse-2"}, format="json")
        self.assertEqual(other.get(f"/api/v1/answers/{answer_id}/").status_code, 404)
        self.assertEqual(other.get("/api/v1/answers/").json()["count"], 0)


class ProgressTests(ApiTestCase):
    def test_update_and_fetch_progress(self):
        self.login()
        r = self.client.post("/api/v1/update_progress/", {"phrase_id": self.phrase.id}, format="json")
        self.assertEqual(r.json()["easy_score"], 1)
        data = self.client.get("/api/v1/get_progress/").json()
        self.assertEqual(data["score_easy"], 1)
        self.assertTrue(data["phrases"][0]["completed"])

    def test_progress_is_per_user(self):
        self.login()
        self.client.post("/api/v1/update_progress/", {"phrase_id": self.phrase.id}, format="json")
        other = APIClient()
        other.post("/api/v1/login/", {"email": "you@example.com", "password": "correct-horse-2"}, format="json")
        self.assertEqual(other.get("/api/v1/get_progress/").json()["score_easy"], 0)

    def test_unknown_phrase_is_404(self):
        self.login()
        self.assertEqual(self.client.post("/api/v1/update_progress/", {"phrase_id": 9999}, format="json").status_code, 404)


class DocsTests(ApiTestCase):
    def test_openapi_schema_is_served(self):
        r = self.client.get("/api/schema/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"/api/v1/answers/", r.content)


class SeedCommandTests(ApiTestCase):
    def test_seed_phrases_is_idempotent_and_attaches_audio(self):
        Phrase.objects.all().delete()
        Module.objects.all().delete()
        call_command("seed_phrases", stdout=io.StringIO())
        total = Phrase.objects.count()
        self.assertEqual(total, 30)
        self.assertEqual(list(Module.objects.order_by("id").values_list("diff", flat=True)), ["Easy", "Medium", "Hard"])
        self.assertTrue(all(p.audio.name.endswith(".mp3") for p in Phrase.objects.all()))
        call_command("seed_phrases", stdout=io.StringIO())
        self.assertEqual(Phrase.objects.count(), total)


S3_SETTINGS = dict(
    USE_S3=True,
    AWS_STORAGE_BUCKET_NAME="apd-test-bucket",
    AWS_S3_REGION_NAME="eu-west-1",
    STORAGES={
        "default": {"BACKEND": "storages.backends.s3.S3Storage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)


@override_settings(**S3_SETTINGS)
class S3UploadTests(ApiTestCase):
    """Presigned direct uploads, against a mocked S3 (moto)."""

    def setUp(self):
        super().setUp()
        import boto3
        from moto import mock_aws

        self.mock = mock_aws()
        self.mock.start()
        self.addCleanup(self.mock.stop)
        self.s3 = boto3.client("s3", region_name="eu-west-1")
        self.s3.create_bucket(
            Bucket="apd-test-bucket",
            CreateBucketConfiguration={"LocationConstraint": "eu-west-1"},
        )
        self.login()

    def put(self, key, body):
        self.s3.put_object(Bucket="apd-test-bucket", Key=key, Body=body, ContentType="audio/wav")

    def wav_bytes(self):
        return base64.b64decode(make_wav_b64())

    def submit(self, **payload):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post("/api/v1/answers/", {"question": self.phrase.id, **payload}, format="json")

    def test_upload_url_is_scoped_to_the_caller(self):
        r = self.client.post("/api/v1/answers/upload-url/")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["key"].startswith(f"uploads/{self.user.id}/"))
        self.assertIn("apd-test-bucket", body["url"])
        self.assertEqual(body["fields"]["key"], body["key"])
        self.assertIn("policy", body["fields"])

    def test_upload_url_requires_auth(self):
        self.assertEqual(APIClient().post("/api/v1/answers/upload-url/").status_code, 401)

    def test_full_flow_uploads_to_s3_then_worker_scores_from_s3(self):
        key = self.client.post("/api/v1/answers/upload-url/").json()["key"]
        self.put(key, self.wav_bytes())
        r = self.submit(audio_key=key)
        self.assertEqual(r.status_code, 202, r.content)
        answer = Answer.objects.get(pk=r.json()["id"])
        self.assertEqual(answer.audio.name, key)
        body = self.client.get(f"/api/v1/answers/{answer.id}/").json()
        self.assertEqual(body["status"], "done")
        self.transcribe.assert_called_once()

    def test_base64_still_stores_in_s3_when_enabled(self):
        r = self.submit(audio_base64=make_wav_b64())
        self.assertEqual(r.status_code, 202)
        name = Answer.objects.get(pk=r.json()["id"]).audio.name
        self.s3.head_object(Bucket="apd-test-bucket", Key=name)  # exists in the bucket

    def test_rejects_another_users_key(self):
        key = f"uploads/{self.other.id}/abc.wav"
        self.put(key, self.wav_bytes())
        self.assertEqual(self.submit(audio_key=key).status_code, 400)

    def test_rejects_key_that_was_never_uploaded(self):
        self.assertEqual(self.submit(audio_key=f"uploads/{self.user.id}/missing.wav").status_code, 400)

    def test_rejects_non_wav_object(self):
        key = f"uploads/{self.user.id}/fake.wav"
        self.put(key, b"definitely not a wav file")
        self.assertEqual(self.submit(audio_key=key).status_code, 400)

    def test_rejects_path_traversal(self):
        self.assertEqual(self.submit(audio_key=f"uploads/{self.user.id}/../{self.other.id}/x.wav").status_code, 400)

    def test_requires_exactly_one_audio_source(self):
        self.assertEqual(self.submit().status_code, 400)
        key = f"uploads/{self.user.id}/x.wav"
        self.put(key, self.wav_bytes())
        self.assertEqual(self.submit(audio_key=key, audio_base64=make_wav_b64()).status_code, 400)


class DirectUploadDisabledTests(ApiTestCase):
    def test_upload_url_is_501_without_s3_and_audio_key_rejected(self):
        self.login()
        self.assertEqual(self.client.post("/api/v1/answers/upload-url/").status_code, 501)
        r = self.client.post("/api/v1/answers/", {"question": self.phrase.id, "audio_key": "uploads/1/x.wav"}, format="json")
        self.assertEqual(r.status_code, 400)


class SqsBrokerSettingsTests(TestCase):
    def test_sqs_transport_options(self):
        import importlib
        import os

        from server import settings as settings_module

        env = {"CELERY_BROKER_URL": "sqs://", "SQS_QUEUE_URL": "https://sqs.eu-west-1.amazonaws.com/123/apd-scoring", "DJANGO_SECRET_KEY": "x" * 40}
        with mock.patch.dict(os.environ, env):
            reloaded = importlib.reload(settings_module)
            opts = dict(reloaded.CELERY_BROKER_TRANSPORT_OPTIONS)
            timeout = reloaded.CELERY_TASK_TIME_LIMIT
        importlib.reload(settings_module)
        self.assertEqual(opts["region"], "eu-west-1")
        self.assertGreater(opts["visibility_timeout"], timeout)
        self.assertEqual(opts["predefined_queues"]["apd-scoring"]["url"], env["SQS_QUEUE_URL"])


class HealthCheckTests(TestCase):
    def test_healthz_ignores_allowed_hosts(self):
        r = self.client.get("/healthz", HTTP_HOST="10.0.3.77:8000")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b"ok")

    def test_other_paths_still_validate_host(self):
        r = self.client.get("/api/v1/user/", HTTP_HOST="evil.example.com")
        self.assertEqual(r.status_code, 400)


class SqsDependencyTests(TestCase):
    def test_worker_can_build_the_http_client_sqs_needs(self):
        """Without pycurl the worker crashes on start with an SQS broker."""
        from kombu.asynchronous import Hub
        from kombu.asynchronous.http import get_client

        hub = Hub()
        try:
            self.assertIsNotNone(get_client(hub))
        finally:
            hub.close()
