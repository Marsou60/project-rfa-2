"""Pub d'ouverture : affichage du jour, cible, fermeture, clic."""
import asyncio
import base64
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine, select

import app.database as db
from app.database import hash_password, metadata_tables_for_create_all
from app.models import AppAnnouncement, AppAnnouncementView, User, UserRole

SQL_DIR = Path(__file__).resolve().parents[2] / "sql" / "2026-12-08_encart_ouverture"


def _payload(**overrides):
    data = {
        "title": "Union, à quoi ça sert",
        "body": "Le groupement négocie pour ses partenaires.",
        "benefits": [
            "Des conditions négociées",
            "Une RFA suivie toute l'année",
            "Un interlocuteur du groupement",
        ],
        "image_url": "https://example.com/affiche.jpg",
        "cta_label": "Découvrir Union",
        "cta_url": "https://example.com/union",
        "countdown_seconds": 5,
        "audience": "adherents",
        "is_active": True,
    }
    data.update(overrides)
    return data


def _request(app, method, path, body=None, headers=None):
    status = {}
    chunks = []
    payload = b"" if body is None else json.dumps(body).encode()
    raw_headers = [(b"content-type", b"application/json")]
    for key, value in (headers or {}).items():
        raw_headers.append((key.lower().encode(), value.encode()))
    scope = {
        "type": "http",
        "asgi": {"spec_version": "2.3", "version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path.split("?", 1)[0],
        "raw_path": path.encode(),
        "query_string": path.split("?", 1)[1].encode() if "?" in path else b"",
        "headers": raw_headers,
        "client": ("127.0.0.1", 9),
        "server": ("test", 80),
    }

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            status["code"] = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body") or b"")

    async def _run():
        await app(scope, receive, send)

    asyncio.run(_run())
    raw = b"".join(chunks)
    parsed = json.loads(raw) if raw else None
    return status["code"], parsed


def _token(user_id: int) -> dict:
    token = base64.b64encode(f"{user_id}:{datetime.now().timestamp()}".encode()).decode()
    return {"Authorization": f"Bearer {token}"}


def _views(engine):
    with Session(engine) as session:
        return list(session.exec(select(AppAnnouncementView).order_by(AppAnnouncementView.id)).all())


import pytest


@pytest.fixture()
def api(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'opening.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, "engine", engine)
    from app.main import app

    with Session(engine) as session:
        session.add(User(
            username="ada",
            password_hash=hash_password("secret"),
            display_name="Ada Admin",
            role=UserRole.ADMIN,
            is_active=True,
        ))
        session.add(User(
            username="bob",
            password_hash=hash_password("secret"),
            display_name="Bob Commercial",
            role=UserRole.COMMERCIAL,
            is_active=True,
        ))
        session.add(User(
            username="lea",
            password_hash=hash_password("secret"),
            display_name="Léa Adhérente",
            role=UserRole.ADHERENT,
            is_active=True,
            linked_code_union="FX02",
        ))
        session.commit()
        users = {row.username: row.id for row in session.exec(select(User)).all()}
    yield app, engine, users
    engine.dispose()


def _ids(users):
    return users


def test_startup_does_not_create_the_tables():
    names = {table.name for table in metadata_tables_for_create_all()}
    assert "app_announcement" not in names
    assert "app_announcement_view" not in names
    assert "user" in names


def test_sql_is_additive_and_keeps_rls():
    apply_sql = (SQL_DIR / "01_apply.sql").read_text(encoding="utf-8")
    rollback_sql = (SQL_DIR / "02_rollback.sql").read_text(encoding="utf-8")
    precheck_sql = (SQL_DIR / "00_precheck.sql").read_text(encoding="utf-8")
    verify_sql = (SQL_DIR / "03_verify.sql").read_text(encoding="utf-8")
    for script in (apply_sql, rollback_sql, precheck_sql, verify_sql):
        assert "nathalie_adherents" not in script.lower()
    assert not re.search(r"(?im)^\s*update\s", apply_sql)
    assert not re.search(r"(?im)^\s*delete\s", apply_sql)
    assert not re.search(r"(?im)^\s*drop\s", apply_sql)
    assert "INSERT INTO public.app_announcement" not in apply_sql
    assert "ENABLE ROW LEVEL SECURITY" in apply_sql
    assert "REVOKE ALL ON TABLE public.app_announcement FROM anon" in apply_sql
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.app_announcement TO service_role" in apply_sql
    assert "audience IN ('union', 'adherents', 'all')" in apply_sql
    assert "DEFAULT 'adherents'" in apply_sql
    assert "is_active boolean NOT NULL DEFAULT false" in apply_sql
    assert "dismissed" in apply_sql
    drops = re.findall(r"DROP TABLE[^;]+", rollback_sql, flags=re.I)
    assert drops
    assert all("app_announcement" in statement for statement in drops)


CAROUSEL_SQL_DIR = Path(__file__).resolve().parents[2] / "sql" / "2026-12-09_encart_carrousel"


def test_carousel_sql_is_additive_and_only_touches_the_feature_table():
    apply_sql = (CAROUSEL_SQL_DIR / "01_apply.sql").read_text(encoding="utf-8")
    rollback_sql = (CAROUSEL_SQL_DIR / "02_rollback.sql").read_text(encoding="utf-8")
    verify_sql = (CAROUSEL_SQL_DIR / "03_verify.sql").read_text(encoding="utf-8")
    for script in (apply_sql, rollback_sql, verify_sql):
        assert "nathalie_adherents" not in script.lower()
        assert not re.search(r"(?i)\bpolicy\b|row level security|\bgrant\b|\brevoke\b", script.replace("RLS", ""))
    code = re.sub(r"--[^\n]*", "", apply_sql)
    assert not re.search(r"(?im)^\s*delete\s", code)
    assert not re.search(r"(?i)drop\s+(table|column)", code)
    assert not re.search(r"(?i)truncate", code)
    assert "ADD COLUMN IF NOT EXISTS position integer NOT NULL DEFAULT 0" in code
    assert "DROP INDEX IF EXISTS public.app_announcement_one_active_uidx" in code
    for statement in re.findall(r"(?is)\b(?:alter\s+table|update)\s+(?:only\s+)?([\w.]+)", code):
        assert statement == "public.app_announcement", statement
    assert "position = 0" in code  # la numérotation ne touche que les pubs jamais ordonnées


def test_inactive_by_default_shows_nothing(api):
    app, engine, users = api
    code, created = _request(
        app, "POST", "/api/opening-announcements",
        _payload(is_active=False),
        _token(users["ada"]),
    )
    assert code == 200, created
    assert created["is_active"] is False
    assert created["audience"] == "adherents"
    assert created["countdown_seconds"] == 5

    show_code, show = _request(
        app, "GET", "/api/opening-announcements/today",
        headers=_token(users["lea"]),
    )
    assert show_code == 200, show
    assert show == {"show": False, "reason": "inactive", "announcement": None, "announcements": []}
    assert _views(engine) == []


def test_audience_filters_and_a_view_does_not_hide_the_ad(api, monkeypatch):
    app, engine, users = api
    import app.services.opening_announcement as encart

    clock = {"now": datetime(2026, 12, 8, 22, 30, tzinfo=timezone.utc)}
    monkeypatch.setattr(encart, "_now", lambda: clock["now"])

    code, created = _request(
        app, "POST", "/api/opening-announcements",
        _payload(audience="adherents"),
        _token(users["ada"]),
    )
    assert code == 200, created
    ad_id = created["id"]

    lea = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["lea"]))
    ada = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["ada"]))
    bob = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["bob"]))
    assert lea[0] == 200 and lea[1]["show"] is True
    assert lea[1]["announcement"]["title"] == "Union, à quoi ça sert"
    assert lea[1]["announcement"]["countdown_seconds"] == 5
    assert ada[1]["show"] is False and ada[1]["reason"] == "audience"
    assert bob[1]["show"] is False and bob[1]["reason"] == "audience"
    assert _views(engine) == []

    denied, denied_body = _request(
        app, "POST", "/api/opening-announcements/today/dismiss",
        {"announcement_id": ad_id, "channel": "web"},
        _token(users["ada"]),
    )
    assert denied == 403, denied_body
    assert _views(engine) == []

    cta, cta_body = _request(
        app, "POST", "/api/opening-announcements/today/cta",
        {"announcement_id": ad_id, "channel": "web"},
        _token(users["lea"]),
    )
    assert cta == 200, cta_body
    assert cta_body["cta_clicked"] is True
    assert cta_body["dismissed"] is False
    still, still_body = _request(
        app, "GET", "/api/opening-announcements/today",
        headers=_token(users["lea"]),
    )
    assert still_body["show"] is True

    closed, closed_body = _request(
        app, "POST", "/api/opening-announcements/today/dismiss",
        {"announcement_id": ad_id, "channel": "web"},
        _token(users["lea"]),
    )
    assert closed == 200, closed_body
    assert closed_body["dismissed"] is True
    assert closed_body["viewed_on"] == "2026-12-08"
    again, again_body = _request(
        app, "POST", "/api/opening-announcements/today/dismiss",
        {"announcement_id": ad_id, "channel": "mobile"},
        _token(users["lea"]),
    )
    assert again == 200, again_body
    hidden, hidden_body = _request(
        app, "GET", "/api/opening-announcements/today",
        headers=_token(users["lea"]),
    )
    assert hidden_body["show"] is True
    assert hidden_body["announcement"]["id"] == ad_id
    rows = _views(engine)
    assert len(rows) == 1
    assert rows[0].cta_clicked is True
    assert rows[0].dismissed is True
    assert rows[0].channel == "web"
    assert rows[0].username == "lea"

    clock["now"] = datetime(2026, 12, 8, 23, 0, tzinfo=timezone.utc)
    next_day, next_body = _request(
        app, "GET", "/api/opening-announcements/today",
        headers=_token(users["lea"]),
    )
    assert next_body["show"] is True
    assert next_body["announcement"]["id"] == ad_id


