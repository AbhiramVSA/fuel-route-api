from rest_framework.decorators import api_view
from rest_framework.response import Response

from .planner import plan_trip
from .serializers import TripSerializer


@api_view(["GET"])
def route(request):
    query = TripSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    return Response(plan_trip(**query.validated_data))
