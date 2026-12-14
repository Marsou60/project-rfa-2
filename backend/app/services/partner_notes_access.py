"""
Qui peut lire et écrire les notes fournisseurs / partenaires.

La liste par défaut est la même que les alertes réseau
(PUSH_BROADCAST_USERNAMES) : julien, mourad, malik, martial, vanessa.
Le login de Julien dans l'application est RYHAN, nom affiché
« Ryhan Julien » : un mot du nom affiché suffit, comme pour les push.

Pour changer la liste sans modifier le code :
    PARTNER_NOTES_ALLOWED_USERS=julien,mourad,malik,martial,vanessa

Un compte passe si, sans tenir compte de la casse :
- son identifiant, ou la partie avant @, est dans la liste ;
- un alias ci-dessous est dans la liste ;
- un mot de son nom affiché est dans la liste.

Le rôle (ADMIN, COMMERCIAL, ADHERENT) ne donne aucun droit tout seul.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from typing import Any, Optional

DEFAULT_ALLOWED = ("julien", "mourad", "malik", "martial", "vanessa")

# Identifiants de connexion qui ne sont pas le prénom.
USERNAME_ALIASES = {
    "RYHAN": "JULIEN",
}

ENV_ALLOWED = "PARTNER_NOTES_ALLOWED_USERS"
ENV_API_KEY = "PARTNER_NOTES_API_KEY"


def allowed_tokens() -> set:
    raw = os.environ.get(ENV_ALLOWED, "")
    if not raw.strip():
        raw = ",".join(DEFAULT_ALLOWED)
    return {part.strip().upper() for part in raw.split(",") if part.strip()}


def user_can_access_partner_notes(user: Any) -> bool:
    if not user or not getattr(user, "is_active", True):
        return False
    tokens = allowed_tokens()
    username = str(getattr(user, "username", "") or "").strip().upper()
    local = username.split("@", 1)[0]
    if username in tokens or local in tokens:
        return True
    alias = USERNAME_ALIASES.get(username) or USERNAME_ALIASES.get(local)
    if alias and alias in tokens:
        return True
    display = str(getattr(user, "display_name", "") or "").upper()
    words = set(re.findall(r"[A-Z0-9]+", display))
    return bool(words & tokens)


def api_key_matches(presented: Optional[str]) -> bool:
    """Vrai si la clé présentée est celle de PARTNER_NOTES_API_KEY. Vide = refus."""
    expected = os.environ.get(ENV_API_KEY, "").strip()
    given = (presented or "").strip()
    if not expected or not given:
        return False
    return hmac.compare_digest(
        hashlib.sha256(given.encode()).digest(),
        hashlib.sha256(expected.encode()).digest(),
    )