def test_union_and_all_targets(api):
    app, _engine, users = api
    code, created = _request(
        app, "POST", "/api/opening-announcements",
        _payload(audience="union", title="Test équipe"),
        _token(users["ada"]),
    )
    assert code == 200, created
    ada = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["ada"]))
    bob = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["bob"]))
    lea = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["lea"]))
    assert ada[1]["show"] is True
    assert bob[1]["show"] is True
    assert lea[1]["show"] is False

    code, updated = _request(
        app, "PUT", f"/api/opening-announcements/{created['id']}",
        _payload(audience="all", title="Test tout le monde"),
        _token(users["ada"]),
    )
    assert code == 200, updated
    assert updated["audience"] == "all"
    for name in ("ada", "bob", "lea"):
        status, body = _request(
            app, "GET", "/api/opening-announcements/today",
            headers=_token(users[name]),
        )
        assert status == 200 and body["show"] is True, (name, body)

    outsider, outsider_body = _request(app, "GET", "/api/opening-announcements/today")
    assert outsider == 401, outsider_body
    commercial_write, commercial_body = _request(
        app, "POST", "/api/opening-announcements",
        _payload(),
        _token(users["bob"]),
    )
    assert commercial_write == 403, commercial_body


def test_several_active_ads_form_an_ordered_carousel_and_stats(api):
    app, engine, users = api
    first_code, first = _request(
        app, "POST", "/api/opening-announcements",
        _payload(title="Première", audience="all"),
        _token(users["ada"]),
    )
    second_code, second = _request(
        app, "POST", "/api/opening-announcements",
        _payload(title="Deuxième", audience="all"),
        _token(users["ada"]),
    )
    assert first_code == 200 and second_code == 200
    assert (first["position"], second["position"]) == (1, 2)
    with Session(engine) as session:
        rows = session.exec(select(AppAnnouncement).order_by(AppAnnouncement.id)).all()
        assert [(row.title, row.is_active) for row in rows] == [
            ("Première", True),
            ("Deuxième", True),
        ]
    shown = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["lea"]))
    body = shown[1]
    assert [item["title"] for item in body["announcements"]] == ["Première", "Deuxième"]
    # compatibilité : un ancien client ne lit que `announcement`, la première pub
    assert body["announcement"]["title"] == "Première"

    # chaque pub réellement affichée enregistre une vue, la croix ferme la pub en cours
    for ad in (first, second):
        code, seen_body = _request(
            app, "POST", "/api/opening-announcements/today/seen",
            {"announcement_id": ad["id"], "channel": "mobile"},
            _token(users["lea"]),
        )
        assert code == 200 and seen_body["dismissed"] is False
    _request(
        app, "POST", "/api/opening-announcements/today/seen",
        {"announcement_id": second["id"], "channel": "mobile"},
        _token(users["lea"]),
    )  # idempotent
    _request(
        app, "POST", "/api/opening-announcements/today/dismiss",
        {"announcement_id": second["id"], "channel": "mobile"},
        _token(users["lea"]),
    )
    _request(
        app, "POST", "/api/opening-announcements/today/cta",
        {"announcement_id": second["id"], "channel": "web"},
        _token(users["bob"]),
    )
    first_stats = _request(
        app, "GET", f"/api/opening-announcements/{first['id']}/stats",
        headers=_token(users["ada"]),
    )[1]
    assert first_stats["views"] == 1
    assert first_stats["rows"][0]["dismissed"] is False
    stats_code, stats = _request(
        app, "GET", f"/api/opening-announcements/{second['id']}/stats",
        headers=_token(users["ada"]),
    )
    assert stats_code == 200, stats
    assert stats["views"] == 2  # Léa (affichée) et Bob (a cliqué donc vu)
    assert stats["cta_clicks"] == 1
    by_user = {row["username"]: row for row in stats["rows"]}
    assert by_user["lea"]["dismissed"] is True
    assert by_user["lea"]["role"] == "ADHERENT"
    assert by_user["bob"]["cta_clicked"] is True
    assert by_user["bob"]["dismissed"] is False
    assert by_user["bob"]["role"] == "COMMERCIAL"


