import numpy as np
import polyline
import requests
from rest_framework.exceptions import APIException

OSRM_URL = "https://router.project-osrm.org/route/v1/driving"

# One session keeps the connection open between requests.
session = requests.Session()
session.headers["User-Agent"] = "fuel-route-api"


class RoutingError(APIException):
    status_code = 502
    default_detail = "The routing service is not available"


class NoRoute(APIException):
    status_code = 400
    default_detail = "There is no drivable route between these locations"


def get_route(start, finish):
    """Returns the route as an array of (lat, lng) points and the duration in seconds."""
    ends = f"{start['lng']},{start['lat']};{finish['lng']},{finish['lat']}"
    try:
        response = session.get(
            f"{OSRM_URL}/{ends}",
            # an encoded polyline is about a third of the size of geojson
            params={"overview": "full", "geometries": "polyline"},
            timeout=15,
        )
        data = response.json()
    except requests.RequestException as e:
        raise RoutingError from e

    if data["code"] == "NoRoute":
        raise NoRoute
    if data["code"] != "Ok":
        raise RoutingError(f"The routing service returned {data['code']}")

    route = data["routes"][0]
    return np.array(polyline.decode(route["geometry"])), route["duration"]
