# US Route & Fuel Stop Planner API

Django REST API that plans a driving route between two US locations, returns route geometry for map display, and recommends cost-optimized fuel stops based on the provided OPIS fuel price dataset.

## Features

- **Route planning** via [OpenRouteService](https://openrouteservice.org/) (free tier)
- **Fuel optimization** with a 500-mile vehicle range and 10 MPG assumption
- **GeoJSON map output** with route line, start/end markers, and fuel stop points
- **Fast runtime** — external API usage per request: 2 geocoding calls + 1 routing call
- **Local fuel price data** loaded from `fuel-prices-for-be-assessment.csv`

## Requirements

- Python 3.11+
- OpenRouteService API key (free): https://openrouteservice.org/dev/#/signup

## Setup

```bash
cd django
python -m venv .venv

# Windows
.venv\Scripts\activate

pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` and set your `ORS_API_KEY`.

```bash
python manage.py migrate
python manage.py load_fuel_stations
python manage.py runserver
```

### Loading fuel stations

The loader geocodes unique `City, State` pairs via **Nominatim** (free, no ORS key needed) and caches results in `data/geocode_cache.json`. The first full load can take ~1–2 hours due to Nominatim rate limits; interrupted runs resume from cache.

```bash
# Full dataset (~8k rows, ~4.3k unique city/state pairs)
python manage.py load_fuel_stations --geocode-backend arcgis

# Quick local test
python manage.py load_fuel_stations --limit 500
```

> **ORS API key** is only required for live route planning (`POST /api/route/`), not for loading fuel data.

## API

## Postman start server :
python manage.py runserver

### `POST http://127.0.0.1:8000/api/route/`

**Request**

```json
{
  "start": "New York, NY",
  "end": "Los Angeles, CA"
}
```

Coordinates are also supported:

```json
{
  "start": {"latitude": 40.7128, "longitude": -74.0060},
  "end": {"latitude": 34.0522, "longitude": -118.2437}
}
```

**Response (abbreviated)**

```json
{
  "route": {
    "distance_miles": 2790.5,
    "duration_seconds": 151200,
    "geometry": { "type": "LineString", "coordinates": [[...]] }
  },
  "fuel_stops": [
    {
      "stop_number": 1,
      "name": "CHEAP TRAVEL CENTER",
      "city": "Amarillo",
      "state": "TX",
      "retail_price": 2.85,
      "miles_from_start": 420.5,
      "gallons_purchased": 50.0,
      "cost_usd": 142.5
    }
  ],
  "total_fuel_cost_usd": 412.33,
  "total_gallons_consumed": 279.05,
  "vehicle": { "max_range_miles": 500, "mpg": 10 },
  "map": {
    "geojson": { "type": "FeatureCollection", "features": [...] },
    "preview_url": "https://www.openstreetmap.org/directions?..."
  }
}
```

## Postman / Loom demo

1. Start the server: `python manage.py runserver`
2. `POST http://127.0.0.1:8000/api/route/`
3. Body → raw → JSON with `start` and `end` US locations
4. Show `map.geojson` in a GeoJSON viewer or `map.preview_url` in a browser
5. Walk through:
   - `route_planner/views.py` — API entry point
   - `route_planner/services/trip_planner.py` — orchestration
   - `route_planner/services/fuel_optimizer.py` — cost-based stop selection
   - `load_fuel_stations` management command — CSV ingest

## Tests

```bash
python manage.py test route_planner
```

## Algorithm notes

1. Geocode start and end (or accept coordinates — **0 geocoding calls**)
2. Request one driving route from OpenRouteService
3. Filter fuel stations near the route corridor (bounding box + distance to polyline)
4. Project stations onto the route to get mile markers
5. Greedily choose the cheapest reachable station whenever the vehicle cannot reach the destination on the current tank (500-mile range, full tank at start)
