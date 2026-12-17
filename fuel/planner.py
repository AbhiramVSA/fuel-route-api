from functools import lru_cache

import numpy as np
import polyline
import shapely
from rest_framework.exceptions import APIException
from scipy.spatial import KDTree
from shapely.geometry import mapping

from .models import Station

RANGE_MILES = 500
MPG = 10
CORRIDOR_MILES = 10
START_MILES = 25
EARTH_RADIUS_MILES = 3958.8


class NoStationInRange(APIException):
    status_code = 422


@lru_cache(maxsize=1)
def load_stations():
    stations = list(
        Station.objects.values("name", "address", "city", "state", "price", "lat", "lng")
    )
    positions = to_xyz([s["lat"] for s in stations], [s["lng"] for s in stations])
    return stations, positions


def to_xyz(lat, lng):
    """3D positions in miles, so distances are plain straight lines."""
    lat, lng = np.radians(lat), np.radians(lng)
    return EARTH_RADIUS_MILES * np.column_stack(
        [np.cos(lat) * np.cos(lng), np.cos(lat) * np.sin(lng), np.sin(lat)]
    )


def stations_along(points):
    """Stations within the corridor, with their mile on the route, and the route length."""
    lat, lng = points.T
    steps = np.linalg.norm(np.diff(to_xyz(lat, lng), axis=0), axis=1)
    miles = np.concatenate([[0], steps.cumsum()])
    length = float(miles[-1])

    # OSRM points are unevenly spaced, one per mile is enough to match stations.
    marks = np.linspace(0, length, int(length) + 2)
    route = to_xyz(np.interp(marks, miles, lat), np.interp(marks, miles, lng))

    stations, positions = load_stations()
    # distance is infinite for stations outside the corridor
    distance, nearest = KDTree(route).query(positions, distance_upper_bound=CORRIDOR_MILES)
    nearby = [
        {**stations[i], "mile": float(marks[nearest[i]])}
        for i in np.flatnonzero(np.isfinite(distance))
    ]
    return nearby, length


def pick_stops(stations, length):
    """
    Cheapest way to drive `length` miles, starting with an empty tank.

    At each stop: if something cheaper is in range, buy just enough to reach it.
    Otherwise fill up and go to the cheapest station in range.
    """
    stations = sorted(stations, key=lambda s: (s["mile"], s["price"]))
    near_start = [s for s in stations if s["mile"] <= START_MILES] or stations[:1]
    if not near_start:
        raise NoStationInRange("No fuel stations along this route")

    # The first fill-up counts as mile 0 so that every mile gets paid for.
    here = {**min(near_start, key=lambda s: s["price"]), "mile": 0}
    # A free finish means we never buy more than what is needed to get there.
    finish = {"mile": length, "price": 0}
    points = stations[len(near_start) :] + [finish]

    fuel = 0  # in miles
    stops = []
    while here["mile"] < length:
        reachable = [p for p in points if 0 < p["mile"] - here["mile"] <= RANGE_MILES]
        if not reachable:
            raise NoStationInRange(
                f"No fuel station within {RANGE_MILES} miles after mile {here['mile']:.0f}"
            )

        target = next((p for p in reachable if p["price"] < here["price"]), None)
        if target:
            needed = target["mile"] - here["mile"]
        else:
            target = min(reachable, key=lambda p: (p["price"], -p["mile"]))
            needed = RANGE_MILES

        if needed > fuel:
            gallons = (needed - fuel) / MPG
            stops.append({**here, "gallons": gallons, "cost": gallons * here["price"]})
            fuel = needed

        fuel -= target["mile"] - here["mile"]
        here = target

    return stops


def to_geojson(points):
    """Drops points that move the line by less than about 70 feet."""
    line = shapely.LineString(points[:, ::-1])
    return mapping(shapely.simplify(line, 0.0002, preserve_topology=False))


def format_stop(stop):
    return {
        "name": stop["name"],
        "address": stop["address"],
        "city": stop["city"],
        "state": stop["state"],
        "lat": stop["lat"],
        "lng": stop["lng"],
        "mile": round(stop["mile"], 1),
        "price_per_gallon": round(stop["price"], 3),
        "gallons": round(stop["gallons"], 2),
        "cost": round(stop["cost"], 2),
    }


def plan_trip(start, finish, route):
    points = np.array(polyline.decode(route["geometry"]))
    stations, length = stations_along(points)
    stops = [format_stop(stop) for stop in pick_stops(stations, length)]
    return {
        "start": start,
        "finish": finish,
        "distance_miles": round(length, 1),
        "duration_hours": round(route["duration"] / 3600, 1),
        "fuel_stops": stops,
        "total_gallons": round(sum(stop["gallons"] for stop in stops), 2),
        "total_fuel_cost": round(sum(stop["cost"] for stop in stops), 2),
        "geometry": to_geojson(points),
    }
