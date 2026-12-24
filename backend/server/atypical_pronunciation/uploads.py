"""Direct-to-S3 uploads for learner recordings.

The browser asks the API for a short-lived presigned POST, uploads the WAV
straight to S3 (the audio never passes through the web tier), then submits the
resulting object key. The API re-checks the object before trusting it.
"""
import uuid

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from django.conf import settings

UPLOAD_EXPIRES_SECONDS = 300
MIN_WAV_BYTES = 44  # RIFF/WAVE header


class UploadError(ValueError):
    pass


def _client():
    return boto3.client(
        "s3",
        region_name=settings.AWS_S3_REGION_NAME,
        config=Config(signature_version="s3v4"),
    )


def key_prefix(user_id: int) -> str:
    return f"uploads/{user_id}/"


def create_presigned_upload(user_id: int) -> dict:
    """Return ``{url, fields, key}`` for a one-time browser upload of a WAV."""
    key = f"{key_prefix(user_id)}{uuid.uuid4().hex}.wav"
    post = _client().generate_presigned_post(
        Bucket=settings.AWS_STORAGE_BUCKET_NAME,
        Key=key,
        Fields={"Content-Type": "audio/wav"},
        Conditions=[
            {"Content-Type": "audio/wav"},
            ["content-length-range", MIN_WAV_BYTES, settings.MAX_AUDIO_BYTES],
        ],
        ExpiresIn=UPLOAD_EXPIRES_SECONDS,
    )
    return {"url": post["url"], "fields": post["fields"], "key": key}


def verify_upload(user_id: int, key: str) -> None:
    """Raise ``UploadError`` unless ``key`` is this user's valid WAV upload."""
    if not key.startswith(key_prefix(user_id)) or ".." in key:
        raise UploadError("Unknown upload.")
    client = _client()
    try:
        head = client.head_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=key)
    except ClientError:
        raise UploadError("Upload not found. Upload the recording first.")
    if head["ContentLength"] > settings.MAX_AUDIO_BYTES:
        raise UploadError("Audio file is too large.")
    header = client.get_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=key, Range="bytes=0-11")["Body"].read()
    if header[:4] != b"RIFF" or header[8:12] != b"WAVE":
        raise UploadError("Audio must be a WAV file.")
