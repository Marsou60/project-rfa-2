"""Pub plein écran à l'ouverture.

Plusieurs pubs peuvent être actives en même temps : elles forment un carrousel,
triées par `position` puis par date de création. Le serveur renvoie à chaque
appel toutes les pubs actives qui ciblent la personne, même si elles ont déjà
été vues aujourd'hui. L'affichage « une fois par lancement » est décidé par le
client. Chaque pub réellement affichée enregistre une vue (`seen`), la croix
(après « Passer ») enregistre la fermeture de la pub en cours, et le bouton
coloré enregistre le clic sans fermer la pub.

Les tables viennent du script SQL. Tant qu'il n'est pas appliqué, la lecture
répond qu'il n'y a rien à afficher.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import List, Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlmodel import Session, select

from app.models import AppAnnouncement, AppAnnouncementView, User, UserRole

PARIS = ZoneInfo("Europe/Paris")
AUDIENCES = ("union", "adherents", "all")
MAX_CAROUSEL = 10
MAX_POSITION = 9999
CHANNELS = ("web", "mobile")
UNION_ROLES = {"ADMIN", "COMMERCIAL"}
SCHEMA_MESSAGE = (
    "Les tables de la pub d'ouverture ne sont pas créées. "
    "Lancez le script SQL backend/sql/2026-12-08_encart_ouverture."
)


class AnnouncementError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(detail)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def paris_date(moment: Optional[datetime] = None) -> date:
    moment = moment or _now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(PARIS).date()


def _role_value(user: User) -> str:
    role = getattr(user, "role", None)
    if isinstance(role, UserRole):
        return role.value
    return str(role or "")


def in_audience(user: User, audience: str) -> bool:
    role = _role_value(user)
    if audience == "all":
        return role in {"ADMIN", "COMMERCIAL", "ADHERENT"}
    if audience == "union":
        return role in UNION_ROLES
    if audience == "adherents":
        return role == "ADHERENT"
    return False


def _missing_schema(exc: BaseException) -> bool:
    text = str(exc).lower()
    if "app_announcement" not in text:
        return False
    return (
        "no such table" in text
        or "does not exist" in text
        or "undefinedtable" in text
        or "relation" in text
    )


def _schema_ready(session: Session) -> bool:
    try:
        session.exec(select(AppAnnouncement).limit(1)).all()
        return True
    except (OperationalError, ProgrammingError) as exc:
        session.rollback()
        if _missing_schema(exc):
            return False
        raise


def _benefits_out(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _public(row: AppAnnouncement) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "body": row.body or "",
        "benefits": _benefits_out(row.benefits),
        "image_url": row.image_url,
        "cta_label": row.cta_label,
        "cta_url": row.cta_url,
        "countdown_seconds": row.countdown_seconds,
        "audience": row.audience,
        "position": row.position,
    }


def _admin(row: AppAnnouncement) -> dict:
    payload = _public(row)
    payload.update({
        "is_active": bool(row.is_active),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    })
    return payload


def _http_url(value, *, allow_upload: bool) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > 500:
        raise AnnouncementError(400, "L'adresse est trop longue.")
    lowered = text.lower()
    if lowered.startswith("javascript:") or lowered.startswith("data:"):
        raise AnnouncementError(400, "Ce type de lien n'est pas autorisé.")
    if allow_upload and text.startswith("/api/uploads/"):
        return text
    parsed = urlparse(text)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return text
    raise AnnouncementError(400, "L'adresse doit commencer par http:// ou https://.")


def _validate(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise AnnouncementError(400, "Corps de requête invalide.")
    title = str(payload.get("title") or "").strip()
    if not title or len(title) > 160:
        raise AnnouncementError(400, "Le titre est obligatoire (160 caractères maximum).")
    body = str(payload.get("body") or "").strip()
    if len(body) > 4000:
        raise AnnouncementError(400, "Le texte dépasse 4000 caractères.")
    raw_benefits = payload.get("benefits") or []
    if isinstance(raw_benefits, str):
        raw_benefits = [line.strip() for line in raw_benefits.splitlines()]
    if not isinstance(raw_benefits, list):
        raise AnnouncementError(400, "Les bénéfices doivent être une liste.")
    benefits = []
    for item in raw_benefits:
        line = str(item or "").strip()
        if not line:
            continue
        if len(line) > 180:
            raise AnnouncementError(400, "Chaque bénéfice tient en 180 caractères.")
        benefits.append(line)
    if len(benefits) > 4:
        raise AnnouncementError(400, "Quatre bénéfices maximum.")
    if not body and not benefits:
        raise AnnouncementError(400, "Ajoutez un texte ou au moins un bénéfice.")
    countdown = payload.get("countdown_seconds", 5)
    try:
        countdown = int(countdown)
    except (TypeError, ValueError):
        raise AnnouncementError(400, "Le compte à rebours est un nombre de secondes.")
    if countdown < 1 or countdown > 60:
        raise AnnouncementError(400, "Le compte à rebours est compris entre 1 et 60 secondes.")
    audience = str(payload.get("audience") or "adherents").strip().lower()
    if audience not in AUDIENCES:
        raise AnnouncementError(400, "La cible vaut union, adherents ou all.")
    cta_label = str(payload.get("cta_label") or "").strip() or None
    cta_url = _http_url(payload.get("cta_url"), allow_upload=False)
    if bool(cta_label) != bool(cta_url):
        raise AnnouncementError(400, "Le bouton et son lien vont ensemble.")
    if cta_label and len(cta_label) > 80:
        raise AnnouncementError(400, "Le libellé du bouton tient en 80 caractères.")
    is_active = bool(payload.get("is_active", False))
    position = None
    if payload.get("position") not in (None, ""):
        try:
            position = int(payload.get("position"))
        except (TypeError, ValueError):
            raise AnnouncementError(400, "La position est un nombre entier.")
        if position < 0 or position > MAX_POSITION:
            raise AnnouncementError(400, f"La position est comprise entre 0 et {MAX_POSITION}.")
    return {
        "title": title,
        "body": body,
        "benefits": benefits,
        "image_url": _http_url(payload.get("image_url"), allow_upload=True),
        "cta_label": cta_label,
        "cta_url": cta_url,
        "countdown_seconds": countdown,
        "audience": audience,
        "is_active": is_active,
        "position": position,
    }


def _require_schema(session: Session) -> None:
    if not _schema_ready(session):
        raise AnnouncementError(503, SCHEMA_MESSAGE)


def _ordered(statement):
    return statement.order_by(
        AppAnnouncement.position, AppAnnouncement.created_at, AppAnnouncement.id
    )


def _next_position(session: Session) -> int:
    rows = session.exec(select(AppAnnouncement.position)).all()
    return (max((value or 0) for value in rows) + 1) if rows else 1


def today_for_user(session: Session, user: User, *, now: Optional[datetime] = None) -> dict:
    """Renvoie les pubs actives de la personne, dans l'ordre du carrousel.

    `announcements` est la liste complète. `announcement` reste la première
    pub : un ancien client, qui n'attend qu'un seul objet, continue de
    fonctionner. Une vue du jour ne masque pas la pub : le client ne
    l'affiche qu'une fois par lancement."""
    del now  # conservé pour les appelants ; le jour de Paris ne filtre plus l'affichage
    if not _schema_ready(session):
        return {"show": False, "reason": "unavailable", "announcement": None, "announcements": []}
    rows = session.exec(
        _ordered(select(AppAnnouncement).where(AppAnnouncement.is_active == True))  # noqa: E712
    ).all()
    if not rows:
        return {"show": False, "reason": "inactive", "announcement": None, "announcements": []}
    mine: List[AppAnnouncement] = [row for row in rows if in_audience(user, row.audience)][:MAX_CAROUSEL]
    if not mine:
        return {"show": False, "reason": "audience", "announcement": None, "announcements": []}
    items = [_public(row) for row in mine]
    return {"show": True, "reason": None, "announcement": items[0], "announcements": items}


def list_announcements(session: Session) -> dict:
    if not _schema_ready(session):
        return {"schema_ready": False, "items": []}
    rows = session.exec(_ordered(select(AppAnnouncement))).all()
    return {"schema_ready": True, "items": [_admin(row) for row in rows]}


def create_announcement(session: Session, payload: dict) -> dict:
    _require_schema(session)
    data = _validate(payload)
    moment = _now()
    if data["position"] is None:
        data["position"] = _next_position(session)
    row = AppAnnouncement(created_at=moment, updated_at=moment, **data)
    session.add(row)
    session.commit()
    session.refresh(row)
    return _admin(row)


def update_announcement(session: Session, announcement_id: int, payload: dict) -> dict:
    _require_schema(session)
    row = session.get(AppAnnouncement, announcement_id)
    if row is None:
        raise AnnouncementError(404, "Pub introuvable.")
    data = _validate(payload)
    if data["position"] is None:
        data["position"] = row.position
    for key, value in data.items():
        setattr(row, key, value)
    row.updated_at = _now()
    session.add(row)
    session.commit()
    session.refresh(row)
    return _admin(row)


def delete_announcement(session: Session, announcement_id: int) -> dict:
    _require_schema(session)
    row = session.get(AppAnnouncement, announcement_id)
    if row is None:
        raise AnnouncementError(404, "Pub introuvable.")
    views = session.exec(
        select(AppAnnouncementView).where(AppAnnouncementView.announcement_id == row.id)
    ).all()
    for view in views:
        session.delete(view)
    session.delete(row)
    session.commit()
    return {"deleted": True}


def _channel(value) -> str:
    channel = str(value or "").strip().lower()
    if channel not in CHANNELS:
        raise AnnouncementError(400, "Canal invalide.")
    return channel


def _existing_view(session: Session, announcement_id: int, user_id: int, day: date):
    return session.exec(
        select(AppAnnouncementView).where(
            AppAnnouncementView.announcement_id == announcement_id,
            AppAnnouncementView.user_id == user_id,
            AppAnnouncementView.viewed_on == day,
        )
    ).first()


def _load_for_event(session: Session, user: User, announcement_id: int) -> AppAnnouncement:
    _require_schema(session)
    row = session.get(AppAnnouncement, announcement_id)
    if row is None:
        raise AnnouncementError(404, "Pub introuvable.")
    if not in_audience(user, row.audience):
        raise AnnouncementError(403, "Cette pub ne vous est pas destinée.")
    return row


def _save_view(session: Session, view: AppAnnouncementView, *, created: bool) -> AppAnnouncementView:
    session.add(view)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        if not created:
            raise
        existing = _existing_view(session, view.announcement_id, view.user_id, view.viewed_on)
        if existing is None:
            raise
        if view.viewed_at and not existing.viewed_at:
            existing.viewed_at = view.viewed_at
        if view.dismissed and not existing.dismissed:
            existing.dismissed = True
            existing.viewed_at = existing.viewed_at or view.viewed_at
        if view.cta_clicked and not existing.cta_clicked:
            existing.cta_clicked = True
            existing.cta_clicked_at = view.cta_clicked_at
        session.add(existing)
        session.commit()
        session.refresh(existing)
        return existing
    session.refresh(view)
    return view


def _event_payload(view: AppAnnouncementView) -> dict:
    return {
        "recorded": True,
        "dismissed": bool(view.dismissed),
        "cta_clicked": bool(view.cta_clicked),
        "viewed_on": view.viewed_on.isoformat(),
    }


def _as_id(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise AnnouncementError(400, "Pub introuvable.")
    if number < 1:
        raise AnnouncementError(400, "Pub introuvable.")
    return number


def dismiss(session: Session, user: User, announcement_id: int, channel: str, *, now: Optional[datetime] = None) -> dict:
    row = _load_for_event(session, user, _as_id(announcement_id))
    moment = now or _now()
    day = paris_date(moment)
    existing = _existing_view(session, row.id, user.id, day)
    if existing and existing.dismissed:
        return _event_payload(existing)
    created = existing is None
    view = existing or AppAnnouncementView(
        announcement_id=row.id,
        user_id=user.id,
        username=(user.username or "utilisateur")[:80],
        display_name=(user.display_name or None),
        viewed_on=day,
        channel=_channel(channel),
    )
    if existing is not None:
        view.channel = _channel(channel)
    view.dismissed = True
    view.viewed_at = view.viewed_at or moment
    if view.display_name and len(view.display_name) > 160:
        view.display_name = view.display_name[:160]
    saved = _save_view(session, view, created=created)
    return _event_payload(saved)


def seen(session: Session, user: User, announcement_id: int, channel: str, *, now: Optional[datetime] = None) -> dict:
    """Enregistre qu'une pub a réellement été affichée (une ligne par pub, personne et jour)."""
    row = _load_for_event(session, user, _as_id(announcement_id))
    moment = now or _now()
    day = paris_date(moment)
    existing = _existing_view(session, row.id, user.id, day)
    if existing and existing.viewed_at:
        return _event_payload(existing)
    created = existing is None
    view = existing or AppAnnouncementView(
        announcement_id=row.id,
        user_id=user.id,
        username=(user.username or "utilisateur")[:80],
        display_name=(user.display_name or None),
        viewed_on=day,
        channel=_channel(channel),
        dismissed=False,
    )
    if existing is not None:
        view.channel = _channel(channel)
    view.viewed_at = moment
    if view.display_name and len(view.display_name) > 160:
        view.display_name = view.display_name[:160]
    saved = _save_view(session, view, created=created)
    return _event_payload(saved)


