# Fuel route API

Give it a start and a finish in the US and it returns the driving route, the cheapest places to fuel up on the way, and what the fuel costs. There's also a map page for each route.

## Running it

You need [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run python manage.py migrate
uv run python manage.py load_stations
uv run python manage.py runserver
```

`load_stations` takes a few seconds and only has to run once. If you run it again with new prices, restart the server, since places and stations are kept in memory.

Tests: `uv run python manage.py test`

## Using it

```
curl -G http://127.0.0.1:8000/api/route/ \
  --data-urlencode "start=Dallas, TX" \
  --data-urlencode "finish=Denver, CO"
```

`start` and `finish` can be `City, ST` or `lat,lng`.

```json
{
  "map_url": "http://127.0.0.1:8000/map/?start=Dallas%2C+TX&finish=Denver%2C+CO",
  "start": {"name": "Dallas, TX", "lat": 32.793333, "lng": -96.766513},
  "finish": {"name": "Denver, CO", "lat": 39.76185, "lng": -104.881105},
  "distance_miles": 779.3,
  "duration_hours": 14.5,
  "fuel_stops": [
    {
      "name": "RaceTrac #2626",
      "address": "I-20 Exit 472",
      "city": "Dallas",
      "state": "TX",
      "lat": 32.793333,
      "lng": -96.766513,
      "mile": 0,
      "price_per_gallon": 2.864,
      "gallons": 7.29,
      "cost": 20.89
    },
    ... 4 more
  ],
  "total_gallons": 77.93,
  "total_fuel_cost": 213.27,
  "geometry": {"type": "LineString", "coordinates": [...]}
}
```

Open `map_url` in a browser to see the route and stops.

Unknown or non-US locations return a 400. If the route has no stations, or a stretch of more than 500 miles without one, you get a 422. If OSRM is down you get a 502.

The `Server-Timing` response header shows how long OSRM took and how long our own code took, or that the result came from the cache. `/health/` returns the number of loaded stations.

For Postman, import `postman_collection.json`. Its `base_url` variable points at the local server and can be set to https://fuel.abhiram-adab.tech once that's deployed.

## How stops are picked

From wherever you are, if a cheaper station is within range, buy just enough to get to it. If not, fill up and drive to the cheapest one you can reach. Near the end it only buys what it needs to finish.

## Assumptions

- 500 mile range, 10 mpg.
- The tank starts empty, so the cost covers the whole trip. The first fill-up is at the cheapest station in the first 25 miles (or the first one on the route if there's none that close) and counts as mile 0.
- A station is on the route if it's within 10 miles of it. The detour to the station isn't added to the distance.
- The price file has no coordinates, so each station sits at the center of its city. That matches 6,441 of the 6,626 US stations. The rest are skipped, mostly tiny places the census files don't list.
- Stations listed more than once use their lowest price. Canadian ones are dropped.
- For `lat,lng`, "in the US" means close to a US town, so a point just over the border can get through.

## Deploying

Set these and run gunicorn behind a proxy that handles https and sets `X-Forwarded-Proto`:

```
SECRET_KEY=something-long-and-random
DEBUG=false
ALLOWED_HOSTS=fuel.abhiram-adab.tech
CSRF_TRUSTED_ORIGINS=https://fuel.abhiram-adab.tech
```

```
uv run gunicorn config.wsgi
```

There are no static files to serve, the map page loads Leaflet from a CDN.

## Data and APIs

- Routing: the public [OSRM](https://project-osrm.org/) server, no key needed. Each new route makes one call, and results are cached for an hour.
- City coordinates: [US Census Gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html) files, included in `data/`.
- Map: Leaflet with OpenStreetMap tiles.
