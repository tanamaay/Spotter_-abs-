import csv

from django.conf import settings
from django.core.management.base import BaseCommand

from route_planner.models import FuelStation
from route_planner.services.geocoding import (
    GeocodingError,
    flush_geocode_cache,
    geocode_city_state,
    is_location_cached,
)


class Command(BaseCommand):
    help = "Load all fuel stations from CSV. Phase 1: geocode cache. Phase 2: bulk DB insert."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            default=str(settings.FUEL_PRICES_CSV),
            help="Path to fuel prices CSV file.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Load only the first N CSV rows.",
        )
        parser.add_argument(
            "--skip-geocode",
            action="store_true",
            help="Skip geocoding; only use existing cache.",
        )
        parser.add_argument(
            "--geocode-backend",
            choices=["arcgis", "nominatim", "ors"],
            default="arcgis",
            help="Geocoder for uncached city/state pairs.",
        )

    def _read_csv_rows(self, csv_path: str, limit: int | None) -> list[dict]:
        rows = []
        seen_rows: set[tuple] = set()
        with open(csv_path, newline="", encoding="utf-8") as csv_file:
            reader = csv.DictReader(csv_file)
            for row_number, row in enumerate(reader, start=1):
                if limit is not None and row_number > limit:
                    break

                row["City"] = row["City"].strip()
                row["State"] = row["State"].strip().upper()

                dedupe_key = (
                    row["OPIS Truckstop ID"],
                    row["Truckstop Name"],
                    row["City"],
                    row["State"],
                    row["Retail Price"],
                )
                if dedupe_key in seen_rows:
                    continue
                seen_rows.add(dedupe_key)
                rows.append(row)
        return rows

    def _build_geocode_cache(
        self, unique_locations: set[tuple[str, str]], backend: str, skip_geocode: bool
    ) -> tuple[int, int, int]:
        cached_count = 0
        geocoded_count = 0
        failed_count = 0

        sorted_locations = sorted(unique_locations)
        total = len(sorted_locations)

        for index, (city, state) in enumerate(sorted_locations, start=1):
            if is_location_cached(city, state):
                cached_count += 1
            elif skip_geocode:
                failed_count += 1
            else:
                try:
                    geocode_city_state(city, state, backend=backend)
                    geocoded_count += 1
                except GeocodingError as exc:
                    failed_count += 1
                    self.stdout.write(
                        self.style.WARNING(f"  Failed {city}, {state}: {exc}")
                    )

            if index % 100 == 0 or index == total:
                self.stdout.write(
                    f"  Progress {index}/{total} "
                    f"(cached={cached_count}, new={geocoded_count}, failed={failed_count})"
                )
                self.stdout.flush()

        flush_geocode_cache()
        return cached_count, geocoded_count, failed_count

    def _insert_stations(self, rows: list[dict]) -> tuple[int, int]:
        FuelStation.objects.all().delete()
        self.stdout.write(self.style.WARNING("Cleared existing fuel stations."))

        batch: list[FuelStation] = []
        geocoded = 0

        for row in rows:
            latitude = None
            longitude = None
            from route_planner.services.geocoding import _read_location_cache

            coords = _read_location_cache(row["City"], row["State"])
            if coords:
                latitude, longitude = coords
                geocoded += 1

            batch.append(
                FuelStation(
                    opis_id=int(row["OPIS Truckstop ID"]),
                    name=row["Truckstop Name"].strip(),
                    address=row["Address"].strip(),
                    city=row["City"],
                    state=row["State"],
                    rack_id=int(row["Rack ID"]) if row["Rack ID"] else None,
                    retail_price=float(row["Retail Price"]),
                    latitude=latitude,
                    longitude=longitude,
                )
            )

            if len(batch) >= 500:
                FuelStation.objects.bulk_create(batch)
                batch.clear()

        if batch:
            FuelStation.objects.bulk_create(batch)

        return len(rows), geocoded

    def handle(self, *args, **options):
        csv_path = options["csv"]
        limit = options["limit"]
        skip_geocode = options["skip_geocode"]
        backend = options["geocode_backend"]

        rows = self._read_csv_rows(csv_path, limit)
        unique_locations = {(row["City"], row["State"]) for row in rows}

        self.stdout.write(f"CSV rows to load: {len(rows)}")
        self.stdout.write(f"Unique city/state pairs: {len(unique_locations)}")
        self.stdout.write(self.style.HTTP_INFO("Phase 1: Building geocode cache..."))

        cached_count, geocoded_count, failed_count = self._build_geocode_cache(
            unique_locations, backend, skip_geocode
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Phase 1 done: {cached_count} from cache, "
                f"{geocoded_count} newly geocoded, {failed_count} failed."
            )
        )

        self.stdout.write(self.style.HTTP_INFO("Phase 2: Inserting stations into database..."))
        total, geocoded_stations = self._insert_stations(rows)

        self.stdout.write(
            self.style.SUCCESS(
                f"Done. Loaded {total} stations ({geocoded_stations} with coordinates)."
            )
        )
