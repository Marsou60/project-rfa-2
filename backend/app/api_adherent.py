"""Routes de l'espace adhérent (lecture seule)."""
from fastapi import APIRouter, Depends, HTTPException

from app.api import require_staff_or_adherent
from app.models import User, UserRole
from app.threadpool_route import ThreadpoolAPIRoute

router = APIRouter(route_class=ThreadpoolAPIRoute)


@router.get("/adherent/mon-union")
def adherent_mon_union(user: User = Depends(require_staff_or_adherent)):
    """Fiche magasin et référent Union de l'adhérent connecté."""
    if user.role != UserRole.ADHERENT:
        raise HTTPException(status_code=403, detail="Réservé aux comptes adhérents")
    from app.services.adherent_space import mon_union

    code = (user.linked_code_union or "").strip().upper() or None
    groupe = (user.linked_groupe or "").strip() or None
    try:
        return mon_union(code, None if code else groupe)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Mon Union indisponible : {e}")
