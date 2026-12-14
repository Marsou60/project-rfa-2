"""
Journal fournisseurs et partenaires.

Les tables viennent de backend/migrations/20261214_partner_notes.sql.
Ce module ne les crée pas : sans migration, les routes répondent 503.
"""
from __future__ import annotations

import re
import time
import unicodedata
import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import bindparam, text

from app.services.partner_catalog import BUILTIN_PARTIES, FIGURE_PLATFORMS, party_key

MAX_BODY = 8000
MAX_ATTACHMENT = 8 * 1024 * 1024
NOTE_TYPES = {
    "rendez-vous": "Rendez-vous",
    "appel": "Appel",
    "negociation": "Négociation",
    "litige": "Litige",
    "info": "Info",
}
_TYPE_ALIASES = {
    "rendez-vous": "rendez-vous",
    "rendezvous": "rendez-vous",
    "rdv": "rendez-vous",
    "appel": "appel",
    "negociation": "negociation",
    "litige": "litige",
    "info": "info",
}
_ATTACHMENT_TYPES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_FIGURES_TTL = 120.0
_figures_cache: Dict[str, Any] = {"at": 0.0, "data": None}


class SchemaMissing(Exception):
    """La migration n'a pas encore été appliquée."""


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def reset_figures_cache() -> None:
    _figures_cache["at"] = 0.0
    _figures_cache["data"] = None


def _engine():
    from app.database import engine
    return engine


def _schema_ready() -> bool:
    engine = _engine()
    try:
        with engine.connect() as conn:
            if engine.dialect.name == "sqlite":
                row = conn.execute(text(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'partner_parties'"
                )).first()
                return row is not None
            found = conn.execute(text(
                "SELECT to_regclass('public.partner_parties')"
            )).scalar()
            return bool(found)
    except Exception:
        return False


def _require_schema() -> None:
    if not _schema_ready():
        raise SchemaMissing(
            "Les tables fournisseurs ne sont pas créées. "
            "Appliquez backend/migrations/20261214_partner_notes.sql."
        )


def canonical_note_type(value: Optional[str]) -> str:
    raw = unicodedata.normalize("NFKD", (value or "").strip().lower())
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    kind = _TYPE_ALIASES.get(raw)
    if not kind:
        raise ValueError(
            "Type de note inconnu. Valeurs : rendez-vous, appel, negociation, litige, info."
        )
    return kind


def parse_day(value: Optional[str], field: str) -> Optional[str]:
    if value is None:
        return None
    text_value = str(value).strip()
    if not text_value:
        return None
    day = text_value[:10]
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"{field} doit être au format AAAA-MM-JJ.")
    return day


def clean_body(value: Optional[str]) -> str:
    body = (value or "").strip()
    if not body:
        raise ValueError("Écrivez une note avant d'enregistrer.")
    if len(body) > MAX_BODY:
        raise ValueError("La note est trop longue.")
    return body


def clean_codes(values: Any) -> List[str]:
    if values is None:
        return []
    if isinstance(values, str):
        parts = re.split(r"[,;\s]+", values)
    elif isinstance(values, list):
        parts = []
        for item in values:
            parts.extend(re.split(r"[,;\s]+", str(item)))
    else:
        raise ValueError("code_unions doit être une liste de codes Union.")
    out: List[str] = []
    seen = set()
    for part in parts:
        code = part.strip().upper()
        if not code:
            continue
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,31}", code):
            raise ValueError(f"Code Union invalide : {code}")
        if code not in seen:
            seen.add(code)
            out.append(code)
    if len(out) > 30:
        raise ValueError("Trop d'adhérents liés (30 maximum).")
    return out


def _as_day(value: Any) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()[:10]
    text_value = str(value).strip()
    return text_value[:10] if text_value else None


def _as_iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _flag(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "t", "yes"}
    return bool(value)


