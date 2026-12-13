from django.urls import path

from catalog import views

urlpatterns = [
    path("courses", views.CourseListView.as_view()),
    path("courses/featured", views.FeaturedCoursesView.as_view()),
    path("courses/<slug:slug>", views.CourseDetailView.as_view()),
    path("categories", views.CategoryListView.as_view()),
    path("tracks", views.TrackListView.as_view()),
]
