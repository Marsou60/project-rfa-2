"""Journal fournisseurs : accès, notes, relances, clé d'API. Base locale, pas Supabase."""
import asyncio
import base64
import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine, select

import app.database as db
from app.database import hash_password
from app.models import User, UserRole
from app.services.partner_catalog import BUILTIN_PARTIES
from app.services.partner_notes import collect_platform_figures, reset_figures_cache
from app.services.partner_notes_access import api_key_matches, user_can_access_partner_notes

SCHEMA = """
CREATE TABLE partner_parties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    party_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    created_by_user_id INTEGER,
    created_by_name TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE partner_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    party_id INTEGER NOT NULL,
    noted_on TEXT NOT NULL,
    author_user_id INTEGER NOT NULL,
    author_name TEXT NOT NULL,
    note_type TEXT NOT NULL,
    body TEXT NOT NULL,
    attachment_url TEXT,
    attachment_name TEXT,
    follow_up_on TEXT,
    follow_up_done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE partner_note_adherents (
    note_id INTEGER NOT NULL,
    code_union TEXT NOT NULL,
    PRIMARY KEY (note_id, code_union)
);
"""

MIGRATION = Path(__file__).resolve().parents[2] / "migrations" / "20261214_partner_notes.sql"


def _request(app, method, path, body=None, headers=None, raw=None, content_type=None):
    status = {}
    chunks = []
    payload = raw if raw is not None else (b"" if body is None else json.dumps(body).encode())
    raw_headers = []
    if content_type:
        raw_headers.append((b"content-type", content_type.encode()))
    elif body is not None:
        raw_headers.append((b"content-type", b"application/json"))
    raw_headers.append((b"content-length", str(len(payload)).encode()))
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

    asyncio.run(app(scope, receive, send))
    data = b"".join(chunks)
    parsed = json.loads(data) if data else None
    return status["code"], parsed


def _token(user_id):
    return base64.b64encode(f"{user_id}:{date.today().toordinal()}".encode()).decode()


def _auth(user_id):
    return {"Authorization": f"Bearer {_token(user_id)}"}


