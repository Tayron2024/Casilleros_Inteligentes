from django.urls import path

from . import views

urlpatterns = [
    path('sala/', views.sala, name='sala'),
    path('gestion/', views.gestion, name='gestion'),
]
