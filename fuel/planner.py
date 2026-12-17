from functools import lru_cache

import numpy as np
from rest_framework.exceptions import APIException

from .models import Station
from .routing import get_route

RANGE_MILES = 500
MPG = 10
CORRIDOR_MILES = 10
START_MILES = 25

EARTH_RADIUS_MILES = 3958.8
MILES_PER_DEGREE = np.radians(1) * EARTH_RADIUS_MILES


class NoStationInRange(APIException):
    status_code = 422


@lru_cache(maxsize=1)
def load_stations():
    stations = list(
        Station.objects.values("name", "address", "city", "state", "price", "lat", "lng")
    )
    coords = np.array([(s["lat"], s["lng"]) for s in stations]).reshape(-1, 2)
    return stations, coords


def route_miles(lat, lng):
    """Distance from the start at every point of the route (haversine)."""
    lat, lng = np.radians(lat), np.radians(lng)
    a = (
        np.sin(np.diff(lat) / 2) ** 2
        + np.cos(lat[:-1]) * np.cos(lat[1:]) * np.sin(np.diff(lng) / 2) ** 2
    )
    steps = 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))
    return np.concatenate([[0], np.cumsum(steps)])


def stations_along(points):
    """Stations within the corridor, with their mile on the route, and the route length."""
    lat, lng = np.array(points).T
    miles = route_miles(lat, lng)
    length = miles[-1]

    # OSRM returns a point every few yards. One per mile is plenty here and
    # keeps the station x point matrix small.
    marks = np.linspace(0, length, int(length) + 2)
    lat = np.interp(marks, miles, lat)
    lng = np.interp(marks, miles, lng)

    stations, coords = load_stations()
    off_route = np.full(len(stations), np.inf)
    closest = np.zeros(len(stations), dtype=int)
    pad = CORRIDOR_MILES / MILES_PER_DEGREE

    # One bounding box around a cross-country route covers most of the US, so
    # go through it 100 miles at a time.
    for i in range(0, len(marks), 100):
        part_lat, part_lng = lat[i : i + 100], lng[i : i + 100]
        lng_pad = pad / np.cos(np.radians(part_lat.max() + pad))
        in_box = np.flatnonzero(
            (coords[:, 0] > part_lat.min() - pad)
            & (coords[:, 0] < part_lat.max() + pad)
            & (coords[:, 1] > part_lng.min() - lng_pad)
            & (coords[:, 1] < part_lng.max() + lng_pad)
        )
        if not len(in_box):
            continue

        station_lat, station_lng = coords[in_box].T[:, :, None]
        dy = station_lat - part_lat
        dx = (station_lng - part_lng) * np.cos(np.radians(station_lat))
        distance = np.hypot(dx, dy) * MILES_PER_DEGREE
        nearest = distance.min(axis=1)

        closer = nearest < off_route[in_box]
        off_route[in_box[closer]] = nearest[closer]
        closest[in_box[closer]] = i + distance.argmin(axis=1)[closer]

    nearby = [
        {**stations[i], "mile": float(marks[closest[i]])}
        for i in np.flatnonzero(off_route <= CORRIDOR_MILES)
    ]
    return nearby, float(length)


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


def plan_trip(start, finish):
    points, duration = get_route(start, finish)
    stations, length = stations_along(points)
    stops = [
        {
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
        for stop in pick_stops(stations, length)
    ]
    return {
        "start": start,
        "finish": finish,
        "distance_miles": round(length, 1),
        "duration_hours": round(duration / 3600, 1),
        "fuel_stops": stops,
        "total_gallons": round(sum(stop["gallons"] for stop in stops), 2),
        "total_fuel_cost": round(sum(stop["cost"] for stop in stops), 2),
        "geometry": {
            "type": "LineString",
            "coordinates": [(lng, lat) for lat, lng in points],
        },
    }
