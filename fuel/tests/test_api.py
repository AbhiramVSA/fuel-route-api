from unittest.mock import patch

import polyline
import requests
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from fuel.models import Place, Station
from fuel.places import load_places
from fuel.planner import load_stations

# about 800 miles due east along 40N
OSRM_RESPONSE = {
    "code": "Ok",
    "routes": [
        {
            "geometry": polyline.encode([(40, -100), (40, -85)]),
            "duration": 43200,
        }
    ],
}


class RouteApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Place.objects.create(name="Hays", key="hays", state="KS", lat=40, lng=-100)
        Place.objects.create(name="St. Paul", key="stpaul", state="IN", lat=40, lng=-85)
        Station.objects.create(
            opis_id=1, name="First Gas", city="Hays", state="KS", price=3.5, lat=40, lng=-100
        )
        Station.objects.create(
            opis_id=2, name="Cheap Gas", city="Midway", state="MO", price=3, lat=40, lng=-92
        )
        Station.objects.create(
            opis_id=3, name="Pricey Gas", city="Midway", state="MO", price=4, lat=40, lng=-93
        )

    def setUp(self):
        for cached in (cache.clear, load_places.cache_clear, load_stations.cache_clear):
            cached()
            self.addCleanup(cached)
        patcher = patch("fuel.routing.session.get")
        self.osrm = patcher.start()
        self.osrm.return_value.json.return_value = OSRM_RESPONSE
        self.addCleanup(patcher.stop)

    def get(self, start="Hays, KS", finish="Saint Paul, in"):
        return self.client.get(reverse("route"), {"start": start, "finish": finish})

    def test_route_with_fuel_stop(self):
        response = self.get()

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["finish"]["name"], "St. Paul, IN")
        first, cheap = data["fuel_stops"]
        self.assertEqual([first["name"], cheap["name"]], ["First Gas", "Cheap Gas"])
        self.assertAlmostEqual(first["gallons"], cheap["mile"] / 10, places=1)
        self.assertAlmostEqual(data["total_gallons"], data["distance_miles"] / 10, places=1)
        self.assertAlmostEqual(data["total_fuel_cost"], first["cost"] + cheap["cost"], places=2)
        self.assertEqual(
            data["geometry"], {"type": "LineString", "coordinates": [[-100, 40], [-85, 40]]}
        )
        self.assertEqual(self.osrm.call_count, 1)

    def test_no_queries_once_data_is_in_memory(self):
        self.get()
        cache.clear()
        with self.assertNumQueries(0):
            self.get()

    def test_same_trip_written_differently_is_cached(self):
        for start in ["Hays, KS", "hays, ks", "  HAYS ,KS "]:
            self.assertEqual(self.get(start=start).status_code, 200)
        self.assertEqual(self.osrm.call_count, 1)

    def test_accepts_coordinates(self):
        response = self.get(start="40.01,-100.02")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["start"]["lat"], 40.01)

    def test_unknown_locations(self):
        for start in ["Nowhere, KS", "Toronto, ON", "43.65,-79.38", "Hays", ""]:
            with self.subTest(start=start):
                response = self.get(start=start)
                self.assertEqual(response.status_code, 400)
                self.assertIn("start", response.json())
        self.osrm.assert_not_called()

    def test_no_drivable_route(self):
        self.osrm.return_value.json.return_value = {"code": "NoRoute"}
        self.assertEqual(self.get().status_code, 400)

    def test_gap_without_stations(self):
        Station.objects.all().delete()
        response = self.get()
        self.assertEqual(response.status_code, 422)
        self.assertIn("No fuel station", response.json()["detail"])

    def test_osrm_network_errors(self):
        for error in [requests.ConnectionError, requests.Timeout]:
            with self.subTest(error=error):
                self.osrm.side_effect = error
                response = self.get()
                self.assertEqual(response.status_code, 502)
                self.assertIn("not available", response.json()["detail"])

    def test_osrm_server_errors(self):
        for body in [b"<h1>Bad Gateway</h1>", b'{"message": "overloaded"}', b""]:
            with self.subTest(body=body):
                upstream = requests.Response()
                upstream.status_code = 503
                upstream._content = body
                self.osrm.return_value = upstream
                response = self.get()
                self.assertEqual(response.status_code, 502)
                self.assertIn("not available", response.json()["detail"])

    def test_server_timing_header(self):
        self.assertRegex(
            self.get().headers["Server-Timing"], r"^osrm;dur=[\d.]+, compute;dur=[\d.]+$"
        )
        self.assertEqual(self.get().headers["Server-Timing"], 'cache;desc="hit"')

    def test_health(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "stations": 3})

    def test_map_page_reuses_the_cached_trip(self):
        map_url = self.get().json()["map_url"]
        response = self.client.get(map_url)
        self.assertContains(response, "Hays, KS to St. Paul, IN")
        self.assertContains(response, "Cheap Gas")
        self.assertEqual(self.osrm.call_count, 1)

    def test_map_page_accepts_head(self):
        response = self.client.head(self.get().json()["map_url"])
        self.assertEqual(response.status_code, 200)

    def test_map_page_with_unknown_location(self):
        response = self.client.get(reverse("map"), {"start": "Nowhere, KS", "finish": "Hays, KS"})
        self.assertEqual(response.status_code, 400)
