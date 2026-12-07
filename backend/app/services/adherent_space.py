"""
Espace adhérent « Mon Union » : fiche magasin et référent commercial.

Le référent vient de `nathalie_adherents.agent_union`, ses coordonnées de
`salon.profiles` (cartes de visite de l'équipe). Lecture seule.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import text

from app.database import engine, lease_connection
from app.services import nathalie_adherents
from app.services.commercial_scope import canonical_commercial_label

SECRETARIAT_EMAIL = "martial@groupementunion.pro"

# Agents dont les coordonnées ne sont jamais montrées aux adhérents :
# l'adhérent est renvoyé vers le secrétariat.
HIDDEN_AGENTS = {"EMERIC", "EMERICMAMOURI", "MOURAD", "MOURADHAIZ"}

FICHE_FIELDS = (
    "code_union",
    "nom_client",
    "raison_sociale",
    "groupe",
    "adresse",
    "code_postal",
    "ville",
    "telephone",
    "mail",
    "siret",
    "contact_magasin",
    "contact_responsable_pdv",
    "telephone_responsable",
)


def _key(value: Any) -> str:
    s = unicodedata.normalize("NFKD", str(value or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def _digits(phone: Any) -> str:
    d = re.sub(r"\D", "", str(phone or ""))
    if d.startswith("33") and len(d) == 11:
        d = "0" + d[2:]
    return d


def _fmt_phone(phone: Any) -> Optional[str]:
    d = _digits(phone)
    if len(d) != 10:
        return str(phone).strip() or None
    return " ".join(d[i:i + 2] for i in range(0, 10, 2))


def _profile_keys(p: Dict[str, Any]) -> List[str]:
    first = p.get("first_name") or ""
    last = p.get("last_name") or ""
    full = p.get("full_name") or ""
    parts = full.split()
    if not first and parts:
        first = parts[0]
    if not last and len(parts) > 1:
        last = " ".join(parts[1:])
    email = (p.get("public_email") or p.get("email") or "").split("@")[0]
    # Positions fixes, du plus précis au plus large : une clé vide reste ''.
    return [_key(x) for x in (full, f"{first} {last}", f"{last} {first}", email, first)]


def shared_numbers(profiles: Iterable[Dict[str, Any]]) -> set:
    """Numéros présents sur plusieurs cartes : standard ou valeur par défaut, pas un contact personnel."""
    counts: Counter = Counter()
    for p in profiles:
        for d in {_digits(p.get("phone")), _digits(p.get("mobile"))}:
            if d:
                counts[d] += 1
    return {d for d, n in counts.items() if n > 1}


def personal_phone(profile: Dict[str, Any], shared: set) -> Optional[str]:
    for raw in (profile.get("mobile"), profile.get("phone")):
        d = _digits(raw)
        if d and d not in shared:
            return _fmt_phone(raw)
    return None


def match_profile(agent: str, profiles: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Carte de visite correspondant au libellé agent ; None si absente ou ambiguë."""
    wanted = _key(canonical_commercial_label(agent) or agent)
    if not wanted:
        return None
    keyed = [(p, _profile_keys(p)) for p in profiles]
    for rank in range(5):
        hits = [p for p, keys in keyed if keys[rank] == wanted]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            return None
    return None


def build_referent(agent: Optional[str], profiles: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    label = canonical_commercial_label(agent) if agent else None
    if not label or _key(label) in HIDDEN_AGENTS:
        return None
    active = [p for p in profiles if p.get("active") is not False]
    profile = match_profile(label, active)
    if not profile:
        return None
    email = (profile.get("public_email") or profile.get("email") or "").strip().lower() or None
    phone = personal_phone(profile, shared_numbers(active))
    if not email and not phone:
        return None
    full = " ".join(w[:1].upper() + w[1:] for w in (profile.get("full_name") or label).split())
    first = (profile.get("first_name") or "").strip() or full.split()[0]
    return {
        "prenom": first[:1].upper() + first[1:],
        "nom_complet": full,
        "poste": (profile.get("job_title") or "").strip() or None,
        "email": email,
        "telephone": phone,
    }


def _load_profiles() -> List[Dict[str, Any]]:
    if engine.dialect.name != "postgresql":
        return []
    sql = (
        "SELECT first_name, last_name, full_name, job_title, email, public_email, "
        "phone, mobile, active FROM salon.profiles"
    )
    try:
        with lease_connection(engine) as conn:
            return [dict(r) for r in conn.execute(text(sql)).mappings().all()]
    except Exception:
        return []


def _members_of_groupe(groupe: str) -> List[Dict[str, Any]]:
    wanted = _key(groupe)
    return [c for c in nathalie_adherents.list_clients() if _key(c.get("groupe")) == wanted]


def _fiche(client: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: (client.get(k) or None) for k in FICHE_FIELDS}
    out["telephone"] = _fmt_phone(out["telephone"]) if out["telephone"] else None
    out["telephone_responsable"] = (
        _fmt_phone(out["telephone_responsable"]) if out["telephone_responsable"] else None
    )
    return out


def mon_union(code_union: Optional[str], groupe: Optional[str]) -> Dict[str, Any]:
    if code_union:
        client = nathalie_adherents.get_by_code(code_union)
        members = [client] if client else []
    elif groupe:
        members = [c for c in _members_of_groupe(groupe) if not c.get("is_closed")]
    else:
        members = []

    agents = Counter(
        canonical_commercial_label(c.get("agent_union"))
        for c in members
        if (c.get("agent_union") or "").strip()
    )
    agent = agents.most_common(1)[0][0] if agents else None
    referent = build_referent(agent, _load_profiles()) if agent else None

    return {
        "referent": referent,
        "secretariat": {"email": SECRETARIAT_EMAIL},
        "fiche": _fiche(members[0]) if code_union and members else None,
        "magasins": [
            {"code_union": c.get("code_union"), "nom_client": c.get("nom_client"), "ville": c.get("ville")}
            for c in members
        ] if not code_union else [],
    }