def _empty_figures() -> Dict[str, Any]:
    return {
        "ca": None,
        "ca_year": None,
        "ca_source": None,
        "rfa": None,
        "rfa_source": None,
    }


def _ensure_builtin(conn) -> None:
    sql = """
        INSERT INTO partner_parties (party_key, name, kind, created_at, updated_at)
        VALUES (:key, :name, :kind, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ON CONFLICT (party_key) DO NOTHING
    """
    for key, name, kind in BUILTIN_PARTIES:
        conn.execute(text(sql), {"key": key, "name": name, "kind": kind})


def _party_row(conn, key: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(text(
        """
        SELECT id, party_key, name, kind, created_by_name, created_at
        FROM partner_parties
        WHERE party_key = :key
        """
    ), {"key": key}).mappings().first()
    return dict(row) if row else None


def _counts(conn, party_id: int, today: str) -> Dict[str, int]:
    row = conn.execute(text(
        """
        SELECT
            COUNT(*) AS note_count,
            SUM(CASE
                WHEN follow_up_on IS NOT NULL AND follow_up_done = :done AND follow_up_on <= :today
                THEN 1 ELSE 0 END) AS open_follow_ups
        FROM partner_notes
        WHERE party_id = :party_id
        """
    ), {"party_id": party_id, "done": False, "today": today}).mappings().one()
    return {
        "note_count": int(row["note_count"] or 0),
        "open_follow_ups": int(row["open_follow_ups"] or 0),
    }


def _public_party(row: Dict[str, Any], figures: Dict[str, Any], counts: Dict[str, int]) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "key": row["party_key"],
        "name": row["name"],
        "kind": row["kind"],
        "created_by_name": row.get("created_by_name"),
        "created_at": _as_iso(row.get("created_at")),
        "note_count": counts["note_count"],
        "open_follow_ups": counts["open_follow_ups"],
        "figures": figures,
    }


def _links_for(conn, note_ids: List[int]) -> Dict[int, List[str]]:
    out = {note_id: [] for note_id in note_ids}
    if not note_ids:
        return out
    stmt = text(
        """
        SELECT note_id, code_union
        FROM partner_note_adherents
        WHERE note_id IN :ids
        ORDER BY code_union
        """
    ).bindparams(bindparam("ids", expanding=True))
    rows = conn.execute(stmt, {"ids": list(note_ids)}).mappings().all()
    for row in rows:
        out.setdefault(int(row["note_id"]), []).append(row["code_union"])
    return out


def _replace_links(conn, note_id: int, codes: List[str]) -> None:
    conn.execute(text(
        "DELETE FROM partner_note_adherents WHERE note_id = :note_id"
    ), {"note_id": note_id})
    for code in codes:
        conn.execute(text(
            """
            INSERT INTO partner_note_adherents (note_id, code_union)
            VALUES (:note_id, :code)
            """
        ), {"note_id": note_id, "code": code})


def _public_note(row: Dict[str, Any], codes: List[str], today: Optional[str] = None) -> Dict[str, Any]:
    today = today or date.today().isoformat()
    follow = _as_day(row.get("follow_up_on"))
    done = _flag(row.get("follow_up_done"))
    kind = row["note_type"]
    return {
        "id": int(row["id"]),
        "party_id": int(row["party_id"]),
        "party_key": row["party_key"],
        "party_name": row["party_name"],
        "noted_on": _as_day(row.get("noted_on")),
        "author_user_id": int(row["author_user_id"]),
        "author_name": row["author_name"],
        "note_type": kind,
        "note_type_label": NOTE_TYPES.get(kind, kind),
        "body": row["body"],
        "attachment_url": row.get("attachment_url"),
        "attachment_name": row.get("attachment_name"),
        "follow_up_on": follow,
        "follow_up_done": done,
        "follow_up_due": bool(follow) and not done and follow <= today,
        "code_unions": list(codes),
        "created_at": _as_iso(row.get("created_at")),
        "updated_at": _as_iso(row.get("updated_at")),
    }


