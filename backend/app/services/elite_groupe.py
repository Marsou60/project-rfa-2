"""
Contrat Groupe Élite 2026 — calcul isolé.

Le taux unique porte sur le CA consolidé des 6 plateformes
(DASIR, ALLIANCE, DCA, EXADIS, ACR, OTTOGO), dès le premier euro.
Ce module ne modifie pas GLOBAL_PLATFORMS ni calculate_rfa.
Aucun groupe n'est activé : le non-cumul (remplacement des RFA et
Bonus Union individuels) est décrit, pas appliqué.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from app.services.tier_engine import compute_tier

ELITE_CONTRACT_NAME = "Contrat Groupe Élite 2026 (Groupement)"
ELITE_YEAR = 2026
ELITE_PERIOD_START = "2026-01-01"
ELITE_PERIOD_END = "2026-12-31"
ELITE_SETTLEMENT_DUE = "2027-07-30"
ELITE_ACCESS_THRESHOLD = 500_000
ELITE_TRI_LOW = 30_000
ELITE_TRI_HIGH = 50_000

# Plateformes du contrat. Volontairement distinctes de GLOBAL_PLATFORMS
# (ACR, ALLIANCE, DCA, EXADIS) : DASIR et OTTOGO n'entrent pas dans
# le calcul des contrats existants, et aucun CA n'est branché ici.
ELITE_PLATFORMS: Tuple[str, ...] = (
    "DASIR",
    "ALLIANCE",
    "DCA",
    "EXADIS",
    "ACR",
    "OTTOGO",
)

ELITE_GROUP_TIERS: List[Dict[str, float]] = [
    {"min": 500_000, "rate": 0.05},
    {"min": 600_000, "rate": 0.06},
    {"min": 700_000, "rate": 0.07},
    {"min": 800_000, "rate": 0.08},
    {"min": 900_000, "rate": 0.09},
    {"min": 1_000_000, "rate": 0.10},
    {"min": 1_500_000, "rate": 0.11},
    {"min": 2_000_000, "rate": 0.12},
]

ELITE_ACTIVATION_REFUSED = (
    "Le Contrat Groupe Élite 2026 n'est affecté à aucun magasin. "
    "Il ne peut pas être défini par défaut, ni lié à une affectation ou une fusion."
)

# Note du PDF, page 5 : exemples de marques ACR « Catalogue », non éligibles.
# La liste du PDF est illustrative (elle se termine par « … »).
ACR_CATALOGUE_EXCLUDED: Tuple[Tuple[str, Optional[str]], ...] = (
    ("SKF", "Distribution"),
    ("PURFLUX", None),
    ("COOPERS FIAAM", None),
    ("GATES", None),
    ("INA", None),
    ("BOSCH", "Filtration"),
)

_LEVEL_RATES = {
    "PREMIUM": (0.025, 0.04),
    "STANDARD": (0.01, 0.025),
    "BASIQUE": (0.005, 0.01),
}


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFD", value or "")
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    return re.sub(r"\s+", " ", text).strip().upper()


def _slug(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", _fold(value)).strip("_")


def is_elite_groupe_contract(contract: Any) -> bool:
    """Vrai pour le contrat Élite et ses copies (« … (copie) »)."""
    if contract is None:
        return False
    folded = _fold(getattr(contract, "name", None) or "")
    if not folded:
        return False
    if folded == _fold(ELITE_CONTRACT_NAME):
        return True
    return folded.startswith("CONTRAT GROUPE ELITE")


class EliteTriRule:
    def __init__(
        self,
        platform: str,
        brand: str,
        family: str,
        level: str,
        *,
        wildcard_family: bool = False,
        family_aliases: Sequence[str] = (),
    ):
        if level not in _LEVEL_RATES:
            raise ValueError(f"Niveau tripartite inconnu: {level}")
        if platform not in ELITE_PLATFORMS:
            raise ValueError(f"Plateforme inconnue: {platform}")
        self.platform = platform
        self.brand = brand
        self.family = family
        self.level = level
        self.wildcard_family = wildcard_family
        self.family_aliases = tuple(family_aliases)
        low, high = _LEVEL_RATES[level]
        self.rate_low = low
        self.rate_high = high
        self.key = "ELITE_TRI_" + "_".join(
            part for part in (_slug(platform), _slug(brand), _slug(family)) if part
        )

    def tiers(self) -> List[Dict[str, float]]:
        return [
            {"min": ELITE_TRI_LOW, "rate": self.rate_low},
            {"min": ELITE_TRI_HIGH, "rate": self.rate_high},
        ]

    def label(self) -> str:
        return f"{self.platform} – {self.brand} {self.family} ({self.level.capitalize()})"


def _tri(
    platform: str,
    brand: str,
    family: str,
    level: str,
    **kwargs: Any,
) -> EliteTriRule:
    return EliteTriRule(platform, brand, family, level, **kwargs)


# 21 marques Alliance, libellés du PDF (page 4).
_ALLIANCE: Tuple[EliteTriRule, ...] = (
    _tri("ALLIANCE", "DELPHI", "Freinage VL", "PREMIUM"),
    _tri("ALLIANCE", "DELPHI", "PSD", "PREMIUM"),
    _tri("ALLIANCE", "BREMBO", "Freinage VL", "PREMIUM"),
    _tri("ALLIANCE", "SKF", "Distribution VL", "PREMIUM"),
    _tri("ALLIANCE", "PURFLUX", "Filtration VL", "PREMIUM"),
    _tri("ALLIANCE", "COOPERS FIAAM", "Filtration VL", "PREMIUM"),
    _tri("ALLIANCE", "GATES", "Distribution VL", "PREMIUM"),
    _tri("ALLIANCE", "FEBI", "PSD", "STANDARD"),
    _tri("ALLIANCE", "KYB", "Amortisseurs VL", "STANDARD"),
    _tri("ALLIANCE", "LUK", "Embrayage", "STANDARD"),
    _tri("ALLIANCE", "CEVAM", "MT / Transmissions", "STANDARD"),
    _tri("ALLIANCE", "INA", "Distribution VL", "STANDARD"),
    _tri("ALLIANCE", "MANN FILTER", "Filtration VL", "STANDARD"),
    _tri("ALLIANCE", "SNR", "Roulements", "STANDARD"),
    _tri("ALLIANCE", "VALEO", "Embrayage", "STANDARD"),
    _tri("ALLIANCE", "LTM", "Amortisseurs VL", "STANDARD"),
    _tri("ALLIANCE", "SASIC", "PSD", "STANDARD"),
    _tri("ALLIANCE", "BOSCH", "MT VL", "STANDARD"),
    _tri("ALLIANCE", "SKF", "Roulements", "BASIQUE"),
    _tri("ALLIANCE", "VALEO", "MT VL", "BASIQUE"),
    _tri("ALLIANCE", "MECA FILTER", "Filtration VL", "BASIQUE"),
)

# 16 marques Exadis, toutes Basique (page 5).
_EXADIS_BRANDS: Tuple[Tuple[str, str], ...] = (
    ("BREMBO", "Freinage VL"),
    ("FERODO", "Freinage VL"),
    ("TRW", "Freinage VL"),
    ("BLUE PRINT", "Freinage VL"),
    ("LPR", "Freinage VL"),
    ("PURFLUX", "Filtration VL"),
    ("WIX", "Filtration VL"),
    ("MANN", "Filtration VL"),
    ("GATES", "Distribution VL"),
    ("HEPU", "Distribution VL"),
    ("IPD", "Distribution VL"),
    ("SNR", "Distribution VL"),
    ("LUK", "Embrayage"),
    ("SACHS", "Embrayage"),
    ("NRF", "Thermique"),
    ("ELRING", "Étanchéité moteur"),
)

# 10 marques ACR, toutes Basique. Hors marques Catalogue (page 5).
_ACR_BRANDS: Tuple[Tuple[str, str], ...] = (
    ("BREMBO", "Freinage VL"),
    ("LUK", "Embrayage"),
    ("VALEO", "Embrayage"),
    ("BOSCH", "Freinage VL"),
    ("ABS", "Freinage VL"),
    ("CHAMPION", "Freinage VL"),
    ("FERODO", "Freinage VL"),
    ("TRW", "Freinage VL"),
    ("BLUPRINT", "Embrayage"),
    ("SACHS", "Embrayage"),
)

_DCA: Tuple[EliteTriRule, ...] = (
    _tri("DCA", "NK", "toutes familles", "STANDARD", wildcard_family=True),
    _tri("DCA", "SASIC", "PSD", "BASIQUE"),
    _tri(
        "DCA",
        "DAYCO",
        "Distrib. VL",
        "BASIQUE",
        family_aliases=("Distribution VL",),
    ),
)

ELITE_TRI_RULES: Tuple[EliteTriRule, ...] = (
    _ALLIANCE
    + tuple(_tri("EXADIS", brand, family, "BASIQUE") for brand, family in _EXADIS_BRANDS)
    + tuple(_tri("ACR", brand, family, "BASIQUE") for brand, family in _ACR_BRANDS)
    + _DCA
)

_TRI_BY_KEY = {rule.key: rule for rule in ELITE_TRI_RULES}
if len(_TRI_BY_KEY) != len(ELITE_TRI_RULES):
    raise RuntimeError("Clés tripartites du Contrat Groupe Élite en double")
_TRI_BY_EXACT: Dict[Tuple[str, str, str], EliteTriRule] = {}
_TRI_WILDCARDS: Dict[Tuple[str, str], EliteTriRule] = {}
for _rule in ELITE_TRI_RULES:
    _platform = _slug(_rule.platform)
    _brand = _slug(_rule.brand)
    if _rule.wildcard_family:
        _TRI_WILDCARDS[(_platform, _brand)] = _rule
    else:
        for _family in (_rule.family, *_rule.family_aliases):
            _TRI_BY_EXACT[(_platform, _brand, _slug(_family))] = _rule


def find_tri_rule(platform: str, brand: str, family: str = "") -> Optional[EliteTriRule]:
    platform_key = _slug(platform)
    brand_key = _slug(brand)
    family_key = _slug(family)
    exact = _TRI_BY_EXACT.get((platform_key, brand_key, family_key))
    if exact is not None:
        return exact
    return _TRI_WILDCARDS.get((platform_key, brand_key))


def catalogue_exclusion(platform: str, brand: str, family: str = "") -> bool:
    if _slug(platform) != "ACR":
        return False
    brand_key = _slug(brand)
    family_key = _slug(family)
    for excluded_brand, excluded_family in ACR_CATALOGUE_EXCLUDED:
        if _slug(excluded_brand) != brand_key:
            continue
        if excluded_family is None:
            return True
        hint = _slug(excluded_family)
        if hint and (hint == family_key or hint in family_key):
            return True
    return False


def seed_contract_rules() -> List[Dict[str, Any]]:
    """Règles à insérer dans contractrule. Clés préfixées ELITE_ : calculate_rfa les ignore."""
    rows: List[Dict[str, Any]] = [
        {
            "key": "ELITE_CONSOLIDATED",
            "scope": "GLOBAL",
            "label": "CA consolidé — 6 plateformes (DASIR, ALLIANCE, DCA, EXADIS, ACR, OTTOGO)",
            "tiers_rfa": [dict(tier) for tier in ELITE_GROUP_TIERS],
            "tiers_bonus": [],
            "tiers": None,
        }
    ]
    for rule in ELITE_TRI_RULES:
        rows.append(
            {
                "key": rule.key,
                "scope": "TRI",
                "label": rule.label(),
                "tiers_rfa": None,
                "tiers_bonus": None,
                "tiers": rule.tiers(),
            }
        )
    return rows


def _next_tier(ca: float) -> Optional[Dict[str, float]]:
    upcoming = [tier for tier in ELITE_GROUP_TIERS if tier["min"] > ca]
    if not upcoming:
        return None
    nxt = upcoming[0]
    return {
        "min": nxt["min"],
        "rate": nxt["rate"],
        "missing_ca": round(nxt["min"] - ca, 2),
    }


def _member_platforms(raw: Mapping[str, Any]) -> Dict[str, float]:
    provided = raw.get("ca_by_platform") or {}
    if not isinstance(provided, Mapping):
        raise ValueError("ca_by_platform doit être un objet plateforme → montant")
    unknown = sorted(set(provided) - set(ELITE_PLATFORMS))
    if unknown:
        raise ValueError(f"Plateforme hors Contrat Groupe Élite : {', '.join(unknown)}")
    out: Dict[str, float] = {}
    for platform in ELITE_PLATFORMS:
        amount = float(provided.get(platform) or 0)
        if amount < 0:
            raise ValueError(f"CA négatif sur {platform}")
        out[platform] = amount
    return out


def elite_tripartite_line(
    platform: str,
    brand: str,
    family: str,
    ca: float,
) -> Dict[str, Any]:
    """
    Remise tripartite d'une marque sur une plateforme.
    Le taux s'applique à 100 % du CA marque dès le seuil (30 k€ puis 50 k€).
    N'applique pas le seuil d'accès groupe de 500 k€ : voir calculate_elite_groupe.
    """
    amount = float(ca or 0)
    if amount < 0:
        raise ValueError("CA tripartite négatif")
    rule = find_tri_rule(platform, brand, family)
    if rule is None:
        reason = "catalogue" if catalogue_exclusion(platform, brand, family) else "not_eligible"
        return {
            "platform": _slug(platform),
            "brand": brand,
            "family": family,
            "ca": amount,
            "eligible": False,
            "reason": reason,
            "level": None,
            "key": None,
            "selected_min": None,
            "rate": 0.0,
            "triggered": False,
            "value": 0.0,
        }
    tier = compute_tier(amount, rule.tiers())
    return {
        "platform": rule.platform,
        "brand": rule.brand,
        "family": rule.family if not rule.wildcard_family else (family or rule.family),
        "ca": amount,
        "eligible": True,
        "reason": None,
        "level": rule.level,
        "key": rule.key,
        "selected_min": tier["selected_min"],
        "rate": tier["rate"],
        "triggered": tier["triggered"],
        "value": tier["value"],
    }


def _prorata(amount: float, members: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    base = round(sum(member["ca"] for member in members), 2)
    shares: List[Dict[str, Any]] = []
    if amount <= 0 or base <= 0 or not members:
        for member in members:
            shares.append({**member, "ratio": 0.0, "share": 0.0})
        return shares
    allocated = 0.0
    for index, member in enumerate(members):
        ratio = member["ca"] / base
        if index == len(members) - 1:
            share = round(amount - allocated, 2)
        else:
            share = round(amount * ratio, 2)
            allocated = round(allocated + share, 2)
        shares.append({**member, "ratio": ratio, "share": share})
    return shares


def calculate_elite_groupe(
    members: Optional[Iterable[Mapping[str, Any]]] = None,
    tripartites: Optional[Iterable[Mapping[str, Any]]] = None,
    *,
    activate_replacement: bool = False,
) -> Dict[str, Any]:
    """
    Palier, montant, CA manquant, tripartites et répartition au prorata.

    activate_replacement reste False tant qu'aucun membre réel n'est rattaché.
    Même avec des magasins de simulation, le remplacement des contrats
    individuels n'est pas actif si l'argument n'est pas passé à True.
    """
    member_rows: List[Dict[str, Any]] = []
    by_platform = {platform: 0.0 for platform in ELITE_PLATFORMS}
    for raw in members or []:
        ca_map = _member_platforms(raw)
        total = round(sum(ca_map.values()), 2)
        for platform, value in ca_map.items():
            by_platform[platform] = round(by_platform[platform] + value, 2)
        member_rows.append(
            {
                "label": (raw.get("label") or raw.get("raison_sociale") or "Magasin").strip(),
                "code_union": (raw.get("code_union") or None),
                "is_head": bool(raw.get("is_head")),
                "ca_by_platform": ca_map,
                "ca": total,
            }
        )
    consolidated = round(sum(by_platform.values()), 2)
    tier = compute_tier(consolidated, ELITE_GROUP_TIERS)
    access_open = consolidated >= ELITE_ACCESS_THRESHOLD
    group_amount = tier["value"] if access_open else 0.0
    next_tier = _next_tier(consolidated)

    tri_rows: List[Dict[str, Any]] = []
    for raw in tripartites or []:
        line = elite_tripartite_line(
            str(raw.get("platform") or ""),
            str(raw.get("brand") or ""),
            str(raw.get("family") or ""),
            float(raw.get("ca") or 0),
        )
        payable = bool(access_open and line["eligible"] and line["triggered"])
        line["payable"] = payable
        line["payable_value"] = line["value"] if payable else 0.0
        line["blocked_by_access"] = bool(
            (not access_open) and line["eligible"] and line["triggered"]
        )
        tri_rows.append(line)
    tripartite_total = round(sum(line["payable_value"] for line in tri_rows), 2)
    settlement = round(group_amount + tripartite_total, 2)
    replacement_active = bool(activate_replacement and member_rows and access_open)
    heads = [member for member in member_rows if member["is_head"]]
    return {
        "year": ELITE_YEAR,
        "period_start": ELITE_PERIOD_START,
        "period_end": ELITE_PERIOD_END,
        "settlement_due": ELITE_SETTLEMENT_DUE,
        "platforms": list(ELITE_PLATFORMS),
        "ca_by_platform": by_platform,
        "consolidated_ca": consolidated,
        "access_threshold": ELITE_ACCESS_THRESHOLD,
        "access_open": access_open,
        "selected_min": tier["selected_min"] if access_open else None,
        "rate": tier["rate"] if access_open else 0.0,
        "group_amount": group_amount,
        "next_tier": next_tier,
        "tripartites": tri_rows,
        "tripartite_total": tripartite_total,
        "settlement_amount": settlement,
        "payee": "tete_de_groupe",
        "head": heads[0]["label"] if len(heads) == 1 else None,
        "distribution": _prorata(settlement, member_rows),
        "non_cumul": {
            "replaces": ["RFA individuelle", "Bonus Union individuel"],
            "tripartites_cumulables": True,
            "modeled": True,
            "active": replacement_active,
        },
        "individual_contracts_unchanged": not replacement_active,
    }


def _flat_member(label: str, ca: float) -> Dict[str, Any]:
    return {
        "label": label,
        "ca_by_platform": {"ALLIANCE": ca},
    }


# Exemple chiffré page 2 du PDF (4 magasins, 1 240 000 €, hors tripartites).
PDF_FOUR_STORES: Tuple[Dict[str, Any], ...] = (
    {
        "label": "Magasin A",
        "ca_by_platform": {
            "DASIR": 40_000,
            "ALLIANCE": 180_000,
            "DCA": 25_000,
            "EXADIS": 60_000,
            "ACR": 95_000,
            "OTTOGO": 20_000,
        },
    },
    {
        "label": "Magasin B",
        "ca_by_platform": {
            "ALLIANCE": 120_000,
            "DCA": 45_000,
            "EXADIS": 30_000,
            "ACR": 110_000,
            "OTTOGO": 15_000,
        },
    },
    {
        "label": "Magasin C",
        "ca_by_platform": {
            "DASIR": 15_000,
            "ALLIANCE": 90_000,
            "DCA": 10_000,
            "EXADIS": 85_000,
            "ACR": 70_000,
            "OTTOGO": 10_000,
        },
    },
    {
        "label": "Magasin D",
        "ca_by_platform": {
            "DASIR": 20_000,
            "ALLIANCE": 60_000,
            "DCA": 30_000,
            "EXADIS": 40_000,
            "ACR": 50_000,
            "OTTOGO": 20_000,
        },
    },
)


def pdf_simulations() -> List[Dict[str, Any]]:
    """Les trois simulations de la page 3, hors tripartites."""
    cases = (
        ("3 magasins", 650_000.0, 600_000.0, 0.06, 39_000.0),
        ("4 magasins", 1_240_000.0, 1_000_000.0, 0.10, 124_000.0),
        ("7 magasins", 2_300_000.0, 2_000_000.0, 0.12, 276_000.0),
    )
    out = []
    for label, ca, selected, rate, amount in cases:
        result = calculate_elite_groupe([_flat_member(label, ca)])
        out.append(
            {
                "label": label,
                "consolidated_ca": ca,
                "selected_min": selected,
                "rate": rate,
                "group_amount": amount,
                "result": result,
            }
        )
    return out


def elite_contract_payload() -> Dict[str, Any]:
    counts: Dict[str, int] = {platform: 0 for platform in ELITE_PLATFORMS}
    tripartites = []
    for rule in ELITE_TRI_RULES:
        counts[rule.platform] += 1
        tripartites.append(
            {
                "key": rule.key,
                "platform": rule.platform,
                "brand": rule.brand,
                "family": rule.family,
                "level": rule.level,
                "wildcard_family": rule.wildcard_family,
                "rate_30k": rule.rate_low,
                "rate_50k": rule.rate_high,
            }
        )
    four = calculate_elite_groupe(PDF_FOUR_STORES)
    luk = elite_tripartite_line("EXADIS", "LUK", "Embrayage", 53_000)
    return {
        "name": ELITE_CONTRACT_NAME,
        "description": (
            "Contrat Groupe Élite 2026, aucun groupe rattaché. "
            "CA consolidé du 01/01 au 31/12/2026 sur DASIR, ALLIANCE, DCA, "
            "EXADIS, ACR et OTTOGO. Seuil d'accès 500 000 € HT, taux unique "
            "dès le premier euro. Remplace RFA et Bonus Union des membres "
            "(non activé). Tripartites cumulables. Avoir unique à la tête de "
            "groupe au plus tard le 30/07/2027, au prorata du CA. "
            "Ne pas définir par défaut et ne pas affecter."
        ),
        "year": ELITE_YEAR,
        "period_start": ELITE_PERIOD_START,
        "period_end": ELITE_PERIOD_END,
        "settlement_due": ELITE_SETTLEMENT_DUE,
        "settlement": (
            "Avoir commercial unique émis à la tête de groupe, au plus tard "
            "le 30/07/2027, réparti entre les magasins au prorata de leur CA."
        ),
        "platforms": [
            {"code": platform, "ca_connected": False, "ca_ht": 0}
            for platform in ELITE_PLATFORMS
        ],
        "access_threshold": ELITE_ACCESS_THRESHOLD,
        "rate_on_full_ca": True,
        "tiers": [
            {
                "min": tier["min"],
                "rate": tier["rate"],
                "amount_at_threshold": round(tier["min"] * tier["rate"], 2),
            }
            for tier in ELITE_GROUP_TIERS
        ],
        "non_cumul": {
            "replaces": ["RFA individuelle", "Bonus Union individuel"],
            "tripartites_cumulables": True,
            "modeled": True,
            "active": False,
        },
        "tripartite_counts": counts,
        "tripartites": tripartites,
        "acr_catalogue_excluded": [
            {"brand": brand, "family": family} for brand, family in ACR_CATALOGUE_EXCLUDED
        ],
        "simulations": [
            {
                "label": item["label"],
                "consolidated_ca": item["consolidated_ca"],
                "selected_min": item["selected_min"],
                "rate": item["rate"],
                "group_amount": item["group_amount"],
                "next_tier": item["result"]["next_tier"],
            }
            for item in pdf_simulations()
        ],
        "luk_exadis_example": luk,
        "four_stores_example": {
            "consolidated_ca": four["consolidated_ca"],
            "ca_by_platform": four["ca_by_platform"],
            "rate": four["rate"],
            "group_amount": four["group_amount"],
            "distribution": [
                {"label": row["label"], "ca": row["ca"], "share": row["share"]}
                for row in four["distribution"]
            ],
        },
        "rule_count": len(seed_contract_rules()),
        "global_rule_key": "ELITE_CONSOLIDATED",
    }
