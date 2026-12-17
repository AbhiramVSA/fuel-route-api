from django.test import SimpleTestCase, TestCase

from fuel.models import Station
from fuel.planner import NoStationInRange, load_stations, pick_stops, stations_along


def station(mile, price):
    return {"mile": mile, "price": price}


class PickStopsTests(SimpleTestCase):
    def miles(self, stops):
        return [stop["mile"] for stop in stops]

    def test_no_stop_needed_within_range(self):
        self.assertEqual(pick_stops([station(100, 3)], 500), [])

    def test_buys_only_enough_to_finish(self):
        stops = pick_stops([station(400, 3)], 600)
        self.assertEqual(self.miles(stops), [400])
        self.assertAlmostEqual(stops[0]["gallons"], 10)
        self.assertAlmostEqual(stops[0]["cost"], 30)

    def test_picks_cheapest_station_in_range(self):
        stops = pick_stops([station(200, 3.5), station(300, 3), station(450, 4)], 700)
        self.assertEqual(self.miles(stops), [300])

    def test_buys_just_enough_to_reach_cheaper_station(self):
        stops = pick_stops([station(400, 4), station(600, 3)], 1000)
        self.assertEqual(self.miles(stops), [400, 600])
        self.assertAlmostEqual(stops[0]["gallons"], 10)
        self.assertAlmostEqual(stops[1]["gallons"], 40)

    def test_fills_up_when_everything_ahead_costs_more(self):
        stops = pick_stops([station(400, 3), station(800, 4)], 1200)
        self.assertEqual(self.miles(stops), [400, 800])
        self.assertAlmostEqual(stops[0]["gallons"], 40)
        self.assertAlmostEqual(stops[1]["gallons"], 30)

    def test_gap_longer_than_range(self):
        with self.assertRaisesMessage(NoStationInRange, "after mile 300"):
            pick_stops([station(300, 3), station(850, 3)], 1000)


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

        nearby, length = stations_along([[-100, 40], [-95, 40]])

        self.assertAlmostEqual(length, 265, delta=1)
        self.assertEqual([s["name"] for s in nearby], ["S1"])
        self.assertAlmostEqual(nearby[0]["mile"], 106, delta=1)
