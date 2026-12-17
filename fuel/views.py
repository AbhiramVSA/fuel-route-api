from urllib.parse import urlencode

from django.core.cache import cache
from django.urls import reverse
from rest_framework.decorators import api_view, renderer_classes
from rest_framework.renderers import TemplateHTMLRenderer
from rest_framework.response import Response

from .planner import plan_trip
from .serializers import TripSerializer

CACHE_SECONDS = 60 * 60


def get_trip(request):
    query = TripSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    start, finish = query.validated_data["start"], query.validated_data["finish"]

    key = f"trip:{start['lat']},{start['lng']}:{finish['lat']},{finish['lng']}"
    return cache.get_or_set(key, lambda: plan_trip(start, finish), CACHE_SECONDS)


@api_view(["GET"])
def route(request):
    trip = get_trip(request)
    params = urlencode({"start": trip["start"]["name"], "finish": trip["finish"]["name"]})
    map_url = request.build_absolute_uri(f"{reverse('map')}?{params}")
    return Response({"map_url": map_url, **trip})


@api_view(["GET"])
@renderer_classes([TemplateHTMLRenderer])
def route_map(request):
    return Response({"trip": get_trip(request)}, template_name="fuel/map.html")
