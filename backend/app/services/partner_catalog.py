"""
Catalogue initial des fournisseurs et partenaires.

Pour en ajouter un plus tard, l'écran ou POST /api/partners suffit :
aucune migration n'est nécessaire. Cette liste ne sert qu'à remplir
la table la première fois, et à documenter les plateformes déjà connues
de l'application (RFA, Pure Data, carte, contrat Élite).
"""
from __future__ import annotations

import re
import unicodedata
from typing import List, Tuple

# (clé, nom affiché, supplier | partner)
# DASIR et OTTOGO : carte mobile et contrat Groupe Élite, sans CA RFA branché.
BUILTIN_PARTIES: List[Tuple[str, str, str]] = [
    ("ACR", "ACR", "supplier"),
    ("DCA", "DCA", "supplier"),
    ("EXADIS", "EXADIS", "supplier"),
    ("ALLIANCE", "Alliance", "supplier"),
    ("DASIR", "DASIR", "supplier"),
    ("OTTOGO", "Ottogo", "supplier"),
    ("FUCHS", "Fuchs", "supplier"),
    ("TOTAL", "Total", "supplier"),
    ("NPS", "NPS", "supplier"),
    ("PERALINE", "Peraline", "supplier"),
    ("AUTOPUZZ", "Autopuzz", "supplier"),
]

# Clés dont Pure Data ou l'import RFA peuvent porter un chiffre.
FIGURE_PLATFORMS = {
    "ACR": "GLOBAL_ACR",
    "DCA": "GLOBAL_DCA",
    "EXADIS": "GLOBAL_EXADIS",
    "ALLIANCE": "GLOBAL_ALLIANCE",
}


def party_key(value: str) -> str:
    """« Alliance Automotive » → ALLIANCE_AUTOMOTIVE."""
    raw = unicodedata.normalize("NFKD", value or "")
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    raw = re.sub(r"[^A-Za-z0-9]+", "_", raw).strip("_").upper()
    return raw[:40]
