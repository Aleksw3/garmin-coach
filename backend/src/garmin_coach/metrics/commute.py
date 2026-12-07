import math
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_coach.models import Activity, CommutePlace

COMMUTE_TYPE_KEYS = ("cycling", "road_biking", "gravel_cycling", "e_bike_fitness")
SAME_PLACE_METERS = 400.0
MIN_VISITS_PER_PLACE = 4
MIN_VISITS_TO_SUGGEST = 2
MIN_SAVED_PLACES = 2
EARTH_RADIUS_M = 6_371_000.0


@dataclass
class Place:
    lat: float
    lon: float
    visits: int = 0
    last_visit: date | None = None


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def nearest_place(places: list[Place], lat: float, lon: float) -> int | None:
    distances = [distance_m(place.lat, place.lon, lat, lon) for place in places]
    in_reach = [index for index, meters in enumerate(distances) if meters <= SAME_PLACE_METERS]
    return min(in_reach, key=lambda index: distances[index], default=None)


def ride_endpoints(activity: Activity) -> tuple[float, float, float, float] | None:
    start_lat, start_lon = activity.start_lat, activity.start_lon
    end_lat, end_lon = activity.end_lat, activity.end_lon
    if start_lat is None or start_lon is None or end_lat is None or end_lon is None:
        return None
    return start_lat, start_lon, end_lat, end_lon


def frequent_places(rides: list[Activity]) -> list[Place]:
    places: list[Place] = []
    for ride in sorted(rides, key=lambda r: r.local_date):
        endpoints = ride_endpoints(ride)
        if endpoints is None:
            continue
        for lat, lon in (endpoints[:2], endpoints[2:]):
            index = nearest_place(places, lat, lon)
            if index is None:
                places.append(Place(lat, lon))
                index = len(places) - 1
            places[index].visits += 1
            places[index].last_visit = ride.local_date
    return sorted(places, key=lambda p: p.visits, reverse=True)


def two_most_visited(rides: list[Activity]) -> list[Place]:
    places = [p for p in frequent_places(rides) if p.visits >= MIN_VISITS_PER_PLACE]
    return places[:2] if len(places) >= 2 else []


def is_between_two(ride: Activity, places: list[Place]) -> bool:
    endpoints = ride_endpoints(ride)
    if endpoints is None:
        return False
    start = nearest_place(places, *endpoints[:2])
    end = nearest_place(places, *endpoints[2:])
    return start is not None and end is not None and start != end


def bike_rides(session: Session) -> list[Activity]:
    return list(session.scalars(select(Activity).where(Activity.type_key.in_(COMMUTE_TYPE_KEYS))))


def saved_places(session: Session) -> list[Place]:
    return [Place(p.lat, p.lon) for p in session.scalars(select(CommutePlace))]


def unsaved_places(session: Session, limit: int) -> list[Place]:
    saved = saved_places(session)
    visited = frequent_places(bike_rides(session))
    return [
        place
        for place in visited
        if place.visits >= MIN_VISITS_TO_SUGGEST
        and nearest_place(saved, place.lat, place.lon) is None
    ][:limit]


def tag_commutes(session: Session) -> int:
    rides = bike_rides(session)
    saved = saved_places(session)
    places = saved if len(saved) >= MIN_SAVED_PLACES else two_most_visited(rides)
    tagged = 0
    for ride in rides:
        detected = is_between_two(ride, places)
        ride.is_commute = detected if ride.commute_override is None else ride.commute_override
        if ride.is_commute:
            tagged += 1
    return tagged
