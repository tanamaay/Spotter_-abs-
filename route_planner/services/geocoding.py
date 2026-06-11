import json
import time
from pathlib import Path

import requests
from django.conf import settings
from geopy.exc import GeocoderServiceError, GeocoderTimedOut
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import ArcGIS, Nominatim


class GeocodingError(Exception):
    pass


_geolocator_nominatim = Nominatim(user_agent="django-fuel-route-planner-assessment")
_geolocator_arcgis = ArcGIS()
_geocode_nominatim = RateLimiter(
    _geolocator_nominatim.geocode, min_delay_seconds=1.2
)
_geocode_arcgis = RateLimiter(_geolocator_arcgis.geocode, min_delay_seconds=0.2)

_memory_cache: dict[str, list[float]] | None = None


def _cache_path() -> Path:
    path = Path(settings.GEOCODE_CACHE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _ensure_memory_cache() -> dict[str, list[float]]:
    global _memory_cache
    if _memory_cache is None:
        path = _cache_path()
        _memory_cache = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )
    return _memory_cache


def flush_geocode_cache() -> None:
    global _memory_cache
    if _memory_cache is not None:
        _cache_path().write_text(json.dumps(_memory_cache, indent=2), encoding="utf-8")


def _cache_coords(cache_key: str, lat: float, lon: float) -> tuple[float, float]:
    cache = _ensure_memory_cache()
    cache[cache_key] = [lat, lon]
    if len(cache) % 25 == 0:
        flush_geocode_cache()
    return lat, lon


def _read_cache(cache_key: str) -> tuple[float, float] | None:
    cache = _ensure_memory_cache()
    if cache_key in cache:
        lat, lon = cache[cache_key]
        return lat, lon
    return None


def _normalize_city_state(city: str, state: str) -> tuple[str, str]:
    return city.strip(), state.strip().upper()


def _location_cache_key(city: str, state: str) -> str:
    city, state = _normalize_city_state(city, state)
    return f"location:{city.lower()},{state.lower()}"


def _legacy_cache_keys(city: str, state: str) -> tuple[str, ...]:
    city, state = _normalize_city_state(city, state)
    query = f"{city}, {state}, USA"
    return (
        _location_cache_key(city, state),
        f"nominatim:{query.lower()}",
        f"ors-bulk:{query.lower()}",
        f"ors:{query.lower()}",
    )


def _read_location_cache(city: str, state: str) -> tuple[float, float] | None:
    for cache_key in _legacy_cache_keys(city, state):
        cached = _read_cache(cache_key)
        if cached:
            return cached
    return None


def geocode_with_nominatim(query: str, *, max_retries: int = 5) -> tuple[float, float]:
    normalized_query = " ".join(query.split())
    cache_key = f"nominatim:{normalized_query.lower()}"
    cached = _read_cache(cache_key)
    if cached:
        return cached

    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            location = _geocode_nominatim(
                normalized_query, country_codes="us", timeout=15
            )
            if not location:
                raise GeocodingError(f"Could not geocode location: {normalized_query}")
            return _cache_coords(cache_key, location.latitude, location.longitude)
        except (GeocoderTimedOut, GeocoderServiceError) as exc:
            last_error = exc
            if "429" in str(exc).lower() and attempt < max_retries - 1:
                time.sleep(60 * (attempt + 1))
                continue
            raise GeocodingError(str(exc)) from exc

    raise GeocodingError(str(last_error or "Geocoding failed"))


def geocode_with_arcgis(query: str, *, max_retries: int = 3) -> tuple[float, float]:
    normalized_query = " ".join(query.split())
    parts = normalized_query.replace(", USA", "").rsplit(", ", 1)
    if len(parts) == 2:
        cached = _read_location_cache(parts[0], parts[1])
        if cached:
            return cached

    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            location = _geocode_arcgis(normalized_query, timeout=15)
            if not location:
                raise GeocodingError(f"Could not geocode location: {normalized_query}")
            if len(parts) == 2:
                return _cache_coords(
                    _location_cache_key(parts[0], parts[1]),
                    location.latitude,
                    location.longitude,
                )
            return _cache_coords(
                f"arcgis:{normalized_query.lower()}",
                location.latitude,
                location.longitude,
            )
        except (GeocoderTimedOut, GeocoderServiceError) as exc:
            last_error = exc
            if attempt < max_retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise GeocodingError(str(exc)) from exc

    raise GeocodingError(str(last_error or "Geocoding failed"))


def geocode_with_ors(query: str) -> tuple[float, float]:
    normalized = " ".join(query.split())
    cache_key = f"ors-bulk:{normalized.lower()}"
    cached = _read_cache(cache_key)
    if cached:
        return cached

    if not settings.ORS_API_KEY:
        raise GeocodingError(
            "ORS_API_KEY is not configured. Sign up at https://openrouteservice.org/dev/"
        )

    response = requests.get(
        "https://api.openrouteservice.org/geocode/search",
        params={"text": normalized, "boundary.country": "US", "size": 1},
        headers={"Authorization": settings.ORS_API_KEY},
        timeout=15,
    )
    if response.status_code == 429:
        raise GeocodingError("OpenRouteService rate limit hit (429).")
    if response.status_code != 200:
        raise GeocodingError(
            f"Geocoding failed ({response.status_code}): {response.text[:300]}"
        )

    features = response.json().get("features", [])
    if not features:
        raise GeocodingError(f"Could not geocode location: {normalized}")

    lon, lat = features[0]["geometry"]["coordinates"]
    return _cache_coords(cache_key, lat, lon)


def geocode_location(query: str, *, use_cache: bool = True) -> tuple[float, float]:
    normalized = " ".join(query.split())
    if not normalized:
        raise GeocodingError("Location query cannot be empty.")

    cache_key = f"ors:{normalized.lower()}"
    if use_cache:
        cached = _read_cache(cache_key)
        if cached:
            return cached

    if not settings.ORS_API_KEY:
        raise GeocodingError(
            "ORS_API_KEY is not configured. Sign up at https://openrouteservice.org/dev/"
        )

    response = requests.get(
        "https://api.openrouteservice.org/geocode/search",
        params={"text": normalized, "boundary.country": "US", "size": 1},
        headers={"Authorization": settings.ORS_API_KEY},
        timeout=15,
    )
    if response.status_code != 200:
        raise GeocodingError(
            f"Geocoding failed ({response.status_code}): {response.text[:300]}"
        )

    features = response.json().get("features", [])
    if not features:
        raise GeocodingError(f"Could not geocode location: {normalized}")

    lon, lat = features[0]["geometry"]["coordinates"]
    if use_cache:
        _cache_coords(cache_key, lat, lon)
    return lat, lon


def geocode_city_state(
    city: str, state: str, *, backend: str = "arcgis"
) -> tuple[float, float]:
    city, state = _normalize_city_state(city, state)
    query = f"{city}, {state}, USA"

    cached = _read_location_cache(city, state)
    if cached:
        return cached

    if backend == "ors":
        coords = geocode_with_ors(query)
    elif backend == "nominatim":
        coords = geocode_with_nominatim(query)
    else:
        coords = geocode_with_arcgis(query)

    _cache_coords(_location_cache_key(city, state), coords[0], coords[1])
    return coords


def is_location_cached(city: str, state: str, *, backend: str = "arcgis") -> bool:
    return _read_location_cache(city, state) is not None
