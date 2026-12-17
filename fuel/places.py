import re
import unicodedata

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
