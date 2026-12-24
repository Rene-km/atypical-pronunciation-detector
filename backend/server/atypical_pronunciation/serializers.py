import base64
import binascii
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from rest_framework import serializers

from . import uploads
from .models import Answer, Module, Phrase, Progress, User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "name", "email", "password"]
        extra_kwargs = {"password": {"write_only": True, "min_length": 8}}

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class ModuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Module
        fields = ["id", "diff"]


class PhraseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Phrase
        fields = ["id", "phrase", "module", "audio"]


class ProgressSerializer(serializers.ModelSerializer):
    completed_phrases = PhraseSerializer(many=True, read_only=True)

    class Meta:
        model = Progress
        fields = ["user", "completed_phrases", "score_easy", "score_medium", "score_hard"]


class AnswerSerializer(serializers.ModelSerializer):
    """Create an answer from a recording.

    Two ways to supply the audio:
      * ``audio_key``    - object key from a presigned S3 upload (production)
      * ``audio_base64`` - base64 WAV in the JSON body (local development)
    """

    audio_base64 = serializers.CharField(write_only=True, required=False, trim_whitespace=True)
    audio_key = serializers.CharField(write_only=True, required=False, max_length=255)

    class Meta:
        model = Answer
        fields = ["id", "question", "audio_base64", "audio_key", "audio", "status", "created_at"]
        read_only_fields = ["id", "audio", "status", "created_at"]

    def validate_audio_base64(self, value):
        try:
            data = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            raise serializers.ValidationError("Audio is not valid base64.")
        if len(data) > settings.MAX_AUDIO_BYTES:
            raise serializers.ValidationError("Audio file is too large.")
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise serializers.ValidationError("Audio must be a WAV file.")
        return data

    def validate_audio_key(self, value):
        if not settings.USE_S3:
            raise serializers.ValidationError("Direct uploads are not enabled.")
        try:
            uploads.verify_upload(self.context["request"].user.id, value)
        except uploads.UploadError as exc:
            raise serializers.ValidationError(str(exc))
        return value

    def validate(self, attrs):
        if ("audio_base64" in attrs) == ("audio_key" in attrs):
            raise serializers.ValidationError("Provide exactly one of audio_base64 or audio_key.")
        return attrs

    def create(self, validated_data):
        wav_bytes = validated_data.pop("audio_base64", None)
        key = validated_data.pop("audio_key", None)
        answer = Answer(**validated_data)
        if key:
            answer.audio.name = key  # already in the bucket; just reference it
        else:
            answer.audio.save(f"{uuid.uuid4().hex}.wav", ContentFile(wav_bytes), save=False)
        answer.save()
        return answer
