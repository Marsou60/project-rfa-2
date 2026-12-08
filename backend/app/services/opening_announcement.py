"""Pub plein écran à l'ouverture.

Une seule pub active. Chaque personne de la cible la voit au plus une fois
par jour calendaire Europe/Paris. La fermeture (croix après « Passer »)
enregistre la vue. Le bouton coloré enregistre le clic sans fermer la pub.

Les tables viennent du script SQL. Tant qu'il n'est pas appliqué, la lecture
répond qu'il n'y a rien à afficher.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlmodel import Session, select

from app.models import AppAnnouncement, AppAnnouncementView, User, UserRole

PARIS = ZoneInfo("Europe/Paris")
AUDIENCES = ("union", "adherents", "all")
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
    }


def _require_schema(session: Session) -> None:
    if not _schema_ready(session):
        raise AnnouncementError(503, SCHEMA_MESSAGE)


def _deactivate_others(session: Session, keep_id: Optional[int]) -> None:
    rows = session.exec(
        select(AppAnnouncement).where(AppAnnouncement.is_active == True)  # noqa: E712
    ).all()
    moment = _now()
    for row in rows:
        if keep_id is None or row.id != keep_id:
            row.is_active = False
            row.updated_at = moment
            session.add(row)
    session.flush()


def today_for_user(session: Session, user: User, *, now: Optional[datetime] = None) -> dict:
    if not _schema_ready(session):
        return {"show": False, "reason": "unavailable", "announcement": None}
    row = session.exec(
        select(AppAnnouncement).where(AppAnnouncement.is_active == True)  # noqa: E712
    ).first()
    if row is None:
        return {"show": False, "reason": "inactive", "announcement": None}
    if not in_audience(user, row.audience):
        return {"show": False, "reason": "audience", "announcement": None}
    day = paris_date(now or _now())
    seen = session.exec(
        select(AppAnnouncementView).where(
            AppAnnouncementView.announcement_id == row.id,
            AppAnnouncementView.user_id == user.id,
            AppAnnouncementView.viewed_on == day,
            AppAnnouncementView.dismissed == True,  # noqa: E712
        )
    ).first()
    if seen is not None:
        return {"show": False, "reason": "already_seen", "announcement": None}
    return {"show": True, "reason": None, "announcement": _public(row)}


def list_announcements(session: Session) -> dict:
    if not _schema_ready(session):
        return {"schema_ready": False, "items": []}
    rows = session.exec(select(AppAnnouncement).order_by(AppAnnouncement.id.desc())).all()
    return {"schema_ready": True, "items": [_admin(row) for row in rows]}


def create_announcement(session: Session, payload: dict) -> dict:
    _require_schema(session)
    data = _validate(payload)
    moment = _now()
    if data["is_active"]:
        _deactivate_others(session, None)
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
    if data["is_active"]:
        _deactivate_others(session, row.id)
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
        if view.dismissed and not existing.dismissed:
            existing.dismissed = True
            existing.viewed_at = view.viewed_at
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
    view.viewed_at = moment
    if view.display_name and len(view.display_name) > 160:
        view.display_name = view.display_name[:160]
    saved = _save_view(session, view, created=created)
    return _event_payload(saved)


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
        "views": sum(1 for view in views if view.dismissed),
        "cta_clicks": sum(1 for view in views if view.cta_clicked),
        "rows": items,
    }
