import math
from dataclasses import dataclass

from geopy.distance import geodesic


@dataclass
class RoutePosition:
    station_id: int
    name: str
    city: str
    state: str
    address: str
    retail_price: float
    latitude: float
    longitude: float
    position_miles: float
    distance_to_route_miles: float


def _segment_distance_miles(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    return geodesic((lat1, lon1), (lat2, lon2)).miles


def simplify_coordinates(
    coordinates: list[list[float]], max_points: int = 400
) -> list[list[float]]:
    """Downsample a long route polyline for fast station matching."""
    if len(coordinates) <= max_points:
        return coordinates

    step = (len(coordinates) - 1) / (max_points - 1)
    simplified = []
    for index in range(max_points):
        coord_index = round(index * step)
        if coord_index >= len(coordinates):
            coord_index = len(coordinates) - 1
        if simplified and simplified[-1] == coordinates[coord_index]:
            continue
        simplified.append(coordinates[coord_index])
    if simplified[-1] != coordinates[-1]:
        simplified.append(coordinates[-1])
    return simplified


def _fast_distance_miles(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Fast planar distance approximation (accurate enough for corridor checks)."""
    avg_lat = math.radians((lat1 + lat2) / 2)
    x = math.radians(lon2 - lon1) * math.cos(avg_lat)
    y = math.radians(lat2 - lat1)
    return 3958.8 * math.hypot(x, y)


def build_route_mile_markers(coordinates: list[list[float]]) -> tuple[list[float], float]:
    """
    Convert a GeoJSON LineString ([lon, lat]) into cumulative mile markers per vertex.
    Returns (cumulative_miles, total_miles).
    """
    if len(coordinates) < 2:
        return [0.0], 0.0

    cumulative = [0.0]
    total = 0.0
    for idx in range(1, len(coordinates)):
        lon1, lat1 = coordinates[idx - 1]
        lon2, lat2 = coordinates[idx]
        segment = _segment_distance_miles(lat1, lon1, lat2, lon2)
        total += segment
        cumulative.append(total)

    return cumulative, total


def _closest_point_on_segment(
    plat: float,
    plon: float,
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> tuple[float, float, float]:
    """Return (closest_lat, closest_lon, fraction_along_segment 0-1)."""
    dx = lon2 - lon1
    dy = lat2 - lat1
    if dx == 0 and dy == 0:
        return lat1, lon1, 0.0

    # Planar approximation is sufficient for short highway segments.
    t = ((plon - lon1) * dx + (plat - lat1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    closest_lat = lat1 + t * dy
    closest_lon = lon1 + t * dx
    return closest_lat, closest_lon, t


def project_point_onto_route(
    latitude: float,
    longitude: float,
    coordinates: list[list[float]],
    cumulative_miles: list[float],
) -> tuple[float, float]:
    """Return (position_miles_along_route, distance_to_route_miles)."""
    best_distance = math.inf
    best_position = 0.0

    for idx in range(1, len(coordinates)):
        lon1, lat1 = coordinates[idx - 1]
        lon2, lat2 = coordinates[idx]
        closest_lat, closest_lon, fraction = _closest_point_on_segment(
            latitude, longitude, lat1, lon1, lat2, lon2
        )
        distance = _fast_distance_miles(latitude, longitude, closest_lat, closest_lon)
        if distance < best_distance:
            best_distance = distance
            segment_start = cumulative_miles[idx - 1]
            segment_end = cumulative_miles[idx]
            best_position = segment_start + fraction * (segment_end - segment_start)

    return best_position, best_distance


def bounding_box(
    coordinates: list[list[float]], padding_degrees: float = 1.0
) -> tuple[float, float, float, float]:
    lats = [coord[1] for coord in coordinates]
    lons = [coord[0] for coord in coordinates]
    return (
        min(lats) - padding_degrees,
        max(lats) + padding_degrees,
        min(lons) - padding_degrees,
        max(lons) + padding_degrees,
    )
