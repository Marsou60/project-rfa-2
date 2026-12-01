"""
Construit special/M0041.pdf et special/M0306.pdf.

Chaque fichier = Remuneration_Adherents_2026.pdf suivi d'une page
« Avenant Delphi » (Chrome headless, puis assemblage PyMuPDF).

Les deux codes reçoivent le même PDF : la fiche sert le fichier du code,
pas celui de la fusion.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = ROOT / "data" / "contract_pdfs"
STANDARD = PDF_DIR / "Remuneration_Adherents_2026.pdf"
SPECIAL = PDF_DIR / "special"
TARGETS = ("M0041.pdf", "M0306.pdf")

AVENANT_HTML = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8" />
<title>Avenant Delphi — Cergy</title>
<style>
  @page { size: A4; margin: 16mm 16mm 18mm 16mm; }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; }
  body {
    font-family: "Liberation Sans", "Nimbus Sans", Arial, sans-serif;
    color: #1c2430;
    font-size: 11.5pt;
    line-height: 1.4;
  }
  header {
    border-bottom: 3px solid #0b3a66;
    padding-bottom: 10px;
    margin-bottom: 16px;
  }
  .eyebrow {
    color: #0b3a66;
    font-size: 10pt;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    font-weight: 700;
    margin: 0 0 4px 0;
  }
  h1 {
    font-size: 22pt;
    line-height: 1.15;
    margin: 0;
    color: #0b3a66;
  }
  .subtitle { margin: 6px 0 0 0; font-size: 12pt; }
  h2 {
    font-size: 13pt;
    color: #0b3a66;
    margin: 18px 0 6px 0;
  }
  p { margin: 0 0 8px 0; }
  table {
    width: 100%;
    border-collapse: collapse;
    margin-top: 8px;
  }
  th, td {
    border: 1px solid #c5ced8;
    padding: 7px 10px;
    text-align: left;
  }
  th {
    background: #0b3a66;
    color: white;
    font-weight: 700;
  }
  td.num, th.num { text-align: right; }
  tr.zero td { color: #5c6b7a; }
  .note {
    background: #f4f7fb;
    border-left: 4px solid #0b3a66;
    padding: 8px 12px;
    margin-top: 12px;
  }
  footer {
    margin-top: 22px;
    font-size: 9.5pt;
    color: #5c6b7a;
    border-top: 1px solid #d5dde6;
    padding-top: 8px;
  }
</style>
</head>
<body>
  <header>
    <p class="eyebrow">Contrat Adhérents 2026 — annexe</p>
    <h1>Avenant Delphi</h1>
    <p class="subtitle">Centrale Pièce Auto Cergy — codes Union M0041 et M0306</p>
  </header>

  <p>
    Cet avenant concerne uniquement le compte fusionné
    <strong>Centrale Pièce Auto Cergy</strong> (Kbis, codes M0041 et M0306),
    pour <strong>toute l'année fiscale 2026</strong>.
    Il s'ajoute au contrat de rémunération Adhérents 2026, reproduit dans les pages précédentes.
  </p>
  <p>
    Il remplace les deux barèmes séparés
    <strong>Delphi Freinage</strong> et <strong>Delphi PSD</strong>
    du contrat Adhérents 2026.
  </p>

  <h2>Assiette</h2>
  <p>
    Le chiffre d'affaires Alliance <strong>Delphi Freinage</strong> et le chiffre d'affaires
    Alliance <strong>Delphi PSD</strong> sont <strong>additionnés</strong>
    (freinage + PSD fusionné). Un seul barème s'applique à cette somme.
    Le taux atteint s'applique à la <strong>totalité</strong> du CA combiné,
    et non tranche par tranche.
  </p>

  <h2>Barème</h2>
  <table>
    <thead>
      <tr>
        <th>CA annuel combiné Delphi Freinage + PSD</th>
        <th class="num">Taux</th>
      </tr>
    </thead>
    <tbody>
      <tr class="zero"><td>Moins de 20&nbsp;000&nbsp;€</td><td class="num">0&nbsp;%</td></tr>
      <tr><td>À partir de 20&nbsp;000&nbsp;€</td><td class="num">4&nbsp;%</td></tr>
      <tr><td>À partir de 30&nbsp;000&nbsp;€</td><td class="num">6&nbsp;%</td></tr>
      <tr><td>À partir de 40&nbsp;000&nbsp;€</td><td class="num">8&nbsp;%</td></tr>
      <tr><td>À partir de 50&nbsp;000&nbsp;€</td><td class="num">9&nbsp;%</td></tr>
    </tbody>
  </table>
  <div class="note">
    Exemple : 45&nbsp;000&nbsp;€ combinés atteignent le palier 8&nbsp;%,
    donc 8&nbsp;% × 45&nbsp;000&nbsp;€. En dessous de 20&nbsp;000&nbsp;€, aucune
    rémunération Delphi au titre de cet avenant.
  </div>

  <h2>Ce qui ne change pas</h2>
  <p>
    Les niveaux Classique, Silver et Gold, les rémunérations par plateforme
    et les autres tripartites restent ceux du contrat Adhérents 2026.
    Les tripartites demeurent réservées aux niveaux Silver et Gold.
  </p>

  <footer>
    Avenant Delphi — Adhérents 2026 – Cergy (M0041+M0306).
    Document joint au contrat standard 2026. Les pages précédentes restent applicables,
    sous réserve de ce seul barème Delphi.
  </footer>
</body>
</html>
"""


