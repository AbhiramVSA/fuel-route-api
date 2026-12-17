import re
import unicodedata
from functools import lru_cache

import numpy as np

from .models import Place

LAT_LNG = re.compile(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*")

SHORT_WORDS = {
    "saint": "st",
    "sainte": "ste",
    "fort": "ft",
    "mount": "mt",
    "north": "n",
    "south": "s",
    "east": "e",
    "west": "w",
}


def normalize(city):
    """'Saint Louis', 'St. Louis' and 'ST LOUIS' all become 'stlouis'."""
    city = unicodedata.normalize("NFKD", city).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9 ]", "", city.lower().replace("-", " ")).split()
    return "".join(SHORT_WORDS.get(word, word) for word in words)


def name_variants(city):
    # People write "Boise" for Boise City and "New York City" for New York.
    key = normalize(city)
    return [key, key + "city", key.removesuffix("city")]


def match_city(places, city, state):
    """Look up a city in a dict keyed by (normalized name, state)."""
    for key in name_variants(city):
        if (key, state) in places:
            return places[key, state]
    return None


@lru_cache(maxsize=1)
def load_places():
    places = {
        (key, state): {"name": f"{name}, {state}", "lat": lat, "lng": lng}
        for key, state, name, lat, lng in Place.objects.values_list(
            "key", "state", "name", "lat", "lng"
        )
    }
    coords = np.array([(place["lat"], place["lng"]) for place in places.values()])
    return places, coords


def find_location(text):
    """Resolve "City, ST" or "lat,lng", None if it's not in the US."""
    places, coords = load_places()

    if match := LAT_LNG.fullmatch(text):
        lat, lng = float(match[1]), float(match[2])
        # No border data here, so "in the US" means close to a US place.
        if (abs(coords - [lat, lng]) < 0.25).all(axis=1).any():
            return {"name": f"{lat}, {lng}", "lat": lat, "lng": lng}
        return None

    city, _, state = text.rpartition(",")
    return match_city(places, city, state.strip().upper())