@pytest.fixture()
def api(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'partners.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    with engine.begin() as conn:
        for statement in SCHEMA.split(";"):
            if statement.strip():
                conn.execute(text(statement))
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.delenv("PARTNER_NOTES_API_KEY", raising=False)
    monkeypatch.delenv("PARTNER_NOTES_ALLOWED_USERS", raising=False)
    reset_figures_cache()
    people = [
        ("MARTIAL", "Martial", UserRole.COMMERCIAL),
        ("RYHAN", "Ryhan Julien", UserRole.COMMERCIAL),
        ("VANESSA", "Vanessa", UserRole.COMMERCIAL),
        ("RAYANE", "Rayane", UserRole.ADMIN),
        ("MOURAD", "Mourad Haiz", UserRole.COMMERCIAL),
    ]
    ids = {}
    with Session(engine) as session:
        for username, display, role in people:
            session.add(User(
                username=username,
                password_hash=hash_password("secret"),
                display_name=display,
                role=role,
                is_active=True,
            ))
        session.commit()
        for user in session.exec(select(User)).all():
            ids[user.username] = user.id
    from app.main import app
    yield app, ids
    engine.dispose()
    reset_figures_cache()


def test_allowlist_matches_names_not_roles():
    julien = SimpleNamespace(username="RYHAN", display_name="Ryhan Julien", is_active=True, role="COMMERCIAL")
    martial = SimpleNamespace(username="martial", display_name="Martial", is_active=True, role="COMMERCIAL")
    vanessa = SimpleNamespace(username="vanessa@groupementunion.pro", display_name="", is_active=True)
    rayane = SimpleNamespace(username="RAYANE", display_name="Rayane", is_active=True, role="ADMIN")
    asleep = SimpleNamespace(username="MALIK", display_name="Malik", is_active=False)
    assert user_can_access_partner_notes(julien)
    assert user_can_access_partner_notes(martial)
    assert user_can_access_partner_notes(vanessa)
    assert not user_can_access_partner_notes(rayane)
    assert not user_can_access_partner_notes(asleep)
    assert not api_key_matches("anything")


def test_env_replaces_the_default_list(monkeypatch):
    monkeypatch.setenv("PARTNER_NOTES_ALLOWED_USERS", "martial")
    julien = SimpleNamespace(username="RYHAN", display_name="Ryhan Julien", is_active=True)
    martial = SimpleNamespace(username="MARTIAL", display_name="Martial", is_active=True)
    assert user_can_access_partner_notes(martial)
    assert not user_can_access_partner_notes(julien)


def test_migration_adds_only_new_tables_with_rls():
    sql = MIGRATION.read_text(encoding="utf-8")
    executable = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    lowered = executable.lower()
    assert "nathalie_adherents" not in lowered
    assert "create table if not exists public.partner_parties" in lowered
    assert "create table if not exists public.partner_notes" in lowered
    assert "create table if not exists public.partner_note_adherents" in lowered
    for name in ("partner_parties", "partner_notes", "partner_note_adherents"):
        assert f"alter table public.{name} enable row level security" in lowered
    assert "force row level security" not in lowered
    assert "as restrictive" in lowered
    assert "using (false)" in lowered
    assert "revoke all on table public.partner_notes from anon" in lowered
    for key, _name, kind in BUILTIN_PARTIES:
        assert f"'{key}'" in sql
        assert kind == "supplier"
    assert "fuchs" in lowered and "autopuzz" in lowered
    startup = Path(__file__).resolve().parents[1]
    assert "20261214_partner_notes" not in (startup / "main.py").read_text(encoding="utf-8")
    assert "20261214_partner_notes" not in (startup / "database.py").read_text(encoding="utf-8")


def test_openapi_lists_partner_routes():
    from app.main import app
    paths = app.openapi()["paths"]
    assert "/api/partners" in paths
    assert "/api/partners/notes" in paths
    assert "/api/partners/follow-ups" in paths
    assert "/api/partners/{key}/notes" in paths
    assert "patch" in paths["/api/partners/notes/{note_id}"]
    assert "delete" in paths["/api/partners/notes/{note_id}"]


def test_missing_schema_is_503(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'empty.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, "engine", engine)
    with Session(engine) as session:
        session.add(User(
            username="MARTIAL",
            password_hash=hash_password("secret"),
            display_name="Martial",
            role=UserRole.ADMIN,
            is_active=True,
        ))
        session.commit()
        user_id = session.exec(select(User)).one().id
    from app.main import app
    code, body = _request(app, "GET", "/api/partners", headers=_auth(user_id))
    assert code == 503
    assert "migration" in body["detail"].lower()
    engine.dispose()


def test_stranger_is_forbidden_and_catalog_is_seeded(api):
    app, ids = api
    code, body = _request(app, "GET", "/api/partners")
    assert code == 401

    code, body = _request(app, "GET", "/api/partners", headers=_auth(ids["RAYANE"]))
    assert code == 403

    code, body = _request(app, "GET", "/api/partners", headers=_auth(ids["RYHAN"]))
    assert code == 200
    keys = {item["key"] for item in body["parties"]}
    assert {"ACR", "DCA", "EXADIS", "ALLIANCE", "DASIR", "OTTOGO", "FUCHS", "TOTAL", "NPS", "PERALINE", "AUTOPUZZ"} <= keys
    acr = next(item for item in body["parties"] if item["key"] == "ACR")
    assert acr["figures"]["ca"] is None
    assert acr["kind"] == "supplier"


def test_notes_followups_and_author_only(api):
    app, ids = api
    headers = _auth(ids["RYHAN"])
    code, created = _request(app, "POST", "/api/partners", headers=headers, body={
        "name": "Bosch",
        "kind": "partner",
    })
    assert code == 201
    assert created["key"] == "BOSCH"
    assert created["kind"] == "partner"

    code, _dup = _request(app, "POST", "/api/partners", headers=headers, body={"name": "Bosch", "kind": "supplier"})
    assert code == 409

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    code, note = _request(app, "POST", "/api/partners/FUCHS/notes", headers=headers, body={
        "noted_on": yesterday,
        "note_type": "négociation",
        "body": "Point tarif avec Fuchs, à relancer.",
        "follow_up_on": yesterday,
        "code_unions": ["m0024", "FX01"],
    })
    assert code == 201
    assert note["note_type"] == "negociation"
    assert note["author_user_id"] == ids["RYHAN"]
    assert note["author_name"] == "Ryhan Julien"
    assert note["code_unions"] == ["FX01", "M0024"]
    assert note["follow_up_due"] is True

    code, later = _request(app, "POST", "/api/partners/ACR/notes", headers=headers, body={
        "note_type": "appel",
        "body": "Appel plateforme, rien d'urgent.",
        "follow_up_on": tomorrow,
    })
    assert code == 201
    assert later["follow_up_due"] is False

    code, done = _request(app, "POST", "/api/partners/TOTAL/notes", headers=_auth(ids["MARTIAL"]), body={
        "note_type": "info",
        "body": "Déjà traité.",
        "follow_up_on": yesterday,
    })
    assert code == 201
    code, marked = _request(
        app, "PATCH", f"/api/partners/notes/{done['id']}",
        headers=_auth(ids["MARTIAL"]),
        body={"follow_up_done": True},
    )
    assert code == 200
    assert marked["follow_up_done"] is True

    code, due = _request(app, "GET", "/api/partners/follow-ups", headers=headers)
    assert code == 200
    due_ids = {item["id"] for item in due["notes"]}
    assert note["id"] in due_ids
    assert later["id"] not in due_ids
    assert done["id"] not in due_ids

    code, found = _request(
        app, "GET", "/api/partners/notes?code_union=M0024&note_type=negociation&q=tarif",
        headers=headers,
    )
    assert code == 200
    assert [item["id"] for item in found["notes"]] == [note["id"]]

    code, fiche = _request(app, "GET", "/api/partners/FUCHS", headers=headers)
    assert code == 200
    assert fiche["notes"][0]["id"] == note["id"]

    code, _denied = _request(
        app, "PATCH", f"/api/partners/notes/{note['id']}",
        headers=_auth(ids["VANESSA"]),
        body={"body": "Je réécris la note de Julien."},
    )
    assert code == 403

    code, edited = _request(
        app, "PATCH", f"/api/partners/notes/{note['id']}",
        headers=headers,
        body={"body": "Point tarif confirmé.", "follow_up_done": True},
    )
    assert code == 200
    assert edited["body"] == "Point tarif confirmé."
    assert edited["follow_up_due"] is False

    code, _gone = _request(app, "DELETE", f"/api/partners/notes/{note['id']}", headers=_auth(ids["MARTIAL"]))
    assert code == 403
    code, deleted = _request(app, "DELETE", f"/api/partners/notes/{note['id']}", headers=headers)
    assert code == 200
    assert deleted["deleted"] is True
    code, missing = _request(app, "GET", f"/api/partners/notes/{note['id']}", headers=headers)
    assert code == 404


def test_api_key_attributes_the_named_user(api, monkeypatch):
    app, ids = api
    monkeypatch.setenv("PARTNER_NOTES_API_KEY", "pro-union-test-key")
    code, _body = _request(app, "GET", "/api/partners", headers={"X-Api-Key": "nope"})
    assert code == 401

    code, listing = _request(app, "GET", "/api/partners", headers={"Authorization": "Bearer pro-union-test-key"})
    assert code == 200
    assert listing["parties"]

    code, missing_author = _request(
        app, "POST", "/api/partners/NPS/notes",
        headers={"X-Api-Key": "pro-union-test-key"},
        body={"body": "Sans auteur.", "note_type": "info"},
    )
    assert code == 400

    code, _unknown = _request(
        app, "POST", "/api/partners/NPS/notes",
        headers={"X-Api-Key": "pro-union-test-key", "X-Partner-Notes-Author": "Rayane"},
        body={"body": "Rayane n'est pas dans la liste.", "note_type": "info"},
    )
    assert code == 400

    code, note = _request(
        app, "POST", "/api/partners/NPS/notes",
        headers={"X-Api-Key": "pro-union-test-key", "X-Partner-Notes-Author": "Mourad Haiz"},
        body={"body": "Compte rendu Pro Union.", "note_type": "appel", "follow_up_on": date.today().isoformat()},
    )
    assert code == 201
    assert note["author_user_id"] == ids["MOURAD"]
    assert note["author_name"] == "Mourad Haiz"
    assert note["follow_up_due"] is True

    code, _other = _request(
        app, "DELETE", f"/api/partners/notes/{note['id']}",
        headers={"X-Api-Key": "pro-union-test-key", "X-Partner-Notes-Author": "Martial"},
    )
    assert code == 403
    code, removed = _request(
        app, "DELETE", f"/api/partners/notes/{note['id']}",
        headers={"X-Api-Key": "pro-union-test-key", "X-Partner-Notes-Author": "mourad"},
    )
    assert code == 200
    assert removed["deleted"] is True


def test_figures_map_known_platforms(monkeypatch):
    monkeypatch.setattr(
        "app.services.partner_notes._sum_pure_data_ca",
        lambda: {"ACR": {"ca": 10.5, "year": 2026}, "EXADIS": {"ca": 4, "year": 2026}},
    )
    monkeypatch.setattr(
        "app.services.partner_notes._rfa_from_live_import",
        lambda: {"ACR": 1.25},
    )
    reset_figures_cache()
    figures = collect_platform_figures()
    assert figures["ACR"]["ca"] == 10.5
    assert figures["ACR"]["ca_year"] == 2026
    assert figures["ACR"]["ca_source"] == "pure_data"
    assert figures["ACR"]["rfa"] == 1.25
    assert figures["ACR"]["rfa_source"] == "import"
    assert figures["FUCHS"]["ca"] is None
    assert figures["EXADIS"]["rfa"] is None
    reset_figures_cache()


def test_attachment_reuses_upload_folder(api, monkeypatch, tmp_path):
    app, ids = api
    headers = _auth(ids["VANESSA"])
    code, note = _request(app, "POST", "/api/partners/PERALINE/notes", headers=headers, body={
        "body": "Avec une pièce.",
        "note_type": "litige",
    })
    assert code == 201

    def fake_upload(content, filename, folder, content_type):
        assert folder == "partner_notes"
        assert content == b"%PDF"
        assert filename.endswith(".pdf")
        return f"https://example.supabase.co/storage/v1/object/public/uploads/partner-notes/{filename}"

    monkeypatch.setattr("app.services.supabase_storage.upload_image", fake_upload)
    boundary = "----rfa"
    raw = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="litige.pdf"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + b"%PDF" + f"\r\n--{boundary}--\r\n".encode()
    code, updated = _request(
        app,
        "POST",
        f"/api/partners/notes/{note['id']}/attachment",
        headers=headers,
        raw=raw,
        content_type=f"multipart/form-data; boundary={boundary}",
    )
    assert code == 200, updated
    assert updated["attachment_url"].endswith(".pdf")
    assert "partner-notes" in updated["attachment_url"]

    code, denied = _request(
        app,
        "POST",
        f"/api/partners/notes/{note['id']}/attachment",
        headers=_auth(ids["MARTIAL"]),
        raw=raw,
        content_type=f"multipart/form-data; boundary={boundary}",
    )
    assert code == 403
