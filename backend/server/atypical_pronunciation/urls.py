from django.urls import path

from . import views

urlpatterns = [
    path("register/", views.RegisterView.as_view(), name="register"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("user/", views.UserView.as_view(), name="user"),
    path("get_progress/", views.UserProgressView.as_view(), name="progress"),
    path("update_progress/", views.UpdateProgressView.as_view(), name="update-progress"),
    path("phrases/", views.PhraseList.as_view(), name="phrase-list"),
    path("phrases/<int:pk>/", views.PhraseDetail.as_view(), name="phrase-detail"),
    path("answers/", views.AnswerListCreate.as_view(), name="answer-list"),
    path("answers/upload-url/", views.UploadUrlView.as_view(), name="answer-upload-url"),
    path("answers/post/", views.AnswerListCreate.as_view(), name="answer-post"),  # legacy alias
    path("answers/<int:pk>/", views.AnswerDetail.as_view(), name="answer-detail"),
]
