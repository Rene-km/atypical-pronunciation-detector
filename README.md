# Say It Right — Atypical Pronunciation Detector

An AI-powered web app that helps learners improve their spoken English. A user
picks a target phrase, records themselves saying it in the browser, and gets
back a per-word similarity score computed by comparing an automatic
transcription of their speech against the expected phrase.

Speech recognition runs on Meta's **Wav2Vec 2.0** model (via `torchaudio`),
decoded with a greedy CTC decoder. The resulting transcript is aligned to the
target phrase word-by-word to produce a pronunciation score and highlight the
words that need work.


---

## Features

- **Browser-based audio capture** — records speech with the MediaStream
  Recording API, converts it to WAV in the browser and uploads it as base64.
- **Speech-to-text** — Wav2Vec 2.0 (`WAV2VEC2_ASR_BASE_960H`) + greedy CTC
  decoding, with mono down-mixing and resampling to the model's sample rate.
  The model loads lazily, once per process.
- **Pronunciation scoring** — the learner transcript is aligned to the target
  phrase with a sequence diff (so a skipped or extra word doesn't throw off the
  rest of the sentence) and each target word gets a similarity percentage, plus
  an overall score.
- **Difficulty modules** — Easy / Medium / Hard phrase sets, seeded with 30
  phrases and reference audio.
- **Progress tracking** — completed phrases and per-difficulty scores persisted
  per user, shown on a dashboard with charts and sortable tables.
- **Authentication** — email + password accounts, JWT in an `httpOnly`
  `SameSite` cookie, verified by a DRF authentication class; recordings are
  private to the user who made them.

## Tech stack

| Layer      | Technology |
|------------|------------|
| Frontend   | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, shadcn/ui, TanStack Query, TanStack Table, Recharts |
| Backend    | Django 5, Django REST Framework, PyJWT, drf-spectacular (OpenAPI), Gunicorn |
| ML / audio | PyTorch, torchaudio (Wav2Vec 2.0), soundfile |
| Async jobs | Celery workers, Redis broker |
| Database   | PostgreSQL 16 (SQLite fallback for quick local runs) |
| DevOps     | Docker + Docker Compose, GitHub Actions CI |
| Testing    | pytest / Django test client (backend), Jest + React Testing Library (frontend) |

## Architecture

```
Browser (Next.js)                     Django REST API
─────────────────                     ───────────────
record audio ──► base64 WAV ─────────► POST /api/v1/answers/
                                          └─ validate, decode, store as .wav
       ◄─── 202 Accepted { id, status: "pending" } ──┐
                                                        │  enqueue job
                                           ┌────────────▼───────────┐
                                           │ Redis (Celery broker)  │
                                           └────────────┬───────────┘
                                                        │
                                           Celery worker(s), scale out
                                           ├─ torchaudio.load + resample
                                           ├─ Wav2Vec 2.0 ► greedy CTC ► transcript
                                           └─ align + score words vs phrase
                                                        │ write result
poll ────────────────────────────────► GET  /api/v1/answers/{id}/  (reads Postgres)
       ◄───────────────────────────────  { status: "done", learner_transcript,
                                            comparison_results, overall_score }
```

With `AWS_STORAGE_BUCKET_NAME` set, the browser uploads recordings straight to a
private S3 bucket using a short-lived presigned POST (`POST answers/upload-url/`)
and submits only the object key, so audio never passes through the API. The API
re-checks the object's owner, size and WAV header before trusting it.

Inference is CPU-bound and takes seconds, so it runs in separate worker
processes rather than inside web requests: the API stays responsive under load
and workers scale independently (`docker compose up --scale worker=3`). Tasks are
idempotent and acknowledged late, so a crashed worker's job is re-delivered.

Interactive API documentation (Swagger UI) is served at `/api/docs/` and the
OpenAPI schema at `/api/schema/`.

### Key API endpoints (all under `/api/v1/`)

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `register/` | Create an account |
| `POST` | `login/` | Authenticate, set JWT cookie |
| `POST` | `logout/` | Clear JWT cookie |
| `GET`  | `user/` | Current user details |
| `GET`  | `phrases/`, `phrases/{id}/` | Practice phrases (paginated list) |
| `GET`  | `answers/` | Your submitted answers (paginated) |
| `POST` | `answers/` | Submit a base64 WAV recording (`202`, scored in the background) |
| `GET`  | `answers/{id}/` | Status (`pending`/`processing`/`done`/`failed`) and, when done, the score |
| `POST` | `update_progress/` | Mark a phrase complete |
| `GET`  | `get_progress/` | Phrases with completion status and scores |

## Repository layout

```
backend/server/
  server/                    Django project (settings, urls, wsgi/asgi)
  atypical_pronunciation/    models, DRF views, serializers, auth,
                             asr.py (Wav2Vec 2.0), scoring.py, tests, seed data
  Dockerfile, requirements*.txt
frontend/apd/                Next.js app (routes: /, /login, /register, /home, /practice)
docker-compose.yml           Postgres + Redis + API + Celery worker + web
loadtest/                    Locust load test for the scoring pipeline
.github/workflows/ci.yml     tests, lint, type-check, image builds
```

