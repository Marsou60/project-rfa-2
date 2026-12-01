"""Couleurs de régions : visuel, table de paramètres existante, équipe seulement."""
from datetime import datetime, timezone

from sqlalchemy.exc import OperationalError
from sqlmodel import Session, SQLModel, create_engine, select

from app.models import AppSettings
from app.services.map_region_assignments import (
    MAP_REGION_KEY,
    METRO_REGIONS,
    RegionAssignmentError,
    normalize_region_assignments,
    read_region_assignments,
    write_region_assignments,
)


def test_thirteen_metropolitan_regions():
    assert len(METRO_REGIONS) == 13
    assert METRO_REGIONS["11"] == "Île-de-France"
    assert METRO_REGIONS["94"] == "Corse"
    assert "01" not in METRO_REGIONS
    assert "06" not in METRO_REGIONS


def test_normalize_keeps_metro_names_and_drops_the_rest():
    cleaned = normalize_region_assignments({
        "11": "  Noah   Bernard ",
        "75": "",
        "53": None,
        "99": "Personne",
        "01": "Guadeloupe",
        " 84 ": "Inès Morel",
    })
    assert cleaned == {"11": "Noah Bernard", "84": "Inès Morel"}


def test_normalize_rejects_a_bad_shape_and_a_long_name():
    try:
        normalize_region_assignments(["11"])
        raise AssertionError("une liste doit être refusée")
    except RegionAssignmentError:
        pass
    try:
        normalize_region_assignments({"11": "A" * 81})
        raise AssertionError("un nom trop long doit être refusé")
    except RegionAssignmentError:
        pass
    try:
        normalize_region_assignments({"53": 12})
        raise AssertionError("un nombre doit être refusé")
    except RegionAssignmentError:
        pass


def test_roundtrip_writes_only_the_settings_row():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(AppSettings(key="company_logo", value="https://exemple/logo.png", updated_at=datetime.now(timezone.utc)))
        session.commit()
        saved = write_region_assignments(session, {
            "53": "Camille Martin",
            "11": "  ",
            "nathalie_adherents": "ne doit pas être une colonne",
        })
        assert saved == {"53": "Camille Martin"}
        assert read_region_assignments(session) == {"53": "Camille Martin"}

        rows = session.exec(select(AppSettings)).all()
        by_key = {row.key: row.value for row in rows}
        assert set(by_key) == {"company_logo", MAP_REGION_KEY}
        assert by_key["company_logo"] == "https://exemple/logo.png"
        assert "nathalie" not in (by_key[MAP_REGION_KEY] or "")

        cleared = write_region_assignments(session, {"53": None, "32": "Noah Bernard"})
        assert cleared == {"32": "Noah Bernard"}
        assert read_region_assignments(session) == {"32": "Noah Bernard"}
    engine.dispose()


def test_routes_are_staff_only_and_do_not_touch_adherents():
    from app.api import require_staff, router

    paths = ("/map/region-assignments",)
    routes = [route for route in router.routes if getattr(route, "path", None) in paths]
    assert len(routes) == 2
    methods = {method for route in routes for method in route.methods}
    assert {"GET", "PUT"} <= methods
    assert "POST" not in methods
    for route in routes:
        calls = []
        stack = [route.dependant]
        while stack:
            item = stack.pop()
            if item.call:
                calls.append(item.call)
            stack.extend(item.dependencies)
        assert require_staff in calls

    import inspect
    from app.services import map_region_assignments as service

    source = inspect.getsource(service)
    assert "nathalie_adherents" not in source
    assert "ALTER TABLE" not in source.upper()


def test_read_empty_when_the_key_is_missing():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        assert read_region_assignments(session) == {}
        session.add(AppSettings(key=MAP_REGION_KEY, value="pas du json", updated_at=datetime.now(timezone.utc)))
        session.commit()
        assert read_region_assignments(session) == {}
    engine.dispose()


def test_missing_table_is_an_operational_error_for_the_route_to_catch():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    with Session(engine) as session:
        try:
            read_region_assignments(session)
        except OperationalError:
            return
        raise AssertionError("sans la table, la lecture doit échouer pour le repli local")
