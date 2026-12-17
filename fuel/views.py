from time import perf_counter
from urllib.parse import urlencode

from django.core.cache import cache
from django.urls import reverse
from rest_framework.decorators import api_view, renderer_classes
from rest_framework.renderers import TemplateHTMLRenderer
from rest_framework.response import Response

from .planner import load_stations, plan_trip
from .routing import get_route
from .serializers import TripSerializer

CACHE_SECONDS = 60 * 60


def get_trip(request):
    """Returns the trip and the Server-Timing header for it."""
    query = TripSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    start, finish = query.validated_data["start"], query.validated_data["finish"]

    key = f"trip:{start['lat']},{start['lng']}:{finish['lat']},{finish['lng']}"
    if trip := cache.get(key):
        return trip, 'cache;desc="hit"'

    began = perf_counter()
    route = get_route(start, finish)
    routed = perf_counter()
    trip = plan_trip(start, finish, route)
    planned = perf_counter()

    cache.set(key, trip, CACHE_SECONDS)
    osrm, compute = (routed - began) * 1000, (planned - routed) * 1000
    return trip, f"osrm;dur={osrm:.1f}, compute;dur={compute:.1f}"


@api_view(["GET"])
def route(request):
    trip, timing = get_trip(request)
    params = urlencode({"start": trip["start"]["name"], "finish": trip["finish"]["name"]})
    map_url = request.build_absolute_uri(f"{reverse('map')}?{params}")
    return Response({"map_url": map_url, **trip}, headers={"Server-Timing": timing})


@api_view(["GET", "HEAD"])
@renderer_classes([TemplateHTMLRenderer])
def route_map(request):
    trip, _ = get_trip(request)
    return Response({"trip": trip}, template_name="fuel/map.html")


@api_view(["GET"])
def health(request):
    stations, _ = load_stations()
    return Response({"status": "ok", "stations": len(stations)})