def test_carousel_order_move_and_audience(api):
    app, engine, users = api
    ada = _token(users["ada"])
    ids = {}
    for title, audience in (("A", "all"), ("B", "union"), ("C", "all"), ("Z", "all")):
        code, created = _request(
            app, "POST", "/api/opening-announcements",
            _payload(title=title, audience=audience, is_active=(title != "Z")),
            ada,
        )
        assert code == 200, created
        ids[title] = created["id"]

    def titles(user):
        return [
            item["title"]
            for item in _request(app, "GET", "/api/opening-announcements/today", headers=_token(users[user]))[1]["announcements"]
        ]

    assert titles("lea") == ["A", "C"]            # B cible l'équipe, Z est inactive
    assert titles("bob") == ["A", "B", "C"]

    code, listing = _request(app, "POST", f"/api/opening-announcements/{ids['C']}/move", {"direction": "up"}, ada)
    assert code == 200, listing
    assert [item["title"] for item in listing["items"]] == ["A", "C", "B", "Z"]
    assert [item["position"] for item in listing["items"]] == [1, 2, 3, 4]
    assert titles("bob") == ["A", "C", "B"]
    _request(app, "POST", f"/api/opening-announcements/{ids['A']}/move", {"direction": "up"}, ada)  # déjà premier
    _request(app, "POST", f"/api/opening-announcements/{ids['Z']}/move", {"direction": "down"}, ada)  # déjà dernier
    assert titles("bob") == ["A", "C", "B"]

    # position explicite : prend la tête ; mise à jour sans position : on la garde
    code, updated = _request(
        app, "PUT", f"/api/opening-announcements/{ids['B']}",
        _payload(title="B", audience="union", position=0), ada,
    )
    assert code == 200 and updated["position"] == 0
    assert titles("bob") == ["B", "A", "C"]
    code, kept = _request(
        app, "PUT", f"/api/opening-announcements/{ids['B']}",
        _payload(title="B bis", audience="union"), ada,
    )
    assert kept["position"] == 0

    assert _request(app, "POST", f"/api/opening-announcements/{ids['A']}/move", {"direction": "sideways"}, ada)[0] == 400
    assert _request(app, "POST", "/api/opening-announcements/999/move", {"direction": "up"}, ada)[0] == 404
    assert _request(app, "POST", f"/api/opening-announcements/{ids['A']}/move", {"direction": "up"}, _token(users["bob"]))[0] == 403
    assert _request(app, "POST", "/api/opening-announcements", _payload(position=-1), ada)[0] == 400
    assert _request(app, "POST", "/api/opening-announcements", _payload(position="abc"), ada)[0] == 400


