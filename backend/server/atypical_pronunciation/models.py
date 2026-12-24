from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Count, Q
from django.utils import timezone


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        """
        Create and save a User with the given email and password.
        """
        if not email:
            raise ValueError('Users must have an email address')

        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)  
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """
        Create and save a SuperUser with the given email and password.
        """
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
  """
  Custom User model that uses email as the unique identifier instead of username.
  """
  name = models.CharField(max_length=255)
  email = models.CharField(max_length=255, unique=True)
  password = models.CharField(max_length=255)
  username = None

  USERNAME_FIELD = 'email'
  REQUIRED_FIELDS = []

  objects = UserManager()

class Module(models.Model):
  """
  Represents a learning module with a difficulty level (Easy, Medium, Hard).
  """
  id = models.AutoField(primary_key=True)
  diff = models.CharField(max_length=50, default="Easy")
  
  def __str__(self) -> str:
    return self.diff



class Phrase(models.Model):
  """
  Represents a phrase used for pronunciation practice.
  Each phrase belongs to a module and has an associated audio file.
  """
  id = models.AutoField(primary_key=True)
  phrase = models.CharField(max_length=255)
  module = models.ForeignKey(Module, null=True, on_delete=models.CASCADE)
  audio = models.FileField(upload_to='mp3/', blank=True)
    
  def __str__(self):
    return self.phrase

class Progress(models.Model):
  """
  Tracks the user's progress by storing completed phrases and scores for each difficulty level.
  """
  user = models.ForeignKey(User, related_name='progress', on_delete=models.CASCADE, to_field='email')
  completed_phrases = models.ManyToManyField(Phrase)
  module_score = models.IntegerField(default=0)
  score_easy = models.IntegerField(default=0)
  score_medium = models.IntegerField(default=0)
  score_hard = models.IntegerField(default=0)

  def update_scores(self):
    """
    Recompute per-difficulty scores from completed phrases with a single query.
    """
    counts = self.completed_phrases.aggregate(
      easy=Count("id", filter=Q(module__diff="Easy")),
      medium=Count("id", filter=Q(module__diff="Medium")),
      hard=Count("id", filter=Q(module__diff="Hard")),
    )
    self.score_easy = counts["easy"]
    self.score_medium = counts["medium"]
    self.score_hard = counts["hard"]
    self.save(update_fields=["score_easy", "score_medium", "score_hard"])

  def __str__(self):
    return f"{self.user.email}'s Progress"
  
class Answer(models.Model):
  """
  A user's recorded attempt at a phrase. The WAV recording is stored as a file;
  the serializer decodes the client's base64 payload before saving.
  """
  user = models.ForeignKey(User, related_name="answers", on_delete=models.CASCADE, null=True, blank=True)
  question = models.ForeignKey(Phrase, related_name="answers", on_delete=models.CASCADE)
  audio = models.FileField(upload_to='decoded/', blank=True, null=True)
  created_at = models.DateTimeField(default=timezone.now, editable=False)

  class Status(models.TextChoices):
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"

  # Filled in asynchronously by the Celery worker (see tasks.score_answer).
  status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
  learner_transcript = models.TextField(blank=True)
  result = models.JSONField(null=True, blank=True)
  error = models.TextField(blank=True)
  processed_at = models.DateTimeField(null=True, blank=True)

  class Meta:
    ordering = ["-created_at", "-id"]

  def __str__(self):
    return f"Answer for: {self.question.phrase}"
