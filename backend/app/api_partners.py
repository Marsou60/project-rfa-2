"""
API fournisseurs et partenaires.

Deux authentifications :
- le jeton de session (Authorization: Bearer), comme le reste de l'application ;
- une clé machine PARTNER_NOTES_API_KEY, en-tête X-Api-Key ou Bearer.

La clé, pour créer ou modifier, envoie aussi X-Partner-Notes-Author
(identifiant ou nom affiché d'une personne autorisée). La note lui est attribuée.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.api import decode_token
from app.database import PARTNER_NOTES_DIR, get_session
from app.models import User
from app.services.client_notes import note_author
from app.services.partner_notes import (
    Conflict,
    NotFound,
    SchemaMissing,
    attachment_filename_known,
    create_note,
    create_party,
    delete_note,
    get_note,
    get_party,
    list_due_follow_ups,
    list_parties,
    save_attachment,
    search_notes,
    update_note,
)
from app.services.partner_notes_access import api_key_matches, user_can_access_partner_notes
from app.threadpool_route import ThreadpoolAPIRoute

router = APIRouter(prefix="/partners", route_class=ThreadpoolAPIRoute, tags=["partenaires"])
uploads_router = APIRouter(route_class=ThreadpoolAPIRoute, tags=["partenaires"])


class PartyCreate(BaseModel):
    name: str
    kind: str = "supplier"
    key: Optional[str] = None


class NoteWrite(BaseModel):
    body: Optional[str] = None
    note_type: Optional[str] = None
    noted_on: Optional[str] = None
    follow_up_on: Optional[str] = None
    follow_up_done: Optional[bool] = None
    code_unions: Optional[List[str]] = None


class NoteCreate(NoteWrite):
    body: str = Field(..., min_length=1)


@dataclass
class Actor:
    user: Optional[User]
    via_api_key: bool


def _find_allowed_user(session: Session, name: str) -> Optional[User]:
    from app.services.partner_notes_access import allowed_tokens

    wanted = (name or "").strip()
    if not wanted:
        return None
    rows = session.exec(select(User).where(User.is_active == True)).all()  # noqa: E712
    exact = []
    by_word = []
    tokens = allowed_tokens()
    for user in rows:
        if not user_can_access_partner_notes(user):
            continue
        username = (user.username or "").strip()
        display = (user.display_name or "").strip()
        local = username.split("@", 1)[0]
        if wanted.casefold() in {username.casefold(), display.casefold(), local.casefold()}:
            exact.append(user)
            continue
        words = {part.casefold() for part in re.findall(r"[A-Za-z0-9]+", display)}
        if wanted.casefold() in words and wanted.upper() in tokens:
            by_word.append(user)
    found = exact or by_word
    if len(found) == 1:
        return found[0]
    return None


def require_partner_actor(
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None, alias="X-Api-Key"),
    x_author: Optional[str] = Header(None, alias="X-Partner-Notes-Author"),
    session: Session = Depends(get_session),
) -> Actor:
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    if token:
        user_id = decode_token(token)
        if user_id:
            user = session.get(User, user_id)
            if not user or not user.is_active:
                raise HTTPException(status_code=401, detail="Non authentifié")
            if not user_can_access_partner_notes(user):
                raise HTTPException(
                    status_code=403,
                    detail="Accès réservé à Julien, Mourad, Malik, Martial et Vanessa.",
                )
            return Actor(user=user, via_api_key=False)
    presented = (x_api_key or "").strip() or token
    if api_key_matches(presented):
        if x_author and str(x_author).strip():
            named = _find_allowed_user(session, str(x_author))
            if named is None:
                raise HTTPException(
                    status_code=400,
                    detail="Auteur inconnu ou non autorisé pour ces notes.",
                )
            return Actor(user=named, via_api_key=True)
        return Actor(user=None, via_api_key=True)
    raise HTTPException(status_code=401, detail="Non authentifié")


def _writer(actor: Actor) -> User:
    if actor.user is None:
        raise HTTPException(
            status_code=400,
            detail="Indiquez l'auteur avec l'en-tête X-Partner-Notes-Author (identifiant ou nom affiché).",
        )
    return actor.user


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except SchemaMissing as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Conflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _provided(payload: BaseModel) -> dict:
    return payload.model_dump(exclude_unset=True)


@router.get("/access")
def partner_access(actor: Actor = Depends(require_partner_actor)):
    """Indique si l'appelant peut ouvrir le journal. 403 pour les autres comptes."""
    user = actor.user
    return {
        "allowed": True,
        "via_api_key": actor.via_api_key,
        "user_id": user.id if user else None,
        "username": user.username if user else None,
        "display_name": user.display_name if user else None,
    }