def _chrome_pdf(html_path: Path, pdf_path: Path) -> None:
    chrome = shutil.which("google-chrome") or shutil.which("google-chrome-stable")
    if not chrome:
        raise SystemExit("Chrome introuvable pour rendre l'avenant.")
    cmd = [
        chrome,
        "--headless",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path}",
        html_path.as_uri(),
    ]
    # Chrome écrit le PDF puis reste parfois accroché au bus D-Bus absent.
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=25)
    except subprocess.TimeoutExpired:
        if not pdf_path.is_file():
            raise
    if not pdf_path.is_file() or pdf_path.stat().st_size < 1000:
        raise SystemExit(f"PDF avenant vide : {pdf_path}")


def build() -> Path:
    if not STANDARD.is_file():
        raise SystemExit(f"PDF standard introuvable : {STANDARD}")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        html_path = tmp_path / "avenant.html"
        avenant_pdf = tmp_path / "avenant.pdf"
        html_path.write_text(AVENANT_HTML, encoding="utf-8")
        _chrome_pdf(html_path, avenant_pdf)

        avenant = fitz.open(avenant_pdf)
        if avenant.page_count != 1:
            raise SystemExit(f"L'avenant doit tenir sur une page, pas {avenant.page_count}.")
        text = avenant[0].get_text()
        for needle in ("Avenant Delphi", "M0041", "M0306", "4", "9"):
            if needle not in text:
                raise SystemExit(f"Texte manquant sur l'avenant : {needle}")
        if "du contrat Adhérents 2026" not in text:
            raise SystemExit("La phrase de remplacement Delphi est absente de l'avenant.")
        lowered = text.lower()
        for forbidden in ("autres adhérents", "autres adherents", "ce seul compte", "autres comptes"):
            if forbidden in lowered:
                raise SystemExit(f"Mention interdite sur l'avenant : {forbidden}")

        merged = fitz.open(STANDARD)
        base_pages = merged.page_count
        merged.insert_pdf(avenant)
        if merged.page_count != base_pages + 1:
            raise SystemExit("L'assemblage n'a pas ajouté exactement une page.")
        out = tmp_path / "cergy.pdf"
        merged.save(out)
        data = out.read_bytes()

    SPECIAL.mkdir(parents=True, exist_ok=True)
    written = []
    for name in TARGETS:
        dest = SPECIAL / name
        dest.write_bytes(data)
        written.append(dest)
    return written[0]


if __name__ == "__main__":
    path = build()
    print(path)
