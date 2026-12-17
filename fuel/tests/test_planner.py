import numpy as np
from django.test import SimpleTestCase, TestCase

from fuel.models import Station
from fuel.planner import (
    NoStationInRange,
    load_stations,
    pick_stops,
    stations_along,
    to_geojson,
)


def station(mile, price):
    return {"mile": mile, "price": price}


class PickStopsTests(SimpleTestCase):
    def miles(self, stops):
        return [stop["mile"] for stop in stops]

    def gallons(self, stops):
        return [round(stop["gallons"], 6) for stop in stops]

    def test_short_trip_pays_for_every_mile(self):
        stops = pick_stops([station(0, 3), station(100, 4)], 300)
        self.assertEqual(self.miles(stops), [0])
        self.assertEqual(self.gallons(stops), [30])
        self.assertAlmostEqual(stops[0]["cost"], 90)

    def test_starts_at_cheapest_station_near_start(self):
        stops = pick_stops([station(0, 3.5), station(20, 3), station(60, 3.2)], 300)
        self.assertEqual(self.miles(stops), [0])
        self.assertEqual(stops[0]["price"], 3)

    def test_uses_first_station_when_none_near_start(self):
        stops = pick_stops([station(80, 3.5), station(200, 4)], 300)
        self.assertEqual(self.miles(stops), [0])
        self.assertEqual(stops[0]["price"], 3.5)
        self.assertEqual(self.gallons(stops), [30])

    def test_buys_just_enough_to_reach_cheaper_station(self):
        stops = pick_stops([station(0, 4), station(200, 3)], 600)
        self.assertEqual(self.miles(stops), [0, 200])
        self.assertEqual(self.gallons(stops), [20, 40])

    def test_fills_up_when_everything_ahead_costs_more(self):
        stops = pick_stops([station(0, 3), station(300, 4), station(400, 3.5)], 700)
        self.assertEqual(self.miles(stops), [0, 400])
        self.assertEqual(self.gallons(stops), [50, 20])

    def test_gap_longer_than_range(self):
        with self.assertRaisesMessage(NoStationInRange, "after mile 300"):
            pick_stops([station(0, 4), station(300, 3), station(850, 3)], 1000)

    def test_no_stations(self):
        with self.assertRaisesMessage(NoStationInRange, "No fuel stations along this route"):
            pick_stops([], 300)


class ToGeojsonTests(SimpleTestCase):
    def test_drops_points_on_a_straight_line(self):
        geometry = to_geojson(np.array([(40, -100), (40, -99), (40, -98), (41, -98)]))
        self.assertEqual(geometry["coordinates"], ((-100, 40), (-98, 40), (-98, 41)))

    def test_start_and_finish_at_the_same_point(self):
        geometry = to_geojson(np.array([(40, -100), (40, -100)]))
        self.assertEqual(geometry["coordinates"], ((-100, 40), (-100, 40)))


class StationsAlongTests(TestCase):
    def setUp(self):
        load_stations.cache_clear()
        self.addCleanup(load_stations.cache_clear)

    def test_only_stations_in_corridor(self):
        # The route runs east along 40N, 0.1 degrees of latitude is about 7 miles.
        for opis_id, lat, lng in [(1, 40.1, -98), (2, 40.3, -97), (3, 40, -94)]:
            Station.objects.create(
                opis_id=opis_id, name=f"S{opis_id}", price=3, lat=lat, lng=lng
            )

        nearby, length = stations_along(np.array([(40, -100), (40, -95)]))

        self.assertAlmostEqual(length, 265, delta=1)
        self.assertEqual([s["name"] for s in nearby], ["S1"])
        self.assertAlmostEqual(nearby[0]["mile"], 106, delta=1)