@router.get("")
def partner_list(_actor: Actor = Depends(require_partner_actor)):
    """Liste les fournisseurs et partenaires, avec CA / RFA connus et le nombre de notes."""
    return _call(list_parties)


@router.post("", status_code=201)
def partner_create(payload: PartyCreate, actor: Actor = Depends(require_partner_actor)):
    """Ajoute un fournisseur (kind=supplier) ou un partenaire (kind=partner)."""
    user = _writer(actor)
    return _call(
        create_party,
        payload.name,
        payload.kind,
        payload.key,
        user.id,
        note_author(user),
    )


@router.get("/notes")
def partner_notes_search(
    party: Optional[str] = Query(None, description="Clé fournisseur, ex. ACR"),
    code_union: Optional[str] = Query(None, description="Adhérent lié"),
    note_type: Optional[str] = Query(None, description="rendez-vous, appel, negociation, litige, info"),
    date_from: Optional[str] = Query(None, description="AAAA-MM-JJ, date de la note"),
    date_to: Optional[str] = Query(None),
    follow_up: Optional[str] = Query(None, description="open (non traitées) ou due (échéance atteinte)"),
    q: Optional[str] = Query(None, description="Texte contenu dans la note"),
    limit: int = Query(100, ge=1, le=200),
    _actor: Actor = Depends(require_partner_actor),
):
    return _call(
        search_notes,
        party=party,
        code_union=code_union,
        note_type=note_type,
        date_from=date_from,
        date_to=date_to,
        follow_up=follow_up,
        q=q,
        limit=limit,
    )


@router.get("/follow-ups")
def partner_follow_ups(
    limit: int = Query(100, ge=1, le=200),
    _actor: Actor = Depends(require_partner_actor),
):
    """Relances dont la date est atteinte et qui ne sont pas marquées traitées."""
    return _call(list_due_follow_ups, limit)


@router.get("/notes/{note_id}")
def partner_note_get(note_id: int, _actor: Actor = Depends(require_partner_actor)):
    return _call(get_note, note_id)


@router.patch("/notes/{note_id}")
def partner_note_update(
    note_id: int,
    payload: NoteWrite = Body(...),
    actor: Actor = Depends(require_partner_actor),
):
    user = _writer(actor)
    return _call(update_note, note_id, user.id, _provided(payload))


@router.delete("/notes/{note_id}")
def partner_note_delete(note_id: int, actor: Actor = Depends(require_partner_actor)):
    user = _writer(actor)
    _call(delete_note, note_id, user.id)
    return {"deleted": True, "id": note_id}


@router.post("/notes/{note_id}/attachment")
def partner_note_attachment(
    note_id: int,
    file: UploadFile = File(...),
    actor: Actor = Depends(require_partner_actor),
):
    """Dépose un PDF ou une image. Réutilise le bucket Supabase `uploads`."""
    user = _writer(actor)
    content = file.file.read()
    return _call(
        save_attachment,
        note_id,
        user.id,
        content,
        file.filename or "piece-jointe",
        file.content_type or "",
    )


@router.get("/{key}")
def partner_get(key: str, _actor: Actor = Depends(require_partner_actor)):
    """Une fiche : identité, chiffres connus, fil de notes du plus récent au plus ancien."""
    return _call(get_party, key)


@router.post("/{key}/notes", status_code=201)
def partner_note_create(
    key: str,
    payload: NoteCreate,
    actor: Actor = Depends(require_partner_actor),
):
    user = _writer(actor)
    fields = _provided(payload)
    return _call(
        create_note,
        key,
        author_user_id=user.id,
        author_name=note_author(user),
        body=fields.get("body") or "",
        note_type=fields.get("note_type") or "info",
        noted_on=fields.get("noted_on"),
        follow_up_on=fields.get("follow_up_on"),
        code_unions=fields.get("code_unions"),
    )


@uploads_router.get("/uploads/partner-notes/{filename}")
def partner_note_file(filename: str, _actor: Actor = Depends(require_partner_actor)):
    """Fichier déposé en local. Sur Railway le fichier est une URL Supabase publique."""
    if not attachment_filename_known(filename):
        raise HTTPException(status_code=404, detail="Pièce jointe introuvable.")
    path = os.path.join(PARTNER_NOTES_DIR, filename)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Pièce jointe introuvable.")
    return FileResponse(path)