def test_carousel_is_capped_and_empty_audience_is_reported(api):
    app, engine, users = api
    ada = _token(users["ada"])
    for index in range(12):
        _request(app, "POST", "/api/opening-announcements", _payload(title=f"P{index}", audience="all"), ada)
    body = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["lea"]))[1]
    assert len(body["announcements"]) == 10
    assert body["announcements"][0]["title"] == "P0"

    other = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["ada"]))[1]
    assert other["show"] is True
    # une pub réservée aux adhérents seulement : l'équipe n'a rien
    with Session(engine) as session:
        for row in session.exec(select(AppAnnouncement)).all():
            row.audience = "adherents"
            session.add(row)
        session.commit()
    nothing = _request(app, "GET", "/api/opening-announcements/today", headers=_token(users["bob"]))[1]
    assert nothing == {"show": False, "reason": "audience", "announcement": None, "announcements": []}


def test_missing_tables_hide_the_ad(api):
    app, engine, users = api
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE app_announcement_view"))
        conn.execute(text("DROP TABLE app_announcement"))
    code, body = _request(
        app, "GET", "/api/opening-announcements/today",
        headers=_token(users["lea"]),
    )
    assert code == 200, body
    assert body == {"show": False, "reason": "unavailable", "announcement": None, "announcements": []}
    listed, listing = _request(
        app, "GET", "/api/opening-announcements",
        headers=_token(users["ada"]),
    )
    assert listed == 200, listing
    assert listing == {"schema_ready": False, "items": []}
    created, detail = _request(
        app, "POST", "/api/opening-announcements",
        _payload(),
        _token(users["ada"]),
    )
    assert created == 503, detail


def test_invalid_countdown_is_rejected(api):
    app, engine, users = api
    code, body = _request(
        app, "POST", "/api/opening-announcements",
        _payload(countdown_seconds=0),
        _token(users["ada"]),
    )
    assert code == 400, body
    with Session(engine) as session:
        assert session.exec(select(AppAnnouncement)).all() == []
