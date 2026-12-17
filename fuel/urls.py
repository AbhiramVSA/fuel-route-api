from django.urls import path

from . import views

urlpatterns = [
    path("api/route/", views.route, name="route"),
    path("map/", views.route_map, name="map"),
    path("health/", views.health, name="health"),
]
