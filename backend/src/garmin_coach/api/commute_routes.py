from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from garmin_coach.api.profile import SessionDep
from garmin_coach.metrics.commute import MIN_SAVED_PLACES, tag_commutes, unsaved_places
from garmin_coach.metrics.compliance import match_all
from garmin_coach.models import Activity, CommutePlace

router = APIRouter(prefix="/api/commute-places")

MAX_SUGGESTIONS = 6


class PlaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class PlaceOut(PlaceIn):
    model_config = ConfigDict(from_attributes=True)

    id: int


class SuggestionOut(BaseModel):
    lat: float
    lon: float
    visits: int
    last_visit: date | None


class CommutePlacesOut(BaseModel):
    places: list[PlaceOut]
    suggestions: list[SuggestionOut]
    uses_saved_places: bool
    commutes: int


def places_out(session: Session) -> CommutePlacesOut:
    places = list(session.scalars(select(CommutePlace).order_by(CommutePlace.id)))
    commutes = session.scalar(select(func.count()).where(Activity.is_commute)) or 0
    return CommutePlacesOut(
        places=[PlaceOut.model_validate(place) for place in places],
        suggestions=[
            SuggestionOut(**vars(place)) for place in unsaved_places(session, MAX_SUGGESTIONS)
        ],
        uses_saved_places=len(places) >= MIN_SAVED_PLACES,
        commutes=commutes,
    )


def retag(session: Session) -> CommutePlacesOut:
    session.flush()
    tag_commutes(session)
    match_all(session)
    session.commit()
    return places_out(session)


@router.get("", response_model=CommutePlacesOut)
def get_places(session: SessionDep) -> CommutePlacesOut:
    return places_out(session)


@router.post("", response_model=CommutePlacesOut)
def add_place(session: SessionDep, body: PlaceIn) -> CommutePlacesOut:
    session.add(CommutePlace(**body.model_dump()))
    return retag(session)


@router.delete("/{place_id}", response_model=CommutePlacesOut)
def delete_place(session: SessionDep, place_id: int) -> CommutePlacesOut:
    place = session.get(CommutePlace, place_id)
    if place is None:
        raise HTTPException(404, "Place not found")
    session.delete(place)
    return retag(session)
