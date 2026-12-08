"""Lecture seule du Contrat Groupe Élite. N'écrit aucune ligne."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlmodel import Session, select

from app.models import Contract, ContractAssignment
from app.services.elite_groupe import (
    ELITE_CONTRACT_NAME,
    calculate_elite_groupe,
    elite_contract_payload,
)


def _tables_ready(session: Session) -> bool:
    try:
        for table in (
            "elite_groupe",
            "elite_groupe_member",
            "elite_platform",
            "elite_platform_ca",
        ):
            session.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))
        return True
    except Exception:
        session.rollback()
        return False


def _load_groupes(session: Session) -> List[Dict[str, Any]]:
    groups = session.execute(
        text(
            """
            SELECT id, name, year, head_code_union, head_raison_sociale,
                   contract_name, period_start, period_end, settlement_due,
                   replaces_individual_rfa, activated
            FROM elite_groupe
            ORDER BY year, name
            """
        )
    ).mappings().all()
    out: List[Dict[str, Any]] = []
    for group in groups:
        members = session.execute(
            text(
                """
                SELECT id, code_union, raison_sociale, ville, siret, is_head, sort_order
                FROM elite_groupe_member
                WHERE groupe_id = :groupe_id
                ORDER BY sort_order, id
                """
            ),
            {"groupe_id": group["id"]},
        ).mappings().all()
        member_payloads = []
        for member in members:
            ca_rows = session.execute(
                text(
                    """
                    SELECT platform, ca_ht
                    FROM elite_platform_ca
                    WHERE member_id = :member_id
                    ORDER BY platform
                    """
                ),
                {"member_id": member["id"]},
            ).mappings().all()
            ca_by_platform = {row["platform"]: float(row["ca_ht"] or 0) for row in ca_rows}
            member_payloads.append(
                {
                    "id": member["id"],
                    "code_union": member["code_union"],
                    "label": member["raison_sociale"] or member["code_union"] or "Magasin",
                    "ville": member["ville"],
                    "siret": member["siret"],
                    "is_head": bool(member["is_head"]),
                    "ca_by_platform": ca_by_platform,
                }
            )
        calculation = None
        if member_payloads:
            # Jamais d'activation ici : un groupe présent resterait inerte
            # pour les contrats individuels tant que ce n'est pas une décision explicite.
            calculation = calculate_elite_groupe(member_payloads, activate_replacement=False)
        out.append(
            {
                "id": group["id"],
                "name": group["name"],
                "year": group["year"],
                "head_code_union": group["head_code_union"],
                "head_raison_sociale": group["head_raison_sociale"],
                "contract_name": group["contract_name"],
                "period_start": str(group["period_start"]),
                "period_end": str(group["period_end"]),
                "settlement_due": str(group["settlement_due"]),
                "replaces_individual_rfa": bool(group["replaces_individual_rfa"]),
                "activated": bool(group["activated"]),
                "members": member_payloads,
                "calculation": calculation,
            }
        )
    return out


def build_overview(session: Optional[Session]) -> Dict[str, Any]:
    payload = elite_contract_payload()
    payload["persisted"] = False
    payload["persisted_contract_id"] = None
    payload["assignment_count"] = 0
    payload["schema_ready"] = False
    payload["groupes"] = []
    payload["groupes_message"] = "Aucun groupe rattaché"
    payload["individual_contracts_unchanged"] = True
    if session is None:
        return payload

    try:
        contract = session.exec(
            select(Contract).where(Contract.name == ELITE_CONTRACT_NAME)
        ).first()
    except Exception:
        session.rollback()
        contract = None
    if contract is not None:
        payload["persisted"] = True
        payload["persisted_contract_id"] = contract.id
        try:
            assignments = session.exec(
                select(ContractAssignment).where(ContractAssignment.contract_id == contract.id)
            ).all()
            payload["assignment_count"] = len(assignments)
        except Exception:
            session.rollback()
            payload["assignment_count"] = 0

    if _tables_ready(session):
        try:
            payload["schema_ready"] = True
            payload["groupes"] = _load_groupes(session)
        except Exception:
            session.rollback()
            payload["schema_ready"] = False
            payload["groupes"] = []

    if not payload["groupes"]:
        payload["groupes_message"] = "Aucun groupe rattaché"
    payload["individual_contracts_unchanged"] = (
        payload["assignment_count"] == 0 and not payload["groupes"]
    )
    payload["non_cumul"]["active"] = False
    return payload
