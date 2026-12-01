"""Garde-fous du script SQL Cergy et du PDF d'avenant."""
import re
from pathlib import Path

import fitz

from app.services.contract_pdf import SPECIAL_PDF_KEYS, SPECIAL_PDF_LABELS, special_pdf_path

SQL_DIR = Path(__file__).resolve().parents[2] / "sql" / "2026-12-01_cergy_delphi"
PDF_DIR = Path(__file__).resolve().parents[2] / "data" / "contract_pdfs"
COPY_NAME = "Adhérents 2026 – Cergy (M0041+M0306)"
COMBINED_TIERS = (
    '[{"min": 20000, "rate": 0.04}, {"min": 30000, "rate": 0.06}, '
    '{"min": 40000, "rate": 0.08}, {"min": 50000, "rate": 0.09}]'
)


def _strip_sql_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"--.*?$", "", text, flags=re.M)


def test_sql_scripts_do_not_delete_and_match_the_cergy_rule():
    names = {
        "00_precheck.sql": False,
        "01_apply.sql": True,
        "02_rollback.sql": True,
        "03_verify.sql": False,
    }
    for name, writes in names.items():
        raw = (SQL_DIR / name).read_text(encoding="utf-8")
        body = _strip_sql_comments(raw)
        assert not re.search(r"\b(DELETE|DROP|TRUNCATE)\b", body, flags=re.I), name
        if not writes:
            assert not re.search(r"\b(INSERT|UPDATE|ALTER)\b", body, flags=re.I), name
    apply = (SQL_DIR / "01_apply.sql").read_text(encoding="utf-8")
    rollback = (SQL_DIR / "02_rollback.sql").read_text(encoding="utf-8")
    assert COPY_NAME in apply
    assert "is_default" in apply
    assert "false" in apply
    assert COMBINED_TIERS in apply
    assert "TRI_ALLIANCE_DELPHI_FREINAGE_PSD" in apply
    assert "ALLIANCE – Delphi Freinage + PSD" in apply
    assert "M0306" in apply and "100" in apply
    assert "BEGIN;" in apply and "COMMIT;" in apply
    assert "is_active = false" in rollback
    assert "contract_id = 34" in rollback
    assert COPY_NAME in (SQL_DIR / "03_verify.sql").read_text(encoding="utf-8")


def test_cergy_pdfs_append_one_avenant_page():
    standard = fitz.open(PDF_DIR / "Remuneration_Adherents_2026.pdf")
    m0041 = special_pdf_path("M0041")
    m0306 = special_pdf_path("M0306")
    assert "M0041" in SPECIAL_PDF_KEYS and "M0306" in SPECIAL_PDF_KEYS
    assert m0041 is not None and m0306 is not None
    assert m0041.read_bytes() == m0306.read_bytes()
    assert SPECIAL_PDF_LABELS["M0041"] == COPY_NAME
    doc = fitz.open(m0041)
    assert doc.page_count == standard.page_count + 1
    assert doc[0].get_text() == standard[0].get_text()
    last = doc[-1].get_text()
    assert "Avenant Delphi" in last
    assert "M0041" in last and "M0306" in last
    assert "Freinage" in last and "PSD" in last
    assert "Il remplace les deux barèmes séparés" in last.replace("\n", " ")
    assert "du contrat Adhérents 2026" in last.replace("\n", " ")
    lowered = last.lower()
    for forbidden in ("autres adhérents", "autres adherents", "ce seul compte", "autres comptes"):
        assert forbidden not in lowered
    for rate in ("4", "6", "8", "9"):
        assert rate in last
