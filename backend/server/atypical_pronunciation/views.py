from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .authentication import issue_token
from .models import Answer, Phrase, Progress, User
from . import uploads
from .tasks import score_answer
from .serializers import AnswerSerializer, PhraseSerializer, UserSerializer


class RegisterView(generics.CreateAPIView):
    """Create an account."""
    serializer_class = UserSerializer
    permission_classes = [AllowAny]
    authentication_classes: list = []


class LoginView(APIView):
    """Verify credentials and set the JWT in an httpOnly cookie."""
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(
        request={"application/json": {"type": "object", "properties": {
            "email": {"type": "string"}, "password": {"type": "string"}}, "required": ["email", "password"]}},
        responses={200: {"type": "object", "properties": {"jwt": {"type": "string"}}}},
    )
    def post(self, request):
        email = request.data.get("email")
        password = request.data.get("password")
        if not email or not password:
            return Response({"detail": "Email and password are required."}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(email=email).first()
        # One generic message so the endpoint doesn't reveal which emails exist.
        if user is None or not user.check_password(password) or not user.is_active:
            return Response({"detail": "Invalid email or password."}, status=status.HTTP_401_UNAUTHORIZED)

        token = issue_token(user)
        response = Response({"jwt": token})
        response.set_cookie(
            key=settings.AUTH_COOKIE_NAME,
            value=token,
            max_age=settings.JWT_LIFETIME_MINUTES * 60,
            httponly=True,
            secure=settings.AUTH_COOKIE_SECURE,
            samesite=settings.AUTH_COOKIE_SAMESITE,
        )
        return response


class LogoutView(APIView):
    """Clear the auth cookie."""
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(request=None, responses={200: {"type": "object", "properties": {"message": {"type": "string"}}}})
    def post(self, request):
        response = Response({"message": "success"})
        response.delete_cookie(settings.AUTH_COOKIE_NAME, samesite=settings.AUTH_COOKIE_SAMESITE)
        return response


class UserView(generics.RetrieveAPIView):
    """The currently authenticated user."""
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class UserProgressView(APIView):
    """Every phrase with a ``completed`` flag, plus per-difficulty scores."""

    @extend_schema(responses={200: {"type": "object"}})
    def get(self, request):
        progress = Progress.objects.filter(user=request.user).first()
        completed = set(progress.completed_phrases.values_list("id", flat=True)) if progress else set()

        phrases = PhraseSerializer(Phrase.objects.all(), many=True).data
        return Response({
            "phrases": [{**p, "completed": p["id"] in completed} for p in phrases],
            "score_easy": progress.score_easy if progress else 0,
            "score_medium": progress.score_medium if progress else 0,
            "score_hard": progress.score_hard if progress else 0,
        })


class UpdateProgressView(APIView):
    """Mark a phrase as completed for the current user."""

    @extend_schema(
        request={"application/json": {"type": "object", "properties": {"phrase_id": {"type": "integer"}}, "required": ["phrase_id"]}},
        responses={200: {"type": "object"}},
    )
    def post(self, request):
        try:
            phrase = Phrase.objects.get(id=request.data.get("phrase_id"))
        except (Phrase.DoesNotExist, ValueError, TypeError):
            return Response({"error": "Phrase not found"}, status=status.HTTP_404_NOT_FOUND)

        progress, _ = Progress.objects.get_or_create(user=request.user)
        progress.completed_phrases.add(phrase)
        progress.update_scores()
        return Response({
            "status": "phrase added",
            "easy_score": progress.score_easy,
            "medium_score": progress.score_medium,
            "hard_score": progress.score_hard,
        })


class PhraseList(generics.ListAPIView):
    queryset = Phrase.objects.select_related("module").order_by("id")
    serializer_class = PhraseSerializer


class PhraseDetail(generics.RetrieveAPIView):
    queryset = Phrase.objects.all()
    serializer_class = PhraseSerializer


class AnswerListCreate(generics.ListCreateAPIView):
    """List the caller's answers, or submit a base64 WAV recording for scoring.

    Submitting returns ``202 Accepted`` straight away; scoring happens in a
    background worker. Poll ``GET answers/{id}/`` until ``status`` is ``done``.
    """
    serializer_class = AnswerSerializer

    def get_queryset(self):
        return Answer.objects.filter(user=self.request.user).select_related("question")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        answer = serializer.save(user=request.user)
        # Enqueue only once the row is committed, or the worker may not find it.
        transaction.on_commit(lambda: score_answer.delay(answer.id))
        return Response(serializer.data, status=status.HTTP_202_ACCEPTED)


class UploadUrlView(APIView):
    """Get a short-lived presigned S3 POST to upload a recording directly."""

    @extend_schema(request=None, responses={200: {"type": "object"}, 501: {"type": "object"}})
    def post(self, request):
        if not settings.USE_S3:
            return Response(
                {"detail": "Direct uploads are not configured; send audio_base64 instead."},
                status=status.HTTP_501_NOT_IMPLEMENTED,
            )
        return Response(uploads.create_presigned_upload(request.user.id))


class AnswerDetail(APIView):
    """An answer and, once the worker has finished, its pronunciation score."""

    @extend_schema(responses={200: {"type": "object"}})
    def get(self, request, pk):
        # Scoped to the caller: other users' answers are indistinguishable from missing ones.
        answer = Answer.objects.filter(pk=pk, user=request.user).select_related("question").first()
        if answer is None:
            raise NotFound("Answer not found.")

        body = {"status": answer.status, "answer_details": AnswerSerializer(answer).data}
        if answer.status == Answer.Status.DONE:
            result = answer.result or {}
            body.update(
                learner_transcript=answer.learner_transcript,
                comparison_results=result.get("words", []),
                extra_words=result.get("extra_words", []),
                overall_score=result.get("overall_score", 0),
            )
        elif answer.status == Answer.Status.FAILED:
            body["error"] = "Scoring failed. Please try recording again."
        return Response(body)
