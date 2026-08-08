from django.urls import path

from questionnaire import views

urlpatterns = [
    path("questionnaire", views.QuestionnaireView.as_view()),
    path("sessions", views.SessionStartView.as_view()),
    path("answers", views.AnswersView.as_view()),
]