## Running it

### Docker (recommended)

```bash
cp .env.example .env        # then set real secrets
docker compose up --build
```

- App: http://localhost:3000
- API docs: http://localhost:8000/api/docs/

The API container applies migrations and loads the starter phrases on start.
The first transcription downloads the Wav2Vec 2.0 weights (~360 MB).

### Without Docker

Requires Python 3.10–3.12 and Node.js 20+.

```bash
# backend
cd backend/server
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-ml.txt
export DJANGO_DEBUG=1       # local development defaults (SQLite, insecure dev key)
export CELERY_TASK_ALWAYS_EAGER=1   # run scoring inline; no Redis needed
python manage.py migrate
python manage.py seed_phrases
python manage.py runserver  # http://localhost:8000

# frontend (second terminal)
cd frontend/apd
npm install
npm run dev                 # http://localhost:3000
```

### Configuration

| Variable | Purpose | Default |
|----------|---------|---------|
| `DJANGO_SECRET_KEY` | Signs sessions and JWTs. **Required** unless `DJANGO_DEBUG=1`. | — |
| `DJANGO_DEBUG` | Local development mode | `0` |
| `DATABASE_URL` | e.g. `postgres://user:pass@host:5432/db` | local SQLite file |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hosts | `localhost,127.0.0.1` |
| `CORS_ALLOWED_ORIGINS` | Frontend origins allowed to call the API | `http://localhost:3000` |
| `AUTH_COOKIE_SECURE` | `Secure` flag on the auth cookie | on unless `DJANGO_DEBUG` |
| `CELERY_BROKER_URL` | Redis URL for the job queue | `redis://localhost:6379/0` |
| `AWS_STORAGE_BUCKET_NAME` | Store audio in this private S3 bucket (otherwise local disk) | — |
| `AWS_REGION` | Region for S3/SQS | `eu-west-1` |
| `SQS_QUEUE_URL` | Use SQS as the job queue (`CELERY_BROKER_URL=sqs://`) instead of Redis | — |
| `CELERY_TASK_ALWAYS_EAGER` | Run tasks inline (dev/tests, no broker) | `0` |
| `NEXT_PUBLIC_API_URL` | API origin used by the frontend (build time) | `http://localhost:8000` |

### Load testing

```bash
pip install locust
locust -f loadtest/locustfile.py --host http://localhost:8000 --headless -u 20 -r 2 -t 3m
```

Reports time-to-accept, per-poll latency and end-to-end time until a score is
available. Try `--scale worker=N` to see throughput scale with workers.

#### Results on AWS

Measured against the deployed stack (CloudFront, one API task, SQS, Fargate
workers), with the worker count fixed at 1 and then 3. Each run used 20 simulated
users for 5 minutes, generated from a laptop.

| | 1 worker | 3 workers |
|---|---|---|
| Recordings scored | 245 | 724 |
| Recordings scored per minute | 49 | 145 |
| Median time to score | 16 s | 3.9 s |
| 95th percentile time to score | 39 s | 12 s |
| Median time to accept an upload | 91 ms | 85 ms |
| Failed requests | 0 | 0 |

Limits: this is one run per setup using 2 s of silent audio, so it shows how the
pipeline scales rather than serving as a benchmark. It does not measure how
quickly autoscaling reacts. Registration and login took 15-25 s (median) when all
users arrived at once; the likely cause is password hashing on a single small API
task. Raw Locust statistics are in [`loadtest/aws-run/`](loadtest/aws-run/).

### Tests

```bash
cd backend/server && pip install -r requirements-dev.txt && python -m pytest
cd frontend/apd && npm test
```

The backend suite (no PyTorch needed — transcription is mocked) covers
authentication, per-user access control, upload validation, scoring and
progress.

## Notes and limitations

This is an academic project, not a production system:

- Locally, the API and workers share a media volume; in AWS, audio lives in S3
  and jobs flow through SQS (see the configuration table).
- Audio and phrase media are stored on the local filesystem.
- The model is trained on typical read English speech, and scoring is a
  string-similarity heuristic over its transcript, not a phoneme-level
  assessment of atypical pronunciation.

## References

- [Wav2Vec 2.0 (Baevski et al., 2020)](https://arxiv.org/abs/2006.11477)
- [torchaudio Wav2Vec 2.0 pipelines](https://pytorch.org/audio/stable/pipelines.html)
- [MediaStream Recording API](https://developer.mozilla.org/en-US/docs/Web/API/MediaStream_Recording_API/Using_the_MediaStream_Recording_API)
- [How to Write a WAV File in JavaScript](https://devtails.xyz/@adam/how-to-write-a-wav-file-in-javascript)
- [Next.js Documentation](https://nextjs.org/docs)
- [Django REST Framework](https://www.django-rest-framework.org/)
- [shadcn/ui](https://ui.shadcn.com/)
- [TanStack Query](https://tanstack.com/query/latest) · [TanStack Table](https://tanstack.com/table/latest)
