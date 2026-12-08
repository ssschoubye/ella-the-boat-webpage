from django.urls import path

from . import views

urlpatterns = [
    path("", views.suggestion_list, name="forslag"),
    path("ny/", views.suggestion_create, name="forslag_create"),
]
