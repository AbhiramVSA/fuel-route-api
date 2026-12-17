import math
import os
import random
from unittest.mock import patch

from django.test import SimpleTestCase

from fuel.planner import MPG, NoStationInRange, pick_stops

# BRUTE_FORCE_CASES=5000 for a longer run
CASES = int(os.environ.get("BRUTE_FORCE_CASES", 300))
RANGE = 20
START = 3


def cheapest_cost(stations, length):
    """Tries every amount of fuel at every mile."""
    stations = sorted(stations, key=lambda s: (s["mile"], s["price"]))
    near_start = [s for s in stations if s["mile"] <= START] or stations[:1]
    if not near_start:
        return math.inf

    prices = {0: min(s["price"] for s in near_start)}
    for s in stations[len(near_start) :]:
        prices.setdefault(s["mile"], s["price"])

    # costs[fuel] is the cheapest way to be at this mile with that much fuel left
    costs = [0] + [math.inf] * RANGE
    for mile in range(length):
        if mile in prices:
            for fuel in range(1, RANGE + 1):
                costs[fuel] = min(costs[fuel], costs[fuel - 1] + prices[mile] / MPG)
        costs = costs[1:] + [math.inf]
    return min(costs)


@patch("fuel.planner.RANGE_MILES", RANGE)
@patch("fuel.planner.START_MILES", START)
class BruteForceTests(SimpleTestCase):
    def test_matches_brute_force(self):
        rng = random.Random(1)
        for _ in range(CASES):
            length = rng.randint(1, 100)
            stations = [
                {"mile": rng.randint(0, length), "price": rng.randint(1, 9)}
                for _ in range(rng.randint(0, 20))
            ]
            try:
                cost = sum(stop["cost"] for stop in pick_stops(stations, length))
            except NoStationInRange:
                cost = math.inf
            self.assertAlmostEqual(
                cost, cheapest_cost(stations, length), msg=f"{length} miles, {stations}"
            )