_NOTE_SELECT = """
    SELECT n.id, n.party_id, n.noted_on, n.author_user_id, n.author_name, n.note_type,
           n.body, n.attachment_url, n.attachment_name, n.follow_up_on, n.follow_up_done,
           n.created_at, n.updated_at, p.party_key, p.name AS party_name
    FROM partner_notes n
    JOIN partner_parties p ON p.id = n.party_id
"""


def _load_notes(conn, where_sql: str, params: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = conn.execute(text(
        _NOTE_SELECT + " WHERE " + where_sql + " ORDER BY n.noted_on DESC, n.id DESC LIMIT :lim"
    ), params).mappings().all()
    notes = [dict(row) for row in rows]
    links = _links_for(conn, [int(note["id"]) for note in notes])
    today = params.get("today") or date.today().isoformat()
    return [_public_note(note, links.get(int(note["id"]), []), today) for note in notes]


def _load_one(conn, note_id: int) -> Dict[str, Any]:
    found = _load_notes(conn, "n.id = :note_id", {"note_id": note_id, "lim": 1})
    if not found:
        raise NotFound("Note introuvable.")
    return found[0]


def collect_platform_figures() -> Dict[str, Dict[str, Any]]:
    now = time.monotonic()
    cached = _figures_cache.get("data")
    if cached is not None and now - float(_figures_cache["at"]) < _FIGURES_TTL:
        return cached
    data = {key: _empty_figures() for key, _name, _kind in BUILTIN_PARTIES}
    for key, item in _sum_pure_data_ca().items():
        slot = data.setdefault(key, _empty_figures())
        slot["ca"] = item["ca"]
        slot["ca_year"] = item["year"]
        slot["ca_source"] = "pure_data"
    for key, amount in _rfa_from_live_import().items():
        slot = data.setdefault(key, _empty_figures())
        slot["rfa"] = amount
        slot["rfa_source"] = "import"
    _figures_cache["at"] = now
    _figures_cache["data"] = data
    return data


def _sum_pure_data_ca() -> Dict[str, Dict[str, Any]]:
    """CA cumulé Pure Data, dernière année présente, par plateforme canonique."""
    from app.services.pure_data_cumulative_supabase import normalize_platform

    engine = _engine()
    try:
        with engine.connect() as conn:
            if engine.dialect.name == "sqlite":
                exists = conn.execute(text(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'pure_data_cumulative'"
                )).first()
            else:
                exists = conn.execute(text(
                    "SELECT to_regclass('public.pure_data_cumulative')"
                )).scalar()
            if not exists:
                return {}
            rows = conn.execute(text(
                """
                SELECT UPPER(TRIM(fournisseur)) AS platform, annee AS year, SUM(ca) AS ca
                FROM pure_data_cumulative
                GROUP BY 1, 2
                """
            )).mappings().all()
    except Exception:
        return {}

    best: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        platform = normalize_platform(row.get("platform"))
        if not platform:
            continue
        try:
            year = int(row.get("year"))
            ca = round(float(row.get("ca") or 0), 2)
        except (TypeError, ValueError):
            continue
        current = best.get(platform)
        if current is None or year > current["year"]:
            best[platform] = {"year": year, "ca": ca}
        elif year == current["year"]:
            current["ca"] = round(current["ca"] + ca, 2)
    return best


def _rfa_from_live_import() -> Dict[str, float]:
    """RFA par plateforme si un import Excel/Sheets est déjà en mémoire. Sinon rien."""
    try:
        from app.services.compute import get_global_recap_rfa
        from app.storage import get_live_import

        live = get_live_import()
        if live is None:
            return {}
        recap = get_global_recap_rfa(live)
        amounts = recap.global_rfa_by_platform or {}
    except Exception:
        return {}
    out: Dict[str, float] = {}
    for platform, global_key in FIGURE_PLATFORMS.items():
        try:
            amount = round(float(amounts.get(global_key) or 0), 2)
        except (TypeError, ValueError):
            continue
        if amount:
            out[platform] = amount
    return out


def list_parties() -> Dict[str, Any]:
    from app.database import lease_begin, lease_connection

    _require_schema()
    with lease_begin() as conn:
        _ensure_builtin(conn)
    today = date.today().isoformat()
    figures = collect_platform_figures()
    with lease_connection() as conn:
        rows = conn.execute(text(
            """
            SELECT id, party_key, name, kind, created_by_name, created_at
            FROM partner_parties
            ORDER BY name, party_key
            """
        )).mappings().all()
        parties = []
        for row in rows:
            data = dict(row)
            counts = _counts(conn, int(data["id"]), today)
            slot = figures.get(data["party_key"]) or _empty_figures()
            parties.append(_public_party(data, slot, counts))
    return {"parties": parties}


def get_party(key: str) -> Dict[str, Any]:
    from app.database import lease_begin, lease_connection

    _require_schema()
    normalized = party_key(key)
    if not normalized:
        raise NotFound("Fournisseur introuvable.")
    with lease_begin() as conn:
        _ensure_builtin(conn)
    today = date.today().isoformat()
    with lease_connection() as conn:
        row = _party_row(conn, normalized)
        if not row:
            raise NotFound("Fournisseur introuvable.")
        counts = _counts(conn, int(row["id"]), today)
        notes = _load_notes(conn, "p.party_key = :party_key", {"party_key": normalized, "lim": 200, "today": today})
    figures = collect_platform_figures().get(normalized) or _empty_figures()
    payload = _public_party(row, figures, counts)
    payload["notes"] = notes
    return payload


def create_party(name: str, kind: str, key: Optional[str], author_user_id: int, author_name: str) -> Dict[str, Any]:
    from app.database import lease_begin

    _require_schema()
    label = (name or "").strip()
    if not label or len(label) > 120:
        raise ValueError("Indiquez un nom (120 caractères maximum).")
    if kind not in ("supplier", "partner"):
        raise ValueError("kind doit être supplier ou partner.")
    normalized = party_key(key or label)
    if len(normalized) < 2:
        raise ValueError("Le nom est trop court pour servir de clé.")
    with lease_begin() as conn:
        _ensure_builtin(conn)
        if _party_row(conn, normalized):
            raise Conflict("Ce fournisseur ou partenaire existe déjà.")
        conn.execute(text(
            """
            INSERT INTO partner_parties
                (party_key, name, kind, created_by_user_id, created_by_name, created_at, updated_at)
            VALUES
                (:key, :name, :kind, :user_id, :author, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """
        ), {
            "key": normalized,
            "name": label,
            "kind": kind,
            "user_id": int(author_user_id),
            "author": (author_name or "")[:120],
        })
        row = _party_row(conn, normalized)
    if not row:
        raise NotFound("Fournisseur introuvable.")
    return _public_party(row, _empty_figures(), {"note_count": 0, "open_follow_ups": 0})


def search_notes(
    *,
    party: Optional[str] = None,
    code_union: Optional[str] = None,
    note_type: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    follow_up: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    from app.database import lease_connection

    _require_schema()
    clauses = ["1 = 1"]
    today = date.today().isoformat()
    params: Dict[str, Any] = {"lim": max(1, min(int(limit or 100), 200)), "today": today, "done": False}
    if party:
        normalized = party_key(party)
        if not normalized:
            return {"notes": [], "total": 0}
        clauses.append("p.party_key = :party_key")
        params["party_key"] = normalized
    if code_union:
        clauses.append(
            "EXISTS (SELECT 1 FROM partner_note_adherents ax "
            "WHERE ax.note_id = n.id AND ax.code_union = :code_union)"
        )
        params["code_union"] = code_union.strip().upper()
    if note_type:
        clauses.append("n.note_type = :note_type")
        params["note_type"] = canonical_note_type(note_type)
    if date_from:
        clauses.append("n.noted_on >= :date_from")
        params["date_from"] = parse_day(date_from, "date_from")
    if date_to:
        clauses.append("n.noted_on <= :date_to")
        params["date_to"] = parse_day(date_to, "date_to")
    mode = (follow_up or "").strip().lower()
    if mode in {"open", "due", "ouverts", "dues"}:
        clauses.append("n.follow_up_on IS NOT NULL AND n.follow_up_done = :done")
        if mode in {"due", "dues"}:
            clauses.append("n.follow_up_on <= :today")
    elif mode:
        raise ValueError("follow_up doit être open ou due.")
    if q and q.strip():
        escaped = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        clauses.append("LOWER(n.body) LIKE :q ESCAPE '\\'")
        params["q"] = f"%{escaped}%"
    with lease_connection() as conn:
        notes = _load_notes(conn, " AND ".join(clauses), params)
    return {"notes": notes, "total": len(notes)}


def list_due_follow_ups(limit: int = 100) -> Dict[str, Any]:
    return search_notes(follow_up="due", limit=limit)


def get_note(note_id: int) -> Dict[str, Any]:
    from app.database import lease_connection

    _require_schema()
    with lease_connection() as conn:
        return _load_one(conn, int(note_id))


def create_note(
    key: str,
    *,
    author_user_id: int,
    author_name: str,
    body: str,
    note_type: str = "info",
    noted_on: Optional[str] = None,
    follow_up_on: Optional[str] = None,
    code_unions: Any = None,
) -> Dict[str, Any]:
    from app.database import lease_begin

    _require_schema()
    normalized = party_key(key)
    payload = {
        "body": clean_body(body),
        "note_type": canonical_note_type(note_type or "info"),
        "noted_on": parse_day(noted_on, "noted_on") or date.today().isoformat(),
        "follow_up_on": parse_day(follow_up_on, "follow_up_on"),
        "codes": clean_codes(code_unions),
        "author_name": (author_name or "Union").strip()[:120] or "Union",
        "author_user_id": int(author_user_id),
    }
    with lease_begin() as conn:
        _ensure_builtin(conn)
        party = _party_row(conn, normalized)
        if not party:
            raise NotFound("Fournisseur introuvable.")
        row = conn.execute(text(
            """
            INSERT INTO partner_notes (
                party_id, noted_on, author_user_id, author_name, note_type, body,
                follow_up_on, follow_up_done, created_at, updated_at
            ) VALUES (
                :party_id, :noted_on, :author_user_id, :author_name, :note_type, :body,
                :follow_up_on, :done, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            )
            RETURNING id
            """
        ), {
            "party_id": int(party["id"]),
            "noted_on": payload["noted_on"],
            "author_user_id": payload["author_user_id"],
            "author_name": payload["author_name"],
            "note_type": payload["note_type"],
            "body": payload["body"],
            "follow_up_on": payload["follow_up_on"],
            "done": False,
        }).mappings().one()
        note_id = int(row["id"])
        _replace_links(conn, note_id, payload["codes"])
        return _load_one(conn, note_id)


def update_note(note_id: int, author_user_id: int, fields: Dict[str, Any]) -> Dict[str, Any]:
    from app.database import lease_begin

    _require_schema()
    assignments = []
    params: Dict[str, Any] = {"note_id": int(note_id)}
    if "body" in fields:
        assignments.append("body = :body")
        params["body"] = clean_body(fields.get("body"))
    if "note_type" in fields:
        assignments.append("note_type = :note_type")
        params["note_type"] = canonical_note_type(fields.get("note_type"))
    if "noted_on" in fields:
        day = parse_day(fields.get("noted_on"), "noted_on")
        if not day:
            raise ValueError("La date de la note est obligatoire.")
        assignments.append("noted_on = :noted_on")
        params["noted_on"] = day
    if "follow_up_on" in fields:
        assignments.append("follow_up_on = :follow_up_on")
        params["follow_up_on"] = parse_day(fields.get("follow_up_on"), "follow_up_on")
    if "follow_up_done" in fields:
        assignments.append("follow_up_done = :follow_up_done")
        params["follow_up_done"] = bool(fields.get("follow_up_done"))
    codes = clean_codes(fields["code_unions"]) if "code_unions" in fields else None
    if not assignments and codes is None:
        raise ValueError("Aucun champ à modifier.")
    with lease_begin() as conn:
        current = _load_one(conn, int(note_id))
        if int(current["author_user_id"]) != int(author_user_id):
            raise PermissionError("Seul l'auteur peut modifier cette note.")
        if assignments:
            assignments.append("updated_at = CURRENT_TIMESTAMP")
            conn.execute(text(
                "UPDATE partner_notes SET " + ", ".join(assignments) + " WHERE id = :note_id"
            ), params)
        if codes is not None:
            _replace_links(conn, int(note_id), codes)
            conn.execute(text(
                "UPDATE partner_notes SET updated_at = CURRENT_TIMESTAMP WHERE id = :note_id"
            ), {"note_id": int(note_id)})
        return _load_one(conn, int(note_id))


def delete_note(note_id: int, author_user_id: int) -> None:
    from app.database import lease_begin

    _require_schema()
    with lease_begin() as conn:
        current = _load_one(conn, int(note_id))
        if int(current["author_user_id"]) != int(author_user_id):
            raise PermissionError("Seul l'auteur peut supprimer cette note.")
        conn.execute(text(
            "DELETE FROM partner_note_adherents WHERE note_id = :note_id"
        ), {"note_id": int(note_id)})
        conn.execute(text(
            "DELETE FROM partner_notes WHERE id = :note_id"
        ), {"note_id": int(note_id)})


def save_attachment(
    note_id: int,
    author_user_id: int,
    content: bytes,
    filename: str,
    content_type: str,
) -> Dict[str, Any]:
    from app.database import lease_begin
    from app.services.supabase_storage import upload_image

    _require_schema()
    if not content:
        raise ValueError("Le fichier est vide.")
    if len(content) > MAX_ATTACHMENT:
        raise ValueError("Le fichier dépasse 8 Mo.")
    kind = (content_type or "").split(";")[0].strip().lower()
    ext = _ATTACHMENT_TYPES.get(kind)
    if not ext:
        suffix = ""
        if "." in (filename or ""):
            suffix = "." + filename.rsplit(".", 1)[-1].lower()
        ext = suffix if suffix in set(_ATTACHMENT_TYPES.values()) else ""
    if not ext:
        raise ValueError("Pièce jointe acceptée : PDF, JPEG, PNG, WEBP ou GIF.")
    from app.database import lease_connection

    with lease_connection() as conn:
        current = _load_one(conn, int(note_id))
    if int(current["author_user_id"]) != int(author_user_id):
        raise PermissionError("Seul l'auteur peut joindre un fichier à cette note.")
    stored = f"{uuid.uuid4().hex}{ext}"
    safe_name = re.sub(r"[^\w.\- ]+", "", (filename or stored))[:180] or stored
    url = upload_image(content, stored, "partner_notes", kind or "application/octet-stream")
    with lease_begin() as conn:
        conn.execute(text(
            """
            UPDATE partner_notes
            SET attachment_url = :url, attachment_name = :name, updated_at = CURRENT_TIMESTAMP
            WHERE id = :note_id
            """
        ), {"url": url[:500], "name": safe_name, "note_id": int(note_id)})
        return _load_one(conn, int(note_id))


def attachment_filename_known(filename: str) -> bool:
    from app.database import lease_connection

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", filename or ""):
        return False
    if not _schema_ready():
        return False
    with lease_connection() as conn:
        row = conn.execute(text(
            "SELECT 1 FROM partner_notes WHERE attachment_url LIKE :tail"
        ), {"tail": f"%/{filename}"}).first()
    return row is not None
