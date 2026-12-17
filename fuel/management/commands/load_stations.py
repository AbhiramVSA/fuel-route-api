import csv
import io
import re
import zipfile
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from fuel.models import Place, Station
from fuel.places import name_variants, normalize

DATA_DIR = settings.BASE_DIR / "data"
PRICES_CSV = DATA_DIR / "fuel-prices-for-be-assessment.csv"
PLACES_ZIP = DATA_DIR / "2025_Gaz_place_national.zip"
TOWNSHIPS_ZIP = DATA_DIR / "2025_Gaz_cousubs_national.zip"

PLACE_TYPE = re.compile(
    r" (city|town|village|borough|(charter )?township|municipality|plantation"
    r"|corporation|CDP)( \(balance\))?$"
)


def read_gazetteer(path):
    with zipfile.ZipFile(path) as archive:
        with archive.open(archive.namelist()[0]) as f:
            return list(csv.DictReader(io.TextIOWrapper(f, "utf-8"), delimiter="|"))


def clean_name(name):
    # Merged city-county governments, "Nashville-Davidson metropolitan
    # government (balance)" is just Nashville to everyone else.
    if re.search(r"government|county|\(balance\)", name, re.IGNORECASE):
        name = re.split(r"[-/,]", name)[0]
    return PLACE_TYPE.sub("", name)


def build_places():
    places = {}

    def add(row):
        name = clean_name(row["NAME"])
        key = (normalize(name), row["USPS"])
        if key not in places:
            places[key] = Place(
                name=name,
                state=row["USPS"],
                key=key[0],
                lat=float(row["INTPTLAT"]),
                lng=float(row["INTPTLONG"]),
            )

    # A few names repeat within a state, keep the biggest one.
    for row in sorted(read_gazetteer(PLACES_ZIP), key=lambda r: -int(r["ALAND"])):
        add(row)

    # Townships fill in what the places file misses. Names like "Washington
    # township" repeat all over a state, so only unambiguous ones are used.
    townships = [r for r in read_gazetteer(TOWNSHIPS_ZIP) if r["FUNCSTAT"] == "A"]
    counts = Counter((r["USPS"], clean_name(r["NAME"])) for r in townships)
    for row in townships:
        if counts[row["USPS"], clean_name(row["NAME"])] == 1:
            add(row)

    return places


def read_stations(states):
    """Cheapest row per OPIS id, US only."""
    stations = {}
    with open(PRICES_CSV, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            row = {column: value.strip() for column, value in row.items()}
            row["price"] = float(row["Retail Price"])
            opis_id = row["OPIS Truckstop ID"]
            if row["State"] not in states:
                continue
            if opis_id not in stations or row["price"] < stations[opis_id]["price"]:
                stations[opis_id] = row
    return stations.values()


class Command(BaseCommand):
    help = "Load US places and fuel stations from the files in data/"

    @transaction.atomic
    def handle(self, *args, **options):
        places = build_places()
        Place.objects.all().delete()
        Place.objects.bulk_create(places.values())
        self.stdout.write(f"{len(places)} places loaded")

        rows = read_stations(states={state for _, state in places})
        stations = []
        missed = []
        for row in rows:
            variants = [(key, row["State"]) for key in name_variants(row["City"])]
            place = next((places[v] for v in variants if v in places), None)
            if place is None:
                missed.append(f"{row['City']}, {row['State']}")
                continue
            stations.append(
                Station(
                    opis_id=row["OPIS Truckstop ID"],
                    name=row["Truckstop Name"],
                    address=row["Address"],
                    city=row["City"],
                    state=row["State"],
                    price=row["price"],
                    lat=place.lat,
                    lng=place.lng,
                )
            )

        Station.objects.all().delete()
        Station.objects.bulk_create(stations)
        self.stdout.write(
            f"{len(stations)} of {len(rows)} stations loaded "
            f"({len(stations) / len(rows):.1%} matched to a place)"
        )
        if options["verbosity"] > 1:
            self.stdout.write("No match for: " + "; ".join(sorted(set(missed))))
