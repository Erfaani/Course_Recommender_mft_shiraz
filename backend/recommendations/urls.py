from django.urls import path

from recommendations import views

urlpatterns = [
    path("recommendations", views.RecommendationsView.as_view()),
    path("feedback", views.FeedbackView.as_view()),
    path("events", views.EventsView.as_view()),
]
