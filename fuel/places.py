import re
import unicodedata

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


def find_location(text):
    """Resolve "City, ST" or "lat,lng" from the places table, None if not in the US."""
    if match := LAT_LNG.fullmatch(text):
        lat, lng = float(match[1]), float(match[2])
        # No border data here, so "in the US" means close to a US place.
        near = Place.objects.filter(
            lat__range=(lat - 0.25, lat + 0.25), lng__range=(lng - 0.25, lng + 0.25)
        )
        if near.exists():
            return {"name": f"{lat}, {lng}", "lat": lat, "lng": lng}
        return None

    city, _, state = text.rpartition(",")
    variants = name_variants(city)
    places = {
        place.key: place
        for place in Place.objects.filter(state=state.strip().upper(), key__in=variants)
    }
    for key in variants:
        if key in places:
            place = places[key]
            return {"name": str(place), "lat": place.lat, "lng": place.lng}
    return None
