from django.urls import path

from catalog import views

urlpatterns = [
    path("courses", views.CourseListView.as_view()),
    path("courses/featured", views.FeaturedCoursesView.as_view()),
    # `str`, not `slug`: most slugs are percent-encoded Persian, which the
    # `slug` converter rejects, so nearly every course page returned 404.
    path("courses/<str:slug>", views.CourseDetailView.as_view()),
    path("categories", views.CategoryListView.as_view()),
    path("tracks", views.TrackListView.as_view()),
]
