import logging
import os
import tempfile

from celery import shared_task
from django.utils import timezone

from . import asr, scoring
from .models import Answer

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def score_answer(self, answer_id: int) -> None:
    """Transcribe an answer's recording and score it against its phrase.

    Idempotent: a redelivered message for an already-scored answer is a no-op.
    Transient I/O errors are retried with backoff; anything else marks the
    answer as failed so the client stops polling.
    """
    answer = Answer.objects.select_related("question").filter(pk=answer_id).first()
    if answer is None or answer.status == Answer.Status.DONE:
        return

    Answer.objects.filter(pk=answer_id).update(status=Answer.Status.PROCESSING)
    try:
        transcript = _transcribe_stored_audio(answer)
        result = scoring.compare_transcripts(answer.question.phrase, transcript)
    except OSError as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=2 ** self.request.retries)
        _fail(answer_id, exc)
    except Exception as exc:  # model/decoding errors are not worth retrying
        _fail(answer_id, exc)
    else:
        Answer.objects.filter(pk=answer_id).update(
            status=Answer.Status.DONE,
            learner_transcript=transcript,
            result=result,
            error="",
            processed_at=timezone.now(),
        )


def _transcribe_stored_audio(answer: Answer) -> str:
    """Fetch the recording from whichever storage backend holds it and transcribe it."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        try:
            with answer.audio.open("rb") as stored:
                for chunk in stored.chunks():
                    tmp.write(chunk)
            tmp.close()
            return asr.transcribe(tmp.name)
        finally:
            tmp.close()
            os.unlink(tmp.name)


def _fail(answer_id: int, exc: Exception) -> None:
    logger.exception("Scoring answer %s failed", answer_id)
    Answer.objects.filter(pk=answer_id).update(
        status=Answer.Status.FAILED,
        error=f"{type(exc).__name__}: {exc}"[:500],
        processed_at=timezone.now(),
    )