def move_announcement(session: Session, announcement_id: int, direction: str) -> dict:
    """Monte ou descend une pub d'un cran dans l'ordre du carrousel.

    Les positions sont renumérotées 1..n dans l'ordre actuel (position, date),
    puis la pub est échangée avec sa voisine."""
    _require_schema(session)
    if direction not in ("up", "down"):
        raise AnnouncementError(400, "La direction vaut up ou down.")
    rows = list(session.exec(_ordered(select(AppAnnouncement))).all())
    index = next((i for i, row in enumerate(rows) if row.id == announcement_id), None)
    if index is None:
        raise AnnouncementError(404, "Pub introuvable.")
    target = index - 1 if direction == "up" else index + 1
    if 0 <= target < len(rows):
        rows[index], rows[target] = rows[target], rows[index]
    moment = _now()
    for number, row in enumerate(rows, start=1):
        if row.position != number:
            row.position = number
            row.updated_at = moment
            session.add(row)
    session.commit()
    return list_announcements(session)


def click_cta(session: Session, user: User, announcement_id: int, channel: str, *, now: Optional[datetime] = None) -> dict:
    row = _load_for_event(session, user, _as_id(announcement_id))
    if not row.cta_url:
        raise AnnouncementError(400, "Cette pub n'a pas de bouton.")
    moment = now or _now()
    day = paris_date(moment)
    existing = _existing_view(session, row.id, user.id, day)
    if existing and existing.cta_clicked:
        return _event_payload(existing)
    created = existing is None
    view = existing or AppAnnouncementView(
        announcement_id=row.id,
        user_id=user.id,
        username=(user.username or "utilisateur")[:80],
        display_name=(user.display_name or None),
        viewed_on=day,
        channel=_channel(channel),
        dismissed=False,
    )
    view.cta_clicked = True
    view.cta_clicked_at = moment
    view.viewed_at = view.viewed_at or moment
    if view.display_name and len(view.display_name) > 160:
        view.display_name = view.display_name[:160]
    saved = _save_view(session, view, created=created)
    return _event_payload(saved)


def stats_for(session: Session, announcement_id: int) -> dict:
    _require_schema(session)
    row = session.get(AppAnnouncement, announcement_id)
    if row is None:
        raise AnnouncementError(404, "Pub introuvable.")
    views = session.exec(
        select(AppAnnouncementView)
        .where(AppAnnouncementView.announcement_id == row.id)
        .order_by(AppAnnouncementView.id.desc())
    ).all()
    items = []
    for view in views[:500]:
        account = session.get(User, view.user_id)
        role = _role_value(account) if account is not None else None
        items.append({
            "id": view.id,
            "user_id": view.user_id,
            "username": view.username,
            "display_name": view.display_name,
            "role": role,
            "viewed_on": view.viewed_on.isoformat(),
            "viewed_at": view.viewed_at.isoformat() if view.viewed_at else None,
            "channel": view.channel,
            "dismissed": bool(view.dismissed),
            "cta_clicked": bool(view.cta_clicked),
            "cta_clicked_at": view.cta_clicked_at.isoformat() if view.cta_clicked_at else None,
        })
    return {
        "announcement_id": row.id,
        "views": sum(1 for view in views if view.viewed_at),
        "cta_clicks": sum(1 for view in views if view.cta_clicked),
        "rows": items,
    }
