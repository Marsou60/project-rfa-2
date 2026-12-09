"""
Routes API FastAPI.
"""
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, UploadFile, File, HTTPException, Query, Depends, Header, Form, Body, Request
from fastapi.responses import JSONResponse, Response, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, select
from datetime import datetime, timezone
import tempfile
import os
import re
import json
import uuid
import base64
from app.services.excel_import import load_excel
from app.services.compute import (
    get_clients_summary, 
    get_client_detail, 
    get_group_detail,
    get_entity_detail_with_rfa,
    get_entity_rfa_grand_total,
    compute_aggregations,
    get_global_recap_rfa,
    build_client_rfa_export_rows
)
from app.services.contract_resolver import resolve_contract
from app.services.rfa_calculator import calculate_rfa
from app.services.pdf_export import generate_pdf_report
from app.services.rfa_drive_export import export_all_entity_pdfs_to_drive
from app.storage import (
    create_import,
    get_import,
    list_imports,
    set_live_import,
    get_live_import,
    LIVE_IMPORT_ID,
    create_pure_data_import,
    get_pure_data_import,
)
from app.schemas import (
    UploadResponse,
    SyncFromSheetsRequest,
    ClientSummary,
    ClientDetail,
    GroupDetail,
    EntitySummary,
    EntityDetailWithRfa,
    RecapGlobalRfa,
    AdCreate,
    AdUpdate,
    AdResponse,
    LoginRequest,
    LoginResponse,
    EntityPdfExportBody,
    BulkPdfDriveExportBody,
    CotisationSettingBody,
    BonusSettingBody,
    UserCreate,
    UserUpdate,
    UserResponse,
    LoginActivityResponse,
)
from app.database import get_session, hash_password, verify_password, UPLOADS_DIR, AVATARS_DIR, LOGOS_DIR, SUPPLIER_LOGOS_DIR, OPENING_DIR
from app.models import Contract, ContractRule, ContractAssignment, ContractOverride, RuleScope, TargetType, OverrideTierType, Ad, User, UserRole, AppSettings, SupplierLogo, CotisationSetting, BonusSetting
from app.services import nathalie_service, impayes_service
from app.services.login_events import list_login_activity, record_login_event
from app.threadpool_route import ThreadpoolAPIRoute

router = APIRouter(route_class=ThreadpoolAPIRoute)


@router.post("/upload", response_model=UploadResponse)
async def upload_excel(file: UploadFile = File(...)):
    """Upload et import d'un fichier Excel."""
    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(status_code=400, detail="Le fichier doit être un .xlsx ou .xls")
    
    tmp_path = None
    try:
        # Sauvegarder temporairement
        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name
        
        # Importer
        data, raw_columns, column_mapping = load_excel(tmp_path)
        
        # Vérifier qu'on a des données
        if not data:
            raise HTTPException(
                status_code=400,
                detail="Aucune donnée valide trouvée dans le fichier. Vérifiez que les colonnes 'Code Union' et 'Groupe Client' sont présentes et remplies."
            )
        
        # Créer l'import
        import_id = create_import(raw_columns, column_mapping, data)
        
        # Calculer les agrégations
        import_data = get_import(import_id)
        if import_data:
            try:
                compute_aggregations(import_data)
            except Exception as agg_error:
                import traceback
                print(f"Erreur lors de l'agrégation: {agg_error}")
                print(traceback.format_exc())
                raise HTTPException(
                    status_code=500,
                    detail=f"Erreur lors de l'agrégation des données: {str(agg_error)}"
                )
        
        return UploadResponse(
            import_id=import_id,
            meta={
                "filename": file.filename,
                "nb_lignes": len(data),
            },
            nb_lignes=len(data),
            colonnes_brutes=raw_columns,
            colonnes_reconnues=column_mapping,
        )
    except Exception as e:
        import traceback
        error_detail = str(e)
        traceback_str = traceback.format_exc()
        print(f"Erreur lors de l'upload: {error_detail}")
        print(traceback_str)
        raise HTTPException(
            status_code=500,
            detail=f"Erreur lors du traitement du fichier: {error_detail}"
        )
    finally:
        # Nettoyer
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


@router.post("/sync-from-sheets", response_model=UploadResponse)
async def sync_from_sheets(body: SyncFromSheetsRequest):
    """
    Synchronise les données RFA depuis un Google Sheet (même structure que l'Excel).
    Nécessite les dépendances optionnelles (pip install -r requirements-sheets.txt)
    et GOOGLE_APPLICATION_CREDENTIALS pointant vers le JSON du compte de service.
    """
    try:
        from app.services.sheets_loader import load_from_sheets
    except ImportError as e:
        raise HTTPException(
            status_code=503,
            detail="Google Sheets non configuré. Installez : pip install -r requirements-sheets.txt",
        ) from e
    try:
        data, raw_columns, column_mapping = load_from_sheets(
            spreadsheet_id=body.spreadsheet_id,
            sheet_name_or_range=body.sheet_name,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur Google Sheets: {str(e)}")
    if not data:
        raise HTTPException(
            status_code=400,
            detail="Aucune donnée valide dans le Sheet. Vérifiez la première feuille (en-têtes + lignes avec Code Union).",
        )
    import_id = create_import(raw_columns, column_mapping, data)
    import_data = get_import(import_id)
    if import_data:
        try:
            compute_aggregations(import_data)
        except Exception as agg_error:
            import traceback
            print(traceback.format_exc())
            raise HTTPException(
                status_code=500,
                detail=f"Erreur lors de l'agrégation: {str(agg_error)}",
            )
    return UploadResponse(
        import_id=import_id,
        meta={"source": "google_sheets", "spreadsheet_id": body.spreadsheet_id, "nb_lignes": len(data)},
        nb_lignes=len(data),
        colonnes_brutes=raw_columns,
        colonnes_reconnues=column_mapping,
    )


# ── RFA Sheets (feuille connectée = source de données pour tous) ─────────────────

def _get_rfa_sheets_config(session: Optional[Session] = None) -> tuple:
    """Retourne (spreadsheet_id, sheet_name) depuis AppSettings puis .env."""
    sid, sname = None, None
    if session:
        st = session.exec(select(AppSettings).where(AppSettings.key == "rfa_sheets_spreadsheet_id")).first()
        if st and st.value:
            sid = st.value
        st = session.exec(select(AppSettings).where(AppSettings.key == "rfa_sheets_sheet_name")).first()
        if st and st.value:
            sname = st.value
    if not sid:
        sid = os.environ.get("RFA_SHEETS_SPREADSHEET_ID", "").strip()
    if sname is None or sname == "":
        sname = os.environ.get("RFA_SHEETS_SHEET_NAME", "").strip() or None
    return (sid or None, sname or None)


_CACHE_KEY_DATA   = "sheets_live_raw_data"
_CACHE_KEY_COLS   = "sheets_live_raw_columns"
_CACHE_KEY_MAP    = "sheets_live_col_mapping"
_CACHE_KEY_CLIENT = "sheets_live_by_client"
_CACHE_KEY_GROUP  = "sheets_live_by_group"
_CACHE_KEY_GENIE  = "sheets_live_genie_analysis"


def _upsert_setting(session: Session, key: str, value: str):
    st = session.exec(select(AppSettings).where(AppSettings.key == key)).first()
    if st:
        st.value = value
        st.updated_at = datetime.now(timezone.utc)
    else:
        session.add(AppSettings(key=key, value=value, updated_at=datetime.now(timezone.utc)))
    if key.startswith("pure_data") or key.startswith("ca_"):
        from app.services.network_cache import invalidate_network_cache
        invalidate_network_cache()


def _save_live_cache(session: Session, data_list: list, raw_columns: list, column_mapping: dict):
    """Sauvegarde le cache complet (raw + agrégations) dans Supabase."""
    try:
        import json as _json
        # 1. Données brutes + colonnes
        _upsert_setting(session, _CACHE_KEY_DATA, _json.dumps(data_list))
        _upsert_setting(session, _CACHE_KEY_COLS, _json.dumps(raw_columns))
        _upsert_setting(session, _CACHE_KEY_MAP,  _json.dumps(column_mapping))
        # 2. Données agrégées (by_client, by_group) — calculées maintenant pour éviter de le refaire à chaque requête
        set_live_import(raw_columns, column_mapping, data_list)
        import_data = get_live_import()
        if import_data:
            try:
                compute_aggregations(import_data)
                _upsert_setting(session, _CACHE_KEY_CLIENT, _json.dumps(import_data.by_client))
                _upsert_setting(session, _CACHE_KEY_GROUP,  _json.dumps(import_data.by_group))
            except Exception as e:
                print(f"[CACHE] Erreur agrégations: {e}")
        session.commit()
    except Exception as e:
        print(f"[CACHE] Erreur sauvegarde: {e}")


def _load_live_cache(session: Optional[Session]):
    """Charge le cache depuis Supabase — agrégations pré-calculées incluses."""
    if not session:
        return None
    try:
        import json as _json
        def _get(key):
            st = session.exec(select(AppSettings).where(AppSettings.key == key)).first()
            return _json.loads(st.value) if st and st.value else None

        data_list      = _get(_CACHE_KEY_DATA)
        raw_columns    = _get(_CACHE_KEY_COLS)
        column_mapping = _get(_CACHE_KEY_MAP)
        by_client      = _get(_CACHE_KEY_CLIENT)
        by_group       = _get(_CACHE_KEY_GROUP)

        if not data_list or not raw_columns:
            return None
        set_live_import(raw_columns, column_mapping or {}, data_list)
        import_data = get_live_import()
        if import_data:
            if by_client:
                import_data.by_client = by_client
            if by_group:
                import_data.by_group = by_group
            # Si pas d'agrégations en cache, les calculer (lent, mais seulement 1 fois)
            if not by_client or not by_group:
                try:
                    compute_aggregations(import_data)
                except Exception:
                    pass
        return import_data
    except Exception as e:
        print(f"[CACHE] Erreur lecture: {e}")
        return None


def _resolve_import_data(import_id: str, session: Optional[Session] = None):
    """
    Résout import_id en ImportData.
    Pour sheets_live : mémoire → table rfa_data (Supabase) → rechargement depuis Sheets.
    """
    if import_id != LIVE_IMPORT_ID:
        return get_import(import_id)
    # 1. Mémoire (même process Vercel)
    data = get_live_import()
    if data:
        return data
    # 2. Table rfa_data Supabase (rapide, survit aux cold starts)
    if session:
        try:
            from app.services.rfa_supabase import read_rfa_from_supabase, build_column_mapping
            data_list = read_rfa_from_supabase(session)
            if data_list:
                column_mapping = build_column_mapping()
                raw_columns = list(column_mapping.keys())
                set_live_import(raw_columns, column_mapping, data_list)
                import_data = get_live_import()
                if import_data:
                    try:
                        compute_aggregations(import_data)
                    except Exception:
                        pass
                return import_data
        except Exception as e:
            print(f"[RESOLVE] Erreur lecture rfa_data: {e}")
    # 3. Rechargement depuis Google Sheets (lent, dernier recours)
    spreadsheet_id, sheet_name = _get_rfa_sheets_config(session)
    if not spreadsheet_id:
        return None
    try:
        from app.services.sheets_loader import load_from_sheets
    except ImportError:
        return None
    try:
        data_list, raw_columns, column_mapping = load_from_sheets(
            spreadsheet_id=spreadsheet_id,
            sheet_name_or_range=sheet_name,
        )
    except Exception:
        return None
    if not data_list:
        return None
    set_live_import(raw_columns, column_mapping, data_list)
    if session:
        try:
            from app.services.rfa_supabase import write_rfa_to_supabase
            write_rfa_to_supabase(session, data_list)
        except Exception as e:
            print(f"[RESOLVE] Erreur écriture rfa_data: {e}")
    import_data = get_live_import()
    if import_data:
        try:
            compute_aggregations(import_data)
        except Exception:
            pass
    return import_data


@router.get("/rfa-sheets/kpis")
async def get_rfa_kpis(import_id: str = "sheets_live", session: Session = Depends(get_session)):
    """KPIs rapides pour Nicolas (pas de calcul RFA complet — juste les CA agrégés)."""
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        return {"nb_clients": 0, "nb_groupes": 0, "ca_total": 0, "ca_by_supplier": {}}
    by_client = import_data.by_client or {}
    by_group  = import_data.by_group or {}
    ca_total = sum(c.get("grand_total", 0) for c in by_client.values())
    from app.core.fields import get_global_fields
    ca_by_supplier = {}
    for key in get_global_fields():
        label = key.replace("GLOBAL_", "")
        ca_by_supplier[label] = sum(
            c.get("global", {}).get(key, 0) for c in by_client.values()
        )
    top_clients = sorted(
        [{"id": k, "label": f"{k} - {v.get('nom_client','')}", "ca": v.get("grand_total", 0)}
         for k, v in by_client.items()],
        key=lambda x: -x["ca"]
    )[:10]
    return {
        "nb_clients":    len(by_client),
        "nb_groupes":    len(by_group),
        "ca_total":      ca_total,
        "ca_by_supplier": ca_by_supplier,
        "top_clients":   top_clients,
    }


@router.get("/rfa-sheets/config")
async def get_rfa_sheets_config(session: Session = Depends(get_session)):
    """Retourne la config de la feuille RFA connectée (admin + tous pour affichage)."""
    spreadsheet_id, sheet_name = _get_rfa_sheets_config(session)
    return {
        "spreadsheet_id": spreadsheet_id or "",
        "sheet_name": sheet_name or "",
        "configured": bool(spreadsheet_id),
    }


@router.put("/rfa-sheets/config")
async def set_rfa_sheets_config(
    body: Dict[str, Any] = Body(...),
    session: Session = Depends(get_session),
):
    """Enregistre la feuille RFA comme source (admin)."""
    spreadsheet_id = (body.get("spreadsheet_id") or "").strip()
    sheet_name = (body.get("sheet_name") or "").strip() or None
    if not spreadsheet_id:
        raise HTTPException(status_code=400, detail="spreadsheet_id requis")
    for key, value in [
        ("rfa_sheets_spreadsheet_id", spreadsheet_id),
        ("rfa_sheets_sheet_name", sheet_name or ""),
    ]:
        st = session.exec(select(AppSettings).where(AppSettings.key == key)).first()
        if st:
            st.value = value
            st.updated_at = datetime.now()
        else:
            session.add(AppSettings(key=key, value=value))
    session.commit()
    return {"spreadsheet_id": spreadsheet_id, "sheet_name": sheet_name or ""}


@router.post("/rfa-sheets/refresh", response_model=UploadResponse)
async def refresh_rfa_sheets(
    body: Optional[Dict[str, Any]] = Body(None),
    session: Session = Depends(get_session),
):
    """
    Met à jour les données RFA depuis la feuille Sheets.
    Body optionnel : { "spreadsheet_id": "...", "sheet_name": "..." }. Si fourni, utilise ces valeurs (et les enregistre en config).
    Sinon utilise la config déjà enregistrée ou .env.
    """
    try:
        from app.services.sheets_loader import load_from_sheets
    except ImportError as e:
        raise HTTPException(
            status_code=503,
            detail="Google Sheets non configuré. Installez : pip install -r requirements-sheets.txt",
        ) from e
    spreadsheet_id = (body or {}).get("spreadsheet_id") or ""
    sheet_name_body = (body or {}).get("sheet_name") or ""
    if spreadsheet_id:
        spreadsheet_id = spreadsheet_id.strip()
        sheet_name_body = (sheet_name_body or "").strip() or None
    if not spreadsheet_id:
        spreadsheet_id, sheet_name_body = _get_rfa_sheets_config(session)
        sheet_name_body = sheet_name_body or None
    if not spreadsheet_id:
        raise HTTPException(
            status_code=400,
            detail="Aucune feuille RFA configurée. Définissez rfa_sheets_spreadsheet_id (paramètres ou .env).",
        )
    try:
        data, raw_columns, column_mapping = load_from_sheets(
            spreadsheet_id=spreadsheet_id,
            sheet_name_or_range=sheet_name_body,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur Google Sheets: {str(e)}")
    if not data:
        raise HTTPException(
            status_code=400,
            detail="Aucune donnée valide dans le Sheet.",
        )
    # Toujours mettre à jour la mémoire live (sinon l'API continue de servir l'ancien import
    # alors que Supabase a déjà les nouvelles lignes — ex. nouveaux groupes comme CODIFA).
    set_live_import(raw_columns, column_mapping, data)

    # Sauvegarde dans la table rfa_data Supabase (source de vérité pour les cold starts)
    try:
        from app.services.rfa_supabase import write_rfa_to_supabase
        nb = write_rfa_to_supabase(session, data)
        print(f"[REFRESH] {nb} lignes écrites dans rfa_data")
    except Exception as e:
        print(f"[REFRESH] Erreur écriture rfa_data: {e}")
        # Fallback : ancien cache JSON (rappelle aussi set_live_import)
        _save_live_cache(session, data, raw_columns, column_mapping)

    if body and body.get("spreadsheet_id"):
        for key, value in [
            ("rfa_sheets_spreadsheet_id", spreadsheet_id),
            ("rfa_sheets_sheet_name", sheet_name_body or ""),
        ]:
            st = session.exec(select(AppSettings).where(AppSettings.key == key)).first()
            if st:
                st.value = value
                st.updated_at = datetime.now()
            else:
                session.add(AppSettings(key=key, value=value))
        session.commit()
    import_data = get_live_import()
    if import_data:
        try:
            compute_aggregations(import_data)
        except Exception as agg_error:
            import traceback
            print(traceback.format_exc())
            raise HTTPException(
                status_code=500,
                detail=f"Erreur agrégation: {str(agg_error)}",
            )
        # Invalide le cache Génie (mémoire + Supabase) quand les données changent
        try:
            from app.services.genie_engine import invalidate_genie_cache
            invalidate_genie_cache(LIVE_IMPORT_ID)
            # Invalide aussi dans Supabase
            cached = session.exec(
                select(AppSettings).where(AppSettings.key == f"genie_cache_{LIVE_IMPORT_ID}")
            ).first()
            if cached:
                session.delete(cached)
                session.commit()
        except Exception:
            pass
    return UploadResponse(
        import_id=LIVE_IMPORT_ID,
        meta={"source": "google_sheets", "spreadsheet_id": spreadsheet_id, "nb_lignes": len(data)},
        nb_lignes=len(data),
        colonnes_brutes=raw_columns,
        colonnes_reconnues=column_mapping,
    )


@router.get("/rfa-sheets/current")
async def get_rfa_sheets_current(session: Session = Depends(get_session)):
    """
    Retourne l'import_id à utiliser quand la source est la feuille Sheets.
    Le frontend peut l'utiliser comme currentImportId pour que les utilisateurs voient les données sans importer.
    """
    _resolve_import_data(LIVE_IMPORT_ID, session)
    has_data = get_live_import() is not None
    return {"import_id": LIVE_IMPORT_ID, "has_data": has_data}


@router.get("/imports/{import_id}/clients", response_model=List[ClientSummary])
async def get_clients(import_id: str, session: Session = Depends(get_session)):
    """Liste des clients pour un import."""
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        raise HTTPException(status_code=404, detail="Import non trouvé")
    
    return get_clients_summary(import_data)


@router.get("/imports/{import_id}/client/{code_union}", response_model=ClientDetail)
async def get_client(import_id: str, code_union: str, session: Session = Depends(get_session)):
    """Détail d'un client."""
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404, 
            detail=f"Import non trouve (ID: {import_id}). Les imports sont stockes en memoire et peuvent etre perdus apres un redemarrage du serveur. Imports disponibles: {len(available_imports)}"
        )
    
    try:
        return get_client_detail(import_data, code_union)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/imports/{import_id}/entities", response_model=List[EntitySummary])
async def get_entities(
    import_id: str,
    mode: str = "client",
    with_rfa: bool = Query(True, description="Inclure le total RFA par entité (peut ralentir la liste)"),
    session: Session = Depends(get_session),
):
    """
    Liste des entités (clients ou groupes) selon le mode.
    mode: "client" ou "group"
    with_rfa: si True, calcule et renvoie rfa_total pour chaque entité (liste adhérents).
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404, 
            detail=f"Import non trouve (ID: {import_id}). Les imports sont stockes en memoire et peuvent etre perdus apres un redemarrage du serveur. Imports disponibles: {len(available_imports)}"
        )
    
    if mode not in ["client", "group"]:
        raise HTTPException(status_code=400, detail="mode doit être 'client' ou 'group'")
    
    # Calculer les agrégations si nécessaire
    if len(import_data.by_client) == 0 or len(import_data.by_group) == 0:
        try:
            compute_aggregations(import_data)
        except Exception as e:
            import traceback
            print(f"Erreur lors de l'agrégation: {e}")
            print(traceback.format_exc())
            raise HTTPException(
                status_code=500,
                detail=f"Erreur lors de l'agrégation: {str(e)}"
            )

    # Fusionner les clients/groupes Pure Data (mensuel + cumulé) absents du RFA 2025
    from app.services.entity_directory import merge_entities_into_import
    merge_entities_into_import(import_data)
    
    entities = []

    if mode == "client":
        for code_union, data in import_data.by_client.items():
            nom = data.get("nom_client") or ""
            label = f"{code_union} - {nom}" if nom else code_union
            # Stubs Pure Data : pas de calcul RFA 2025 (CA=0)
            if data.get("from_pure_data"):
                rfa_total = 0.0 if with_rfa else None
            else:
                rfa_total = get_entity_rfa_grand_total(import_data, mode, code_union) if with_rfa else None
            entities.append(EntitySummary(
                id=code_union,
                label=label,
                groupe_client=data.get("groupe_client"),
                global_total=data["global_total"],
                tri_total=data["tri_total"],
                grand_total=data["grand_total"],
                rfa_total=rfa_total,
                from_pure_data=bool(data.get("from_pure_data")),
            ))
        entities.sort(key=lambda x: x.label)
    
    else:  # mode == "group"
        for groupe, data in import_data.by_group.items():
            if data.get("from_pure_data"):
                rfa_total = 0.0 if with_rfa else None
            else:
                rfa_total = get_entity_rfa_grand_total(import_data, mode, groupe) if with_rfa else None
            entities.append(EntitySummary(
                id=groupe,
                label=groupe,
                nb_comptes=data["nb_comptes"],
                global_total=data["global_total"],
                tri_total=data["tri_total"],
                grand_total=data["grand_total"],
                rfa_total=rfa_total,
                from_pure_data=bool(data.get("from_pure_data")),
            ))
        entities.sort(key=lambda x: x.label)
    
    return entities


@router.get("/imports/{import_id}/entity", response_model=EntityDetailWithRfa)
async def get_entity(
    import_id: str,
    mode: str,
    id: str,
    contract_id: Optional[int] = Query(None, description="ID du contrat pour simulation"),
    session: Session = Depends(get_session),
):
    """
    Détail d'une entité (client ou groupe) avec calcul RFA.
    mode: "client" ou "group"
    id: code_union (si mode=client) ou groupe_client (si mode=group)
    contract_id: ID du contrat à utiliser (optionnel, pour simulation)
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404, 
            detail=f"Import non trouve (ID: {import_id}). Les imports sont stockes en memoire et peuvent etre perdus apres un redemarrage du serveur. Imports disponibles: {len(available_imports)}"
        )
    
    if mode not in ["client", "group"]:
        raise HTTPException(status_code=400, detail="mode doit etre 'client' ou 'group'")

    from app.services.entity_directory import merge_entities_into_import
    merge_entities_into_import(import_data)
    
    try:
        return get_entity_detail_with_rfa(import_data, mode, id, contract_id=contract_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/imports/{import_id}/entity/full")
async def get_entity_full(
    import_id: str,
    mode: str,
    id: str,
    contract_id: Optional[int] = Query(None),
    session: Session = Depends(get_session),
):
    """
    Fiche client complète en une requête : détail entité + règles contrat + overrides.
    Réduit le nombre d'appels (1 au lieu de 3) pour un chargement plus rapide.
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404,
            detail=f"Import non trouvé (ID: {import_id}). Imports disponibles: {len(available_imports)}",
        )
    if mode not in ["client", "group"]:
        raise HTTPException(status_code=400, detail="mode doit etre 'client' ou 'group'")

    from app.services.entity_directory import merge_entities_into_import
    merge_entities_into_import(import_data)

    try:
        entity = get_entity_detail_with_rfa(import_data, mode, id, contract_id=contract_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    rules = []
    overrides = []
    cap = getattr(entity, "contract_applied", None) or {}
    cid = cap.get("id") if isinstance(cap, dict) else getattr(cap, "id", None)
    if cid:
        rules = list(session.exec(select(ContractRule).where(ContractRule.contract_id == cid)).all())
        target_type = TargetType.CODE_UNION if mode == "client" else TargetType.GROUPE_CLIENT
        target_value = (id or "").strip().upper()
        overrides = list(
            session.exec(
                select(ContractOverride).where(
                    ContractOverride.target_type == target_type,
                    ContractOverride.target_value == target_value,
                ).order_by(ContractOverride.field_key)
            ).all()
        )

    def rule_to_dict(r):
        return {"id": r.id, "key": r.key, "label": getattr(r, "label", r.key), "tiers_rfa": r.tiers_rfa, "tiers_bonus": r.tiers_bonus, "tiers": r.tiers}

    def override_to_dict(o):
        return {"field_key": o.field_key, "custom_tiers": o.custom_tiers, "tier_type": o.tier_type.value if hasattr(o.tier_type, "value") else str(o.tier_type)}

    return {
        "entity": entity.model_dump(by_alias=True, mode="json"),
        "rules": [rule_to_dict(r) for r in rules],
        "overrides": [override_to_dict(o) for o in overrides],
    }


@router.get("/imports/{import_id}/union")
async def get_union_entity(import_id: str, session: Session = Depends(get_session)):
    """
    Détail Union (agrégation globale tous clients) avec calcul RFA.
    """
    print(f"\n[UNION ENDPOINT] Requete recue pour import_id: {import_id}")
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        print(f"[UNION ENDPOINT] Import non trouve : {import_id}")
        raise HTTPException(
            status_code=404,
            detail=f"Import non trouve (ID: {import_id}). Imports disponibles: {len(available_imports)}"
        )
    
    print(f"[UNION ENDPOINT] Import trouve, calcul en cours...")
    try:
        from app.services.compute import get_union_detail_with_rfa
        result = get_union_detail_with_rfa(import_data)
        print(f"[UNION ENDPOINT] Calcul termine avec succes")
        return result
    except Exception as e:
        import traceback
        import sys
        sys.stderr.write("\n" + "="*80 + "\n")
        sys.stderr.write("[UNION ENDPOINT] ERREUR DETAILLEE :\n")
        sys.stderr.write(traceback.format_exc())
        sys.stderr.write("="*80 + "\n")
        raise HTTPException(status_code=500, detail=f"Erreur calcul Union: {str(e)}")


@router.get("/imports/{import_id}/union/export-excel")
async def export_union_excel(import_id: str, session: Session = Depends(get_session)):
    """Export Excel des donnees Union RFA."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from io import BytesIO
    
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        raise HTTPException(status_code=404, detail="Import non trouve")
    
    try:
        from app.services.compute import get_union_detail_with_rfa
        result = get_union_detail_with_rfa(import_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur calcul: {str(e)}")
    
    wb = openpyxl.Workbook()
    
    # --- Feuille 1 : Synthese ---
    ws = wb.active
    ws.title = "Synthese Union"
    
    # Styles
    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    subtotal_fill = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
    money_fmt = '#,##0.00 "EUR"'
    pct_fmt = '0.00%'
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )
    
    # Titre
    ws.merge_cells('A1:G1')
    ws['A1'] = "RAPPORT RFA UNION - GROUPEMENT"
    ws['A1'].font = Font(bold=True, size=14, color="1F4E79")
    ws['A2'] = f"Import ID: {import_id}"
    ws['A2'].font = Font(italic=True, color="808080")
    ws['A3'] = f"Nombre de comptes: {result.nb_comptes}"
    
    # En-tetes RFA Globale
    row = 5
    headers = ["Fournisseur", "CA Global", "Taux RFA", "Montant RFA", "Taux Bonus", "Montant Bonus", "Total Ligne"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin_border
    
    # Donnees globales
    row = 6
    rfa_data = result.rfa
    if hasattr(rfa_data, 'global_items'):
        global_items = rfa_data.global_items
    elif hasattr(rfa_data, 'dict'):
        d = rfa_data.dict(by_alias=True) if hasattr(rfa_data, 'dict') else rfa_data.model_dump(by_alias=True)
        global_items = d.get('global', {})
    else:
        global_items = {}
    
    total_rfa_global = 0
    for key, item in (global_items.items() if isinstance(global_items, dict) else []):
        if isinstance(item, dict):
            ca = item.get('ca', 0)
            rfa_rate = item.get('rfa', {}).get('rate', 0)
            rfa_value = item.get('rfa', {}).get('value', 0)
            bonus_rate = item.get('bonus', {}).get('rate', 0)
            bonus_value = item.get('bonus', {}).get('value', 0)
            label = item.get('label', key)
        else:
            ca = item.ca
            rfa_rate = item.rfa.rate if item.rfa else 0
            rfa_value = item.rfa.value if item.rfa else 0
            bonus_rate = item.bonus.rate if item.bonus else 0
            bonus_value = item.bonus.value if item.bonus else 0
            label = item.label
        
        total_ligne = rfa_value + bonus_value
        total_rfa_global += total_ligne
        
        if ca == 0 and total_ligne == 0:
            continue
        
        ws.cell(row=row, column=1, value=label).border = thin_border
        ws.cell(row=row, column=2, value=ca).number_format = money_fmt
        ws.cell(row=row, column=2).border = thin_border
        ws.cell(row=row, column=3, value=rfa_rate).number_format = pct_fmt
        ws.cell(row=row, column=3).border = thin_border
        ws.cell(row=row, column=4, value=rfa_value).number_format = money_fmt
        ws.cell(row=row, column=4).border = thin_border
        ws.cell(row=row, column=5, value=bonus_rate).number_format = pct_fmt
        ws.cell(row=row, column=5).border = thin_border
        ws.cell(row=row, column=6, value=bonus_value).number_format = money_fmt
        ws.cell(row=row, column=6).border = thin_border
        ws.cell(row=row, column=7, value=total_ligne).number_format = money_fmt
        ws.cell(row=row, column=7).border = thin_border
        row += 1
    
    # Sous-total Global
    ws.cell(row=row, column=1, value="TOTAL RFA GLOBALE").font = Font(bold=True)
    ws.cell(row=row, column=1).fill = subtotal_fill
    ws.cell(row=row, column=1).border = thin_border
    ws.cell(row=row, column=7, value=total_rfa_global).number_format = money_fmt
    ws.cell(row=row, column=7).font = Font(bold=True)
    ws.cell(row=row, column=7).fill = subtotal_fill
    ws.cell(row=row, column=7).border = thin_border
    for c in range(2, 7):
        ws.cell(row=row, column=c).fill = subtotal_fill
        ws.cell(row=row, column=c).border = thin_border
    row += 2
    
    # En-tetes Tri-partites
    tri_headers = ["Tri-partite", "CA", "Seuil Min", "Taux", "Montant RFA"]
    for col, h in enumerate(tri_headers, 1):
        cell = ws.cell(row=row, column=col, value=h)
        cell.font = header_font
        cell.fill = PatternFill(start_color="548235", end_color="548235", fill_type="solid")
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin_border
    row += 1
    
    # Donnees tri-partites
    if hasattr(rfa_data, 'tri_items'):
        tri_items = rfa_data.tri_items
    elif hasattr(rfa_data, 'dict'):
        d = rfa_data.dict(by_alias=True) if hasattr(rfa_data, 'dict') else rfa_data.model_dump(by_alias=True)
        tri_items = d.get('tri', {})
    else:
        tri_items = {}
    
    total_rfa_tri = 0
    for key, item in (tri_items.items() if isinstance(tri_items, dict) else []):
        if isinstance(item, dict):
            ca = item.get('ca', 0)
            rate = item.get('rate', 0)
            value = item.get('value', 0)
            label = item.get('label', key)
            sel_min = item.get('selected_min', None)
        else:
            ca = item.ca
            rate = item.rate
            value = item.value
            label = item.label
            sel_min = item.selected_min
        
        if ca == 0 and value == 0:
            continue
        
        total_rfa_tri += value
        ws.cell(row=row, column=1, value=label).border = thin_border
        ws.cell(row=row, column=2, value=ca).number_format = money_fmt
        ws.cell(row=row, column=2).border = thin_border
        ws.cell(row=row, column=3, value=sel_min or 0).number_format = money_fmt
        ws.cell(row=row, column=3).border = thin_border
        ws.cell(row=row, column=4, value=rate).number_format = pct_fmt
        ws.cell(row=row, column=4).border = thin_border
        ws.cell(row=row, column=5, value=value).number_format = money_fmt
        ws.cell(row=row, column=5).border = thin_border
        row += 1
    
    # Sous-total Tri
    ws.cell(row=row, column=1, value="TOTAL TRI-PARTITES").font = Font(bold=True)
    ws.cell(row=row, column=1).fill = subtotal_fill
    ws.cell(row=row, column=1).border = thin_border
    ws.cell(row=row, column=5, value=total_rfa_tri).number_format = money_fmt
    ws.cell(row=row, column=5).font = Font(bold=True)
    ws.cell(row=row, column=5).fill = subtotal_fill
    ws.cell(row=row, column=5).border = thin_border
    for c in range(2, 5):
        ws.cell(row=row, column=c).fill = subtotal_fill
        ws.cell(row=row, column=c).border = thin_border
    row += 2
    
    # Grand Total
    grand_total = total_rfa_global + total_rfa_tri
    ca_total = result.ca.get('totals', {}).get('grand_total', 0) if isinstance(result.ca, dict) else 0
    ws.cell(row=row, column=1, value="GRAND TOTAL RFA UNION").font = Font(bold=True, size=12, color="1F4E79")
    ws.cell(row=row, column=1).border = thin_border
    ws.cell(row=row, column=2, value=ca_total).number_format = money_fmt
    ws.cell(row=row, column=2).font = Font(bold=True)
    ws.cell(row=row, column=2).border = thin_border
    taux_global = grand_total / ca_total if ca_total > 0 else 0
    ws.cell(row=row, column=3, value=taux_global).number_format = pct_fmt
    ws.cell(row=row, column=3).font = Font(bold=True)
    ws.cell(row=row, column=3).border = thin_border
    ws.cell(row=row, column=4, value=grand_total).number_format = money_fmt
    ws.cell(row=row, column=4).font = Font(bold=True, size=12, color="006600")
    ws.cell(row=row, column=4).border = thin_border
    
    # Ajuster largeurs
    for col_letter, width in [('A', 30), ('B', 18), ('C', 14), ('D', 18), ('E', 14), ('F', 18), ('G', 18)]:
        ws.column_dimensions[col_letter].width = width
    
    # Sauvegarder
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="RFA_Union_{import_id[:8]}.xlsx"'}
    )


@router.get("/imports/{import_id}/union/export-pdf")
async def export_union_pdf(import_id: str, session: Session = Depends(get_session)):
    """Export PDF du rapport Union RFA."""
    try:
        from xhtml2pdf import pisa
    except ImportError:
        raise HTTPException(status_code=503, detail="Export PDF non disponible dans cet environnement.")
    from io import BytesIO
    
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        raise HTTPException(status_code=404, detail="Import non trouve")
    
    try:
        from app.services.compute import get_union_detail_with_rfa
        result = get_union_detail_with_rfa(import_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur calcul: {str(e)}")
    
    def fmt_amount(v):
        try:
            return f"{v:,.0f} EUR".replace(",", " ")
        except:
            return "0 EUR"
    
    def fmt_pct(v):
        try:
            return f"{v*100:.2f} %"
        except:
            return "0 %"
    
    # Extraire les donnees
    rfa_data = result.rfa
    if hasattr(rfa_data, 'model_dump'):
        rfa_dict = rfa_data.model_dump(by_alias=True)
    elif hasattr(rfa_data, 'dict'):
        rfa_dict = rfa_data.dict(by_alias=True)
    else:
        rfa_dict = {"global": {}, "tri": {}, "totals": {}}
    
    global_items = rfa_dict.get('global', {})
    tri_items = rfa_dict.get('tri', {})
    totals = rfa_dict.get('totals', {})
    ca_data = result.ca if isinstance(result.ca, dict) else {}
    ca_total = ca_data.get('totals', {}).get('grand_total', 0)
    grand_total_rfa = totals.get('grand_total', 0)
    taux_global = grand_total_rfa / ca_total if ca_total > 0 else 0
    
    # Construire les lignes globales
    global_rows_html = ""
    for key, item in global_items.items():
        ca = item.get('ca', 0)
        rfa_v = item.get('rfa', {}).get('value', 0)
        rfa_r = item.get('rfa', {}).get('rate', 0)
        bonus_v = item.get('bonus', {}).get('value', 0)
        bonus_r = item.get('bonus', {}).get('rate', 0)
        total = rfa_v + bonus_v
        label = item.get('label', key)
        if ca == 0 and total == 0:
            continue
        triggered = item.get('triggered', False)
        color = "#e8f5e9" if triggered else "#fff"
        global_rows_html += f"""
        <tr style="background:{color}">
            <td style="padding:8px;border:1px solid #ddd;font-weight:600">{label}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right">{fmt_amount(ca)}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right">{fmt_pct(rfa_r)}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right">{fmt_amount(rfa_v)}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right">{fmt_pct(bonus_r)}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right">{fmt_amount(bonus_v)}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right;font-weight:700">{fmt_amount(total)}</td>
        </tr>"""
    
    # Construire les lignes tri-partites
    tri_rows_html = ""
    for key, item in tri_items.items():
        ca = item.get('ca', 0)
        rate = item.get('rate', 0)
        value = item.get('value', 0)
        label = item.get('label', key)
        if ca == 0 and value == 0:
            continue
        triggered = item.get('triggered', False)
        color = "#e8f5e9" if triggered else "#fff"
        tri_rows_html += f"""
        <tr style="background:{color}">
            <td style="padding:8px;border:1px solid #ddd;font-weight:600">{label}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right">{fmt_amount(ca)}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right">{fmt_pct(rate)}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:right;font-weight:700">{fmt_amount(value)}</td>
        </tr>"""
    
    html = f"""
    <html>
    <head>
        <meta charset="utf-8" />
        <style>
            body {{ font-family: Helvetica, Arial, sans-serif; font-size: 10px; color: #333; margin: 20px; }}
            h1 {{ color: #1F4E79; font-size: 20px; margin-bottom: 5px; }}
            h2 {{ color: #1F4E79; font-size: 14px; margin-top: 25px; margin-bottom: 8px; border-bottom: 2px solid #1F4E79; padding-bottom: 4px; }}
            .kpi-box {{ display: inline-block; width: 30%; padding: 12px; margin: 5px; background: #f0f4f8; border-radius: 8px; text-align: center; }}
            .kpi-value {{ font-size: 18px; font-weight: bold; color: #1F4E79; }}
            .kpi-label {{ font-size: 9px; color: #666; margin-top: 2px; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
            th {{ background: #1F4E79; color: white; padding: 8px; text-align: center; font-size: 9px; border: 1px solid #1F4E79; }}
            .th-green {{ background: #548235; border-color: #548235; }}
            .total-row {{ background: #D6E4F0; font-weight: bold; }}
            .grand-total {{ background: #1F4E79; color: white; font-weight: bold; font-size: 12px; }}
        </style>
    </head>
    <body>
        <h1>RAPPORT RFA UNION - GROUPEMENT</h1>
        <p style="color:#888;font-size:9px">Import: {import_id[:8]} | Comptes: {result.nb_comptes} | Contrats: {result.contract_applied.get('name', '') if isinstance(result.contract_applied, dict) else ''}</p>
        
        <div style="margin: 15px 0">
            <div class="kpi-box">
                <div class="kpi-value">{fmt_amount(ca_total)}</div>
                <div class="kpi-label">CA TOTAL UNION</div>
            </div>
            <div class="kpi-box">
                <div class="kpi-value" style="color:#006600">{fmt_amount(grand_total_rfa)}</div>
                <div class="kpi-label">RFA TOTALE</div>
            </div>
            <div class="kpi-box">
                <div class="kpi-value" style="color:#4472C4">{fmt_pct(taux_global)}</div>
                <div class="kpi-label">TAUX MOYEN</div>
            </div>
        </div>
        
        <h2>RFA Globales par Fournisseur</h2>
        <table>
            <tr>
                <th>Fournisseur</th><th>CA Global</th><th>Taux RFA</th><th>Montant RFA</th>
                <th>Taux Bonus</th><th>Montant Bonus</th><th>Total</th>
            </tr>
            {global_rows_html}
            <tr class="total-row">
                <td style="padding:8px;border:1px solid #ddd">TOTAL GLOBALES</td>
                <td colspan="5" style="border:1px solid #ddd"></td>
                <td style="padding:8px;border:1px solid #ddd;text-align:right;font-weight:700">{fmt_amount(totals.get('global_total', 0))}</td>
            </tr>
        </table>
        
        <h2>RFA Tri-partites</h2>
        <table>
            <tr>
                <th class="th-green">Tri-partite</th><th class="th-green">CA</th>
                <th class="th-green">Taux</th><th class="th-green">Montant RFA</th>
            </tr>
            {tri_rows_html}
            <tr class="total-row">
                <td style="padding:8px;border:1px solid #ddd">TOTAL TRI-PARTITES</td>
                <td colspan="2" style="border:1px solid #ddd"></td>
                <td style="padding:8px;border:1px solid #ddd;text-align:right;font-weight:700">{fmt_amount(totals.get('tri_total', 0))}</td>
            </tr>
        </table>
        
        <div style="margin-top:20px;padding:15px;background:#1F4E79;color:white;border-radius:8px;text-align:center">
            <div style="font-size:10px">GRAND TOTAL RFA UNION</div>
            <div style="font-size:22px;font-weight:bold;margin:5px 0">{fmt_amount(grand_total_rfa)}</div>
            <div style="font-size:10px">sur un CA de {fmt_amount(ca_total)} soit un taux global de {fmt_pct(taux_global)}</div>
        </div>
    </body>
    </html>
    """
    
    output = BytesIO()
    pisa_status = pisa.CreatePDF(html, dest=output)
    
    if pisa_status.err:
        raise HTTPException(status_code=500, detail="Erreur generation PDF")
    
    output.seek(0)
    return Response(
        content=output.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="RFA_Union_{import_id[:8]}.pdf"'}
    )


@router.get("/imports/{import_id}/recap", response_model=RecapGlobalRfa)
async def get_global_recap(
    import_id: str,
    dissolved_groups: Optional[str] = Query(None, description="Liste des groupes dissous (séparés par des virgules)"),
    session: Session = Depends(get_session),
):
    """
    Récapitulatif global RFA sans double comptage.
    
    Compte :
    - Les clients qui n'ont PAS de groupe_client
    - Les groupes (qui incluent déjà leurs clients)
    - Les clients des groupes dissous (traités individuellement)
    
    Args:
        dissolved_groups: Liste des noms de groupes à traiter individuellement (ex: "INDEPENDANT UNION,GROUPE ABC")
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404, 
            detail=f"Import non trouve (ID: {import_id}). Les imports sont stockes en memoire et peuvent etre perdus apres un redemarrage du serveur. Imports disponibles: {len(available_imports)}"
        )
    
    # Parser les groupes dissous
    dissolved_set = set()
    if dissolved_groups:
        dissolved_set = {g.strip().upper() for g in dissolved_groups.split(",") if g.strip()}

    try:
        import json as _json
        from app.models import ContractRule, ContractOverride
        from app.services.rfa_calculator import use_preloaded_rfa_lookups

        # Une requête pour les règles, une pour les overrides.
        # Le cache reste local à cette requête : on ne remplace plus les globales
        # (resolve_contract importé ailleurs n'était de toute façon pas affecté,
        # et le remplacement fuyait dès que deux requêtes tournaient ensemble).
        _all_rules     = session.exec(select(ContractRule)).all()
        _all_overrides = session.exec(select(ContractOverride).where(ContractOverride.is_active == True)).all()

        _rules_cache = {}
        for _r in _all_rules:
            _rules_cache.setdefault(_r.contract_id, {})[_r.key] = _r

        _ov_cache = {}
        for _ov in _all_overrides:
            _tt = _ov.target_type.value if hasattr(_ov.target_type, 'value') else str(_ov.target_type)
            _k  = (_tt, (_ov.target_value or "").strip().upper())
            _ov_cache.setdefault(_k, {}).setdefault(_ov.field_key, {})
            try:
                _ov_cache[_k][_ov.field_key][_ov.tier_type.value if hasattr(_ov.tier_type,'value') else str(_ov.tier_type)] = _json.loads(_ov.custom_tiers)
            except Exception:
                pass

        def _rules_loader(contract):
            return _rules_cache.get(getattr(contract, "id", None), {})

        def _overrides_loader(target_type, target_value):
            tt = target_type.value if hasattr(target_type, "value") else str(target_type)
            return _ov_cache.get((tt, (target_value or "").strip().upper()), {})

        with use_preloaded_rfa_lookups(_rules_loader, _overrides_loader):
            result = get_global_recap_rfa(import_data, dissolved_groups=dissolved_set)

        return result
    except Exception as e:
        import traceback
        print(f"Erreur lors du calcul du récapitulatif: {e}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur lors du calcul du récapitulatif: {str(e)}")


@router.get("/imports/{import_id}/recap/export-excel")
async def export_global_recap_excel(
    import_id: str,
    dissolved_groups: Optional[str] = Query(None, description="Liste des groupes dissous (séparés par des virgules)"),
    session: Session = Depends(get_session),
):
    """
    Export Excel du récapitulatif clients RFA, avec séparation stricte :
    - onglet Magasins indépendants
    - onglet Groupes consolidés
    """
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from io import BytesIO

    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        raise HTTPException(status_code=404, detail="Import non trouve")

    dissolved_set = set()
    if dissolved_groups:
        dissolved_set = {g.strip().upper() for g in dissolved_groups.split(",") if g.strip()}

    try:
        export_data = build_client_rfa_export_rows(import_data, dissolved_groups=dissolved_set)
        recap = get_global_recap_rfa(import_data, dissolved_groups=dissolved_set)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur calcul export recap: {str(e)}")

    wb = openpyxl.Workbook()

    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    subtotal_fill = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
    highlight_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )
    money_fmt = '#,##0.00 "EUR"'
    platform_labels = {
        "GLOBAL_ACR": "ACR",
        "GLOBAL_ALLIANCE": "ALLIANCE",
        "GLOBAL_DCA": "DCA",
        "GLOBAL_EXADIS": "EXADIS",
    }
    headers = [
        "Code Union",
        "Nom Client",
        "Montant total realise",
        "RFA client",
        "Type de contrat",
    ]
    detail_headers = [
        "Type entite",
        "Code Union",
        "Nom Client",
        "Type plateforme",
        "Cle plateforme",
        "Plateforme",
        "CA realise plateforme",
        "RFA plateforme",
        "Bonus plateforme",
        "Total plateforme",
        "Type de contrat",
    ]

    def _fill_sheet(ws, title: str, rows: List[Dict[str, Any]]):
        ws.title = title
        ws.merge_cells("A1:E1")
        ws["A1"] = f"EXPORT RFA CLIENTS - {title.upper()}"
        ws["A1"].font = Font(bold=True, size=14, color="1F4E79")
        ws["A2"] = f"Import ID: {import_id}"
        ws["A2"].font = Font(italic=True, color="808080")

        row_idx = 4
        for col, label in enumerate(headers, 1):
            cell = ws.cell(row=row_idx, column=col, value=label)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")
            cell.border = thin_border

        row_idx += 1
        total_ca = 0.0
        total_rfa = 0.0
        for item in rows:
            ca_total = float(item.get("montant_total_realise", 0.0) or 0.0)
            rfa_total = float(item.get("rfa_client", 0.0) or 0.0)
            total_ca += ca_total
            total_rfa += rfa_total

            ws.cell(row=row_idx, column=1, value=item.get("code_union", "")).border = thin_border
            ws.cell(row=row_idx, column=2, value=item.get("nom_client", "")).border = thin_border

            ws.cell(row=row_idx, column=3, value=ca_total).number_format = money_fmt
            ws.cell(row=row_idx, column=3).border = thin_border

            ws.cell(row=row_idx, column=4, value=rfa_total).number_format = money_fmt
            ws.cell(row=row_idx, column=4).border = thin_border

            ws.cell(row=row_idx, column=5, value=item.get("type_contrat", "")).border = thin_border
            row_idx += 1

        ws.cell(row=row_idx, column=1, value="TOTAL").font = Font(bold=True)
        ws.cell(row=row_idx, column=1).fill = subtotal_fill
        ws.cell(row=row_idx, column=1).border = thin_border

        for c in range(2, 6):
            ws.cell(row=row_idx, column=c).fill = subtotal_fill
            ws.cell(row=row_idx, column=c).border = thin_border

        ws.cell(row=row_idx, column=3, value=total_ca).number_format = money_fmt
        ws.cell(row=row_idx, column=3).font = Font(bold=True)
        ws.cell(row=row_idx, column=4, value=total_rfa).number_format = money_fmt
        ws.cell(row=row_idx, column=4).font = Font(bold=True)

        ws.column_dimensions["A"].width = 22
        ws.column_dimensions["B"].width = 36
        ws.column_dimensions["C"].width = 24
        ws.column_dimensions["D"].width = 20
        ws.column_dimensions["E"].width = 38

    def _fill_detail_sheet(ws, title: str, rows: List[Dict[str, Any]]):
        ws.title = title
        ws.merge_cells("A1:K1")
        ws["A1"] = f"DETAIL RFA PAR PLATEFORME - {title.upper()}"
        ws["A1"].font = Font(bold=True, size=14, color="1F4E79")
        ws["A2"] = f"Import ID: {import_id}"
        ws["A2"].font = Font(italic=True, color="808080")

        row_idx = 4
        for col, label in enumerate(detail_headers, 1):
            cell = ws.cell(row=row_idx, column=col, value=label)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")
            cell.border = thin_border

        row_idx += 1
        total_ca = 0.0
        total_rfa = 0.0
        total_bonus = 0.0
        total_line = 0.0

        for item in rows:
            ca_value = float(item.get("ca_realise_plateforme", 0.0) or 0.0)
            rfa_value = float(item.get("rfa_plateforme", 0.0) or 0.0)
            bonus_value = float(item.get("bonus_plateforme", 0.0) or 0.0)
            line_total = float(item.get("total_plateforme", 0.0) or 0.0)

            total_ca += ca_value
            total_rfa += rfa_value
            total_bonus += bonus_value
            total_line += line_total

            ws.cell(row=row_idx, column=1, value=item.get("entity_type", "")).border = thin_border
            ws.cell(row=row_idx, column=2, value=item.get("code_union", "")).border = thin_border
            ws.cell(row=row_idx, column=3, value=item.get("nom_client", "")).border = thin_border
            ws.cell(row=row_idx, column=4, value=item.get("platform_scope", "")).border = thin_border
            ws.cell(row=row_idx, column=5, value=item.get("platform_key", "")).border = thin_border
            ws.cell(row=row_idx, column=6, value=item.get("platform_label", "")).border = thin_border

            ws.cell(row=row_idx, column=7, value=ca_value).number_format = money_fmt
            ws.cell(row=row_idx, column=7).border = thin_border
            ws.cell(row=row_idx, column=8, value=rfa_value).number_format = money_fmt
            ws.cell(row=row_idx, column=8).border = thin_border
            ws.cell(row=row_idx, column=9, value=bonus_value).number_format = money_fmt
            ws.cell(row=row_idx, column=9).border = thin_border
            ws.cell(row=row_idx, column=10, value=line_total).number_format = money_fmt
            ws.cell(row=row_idx, column=10).border = thin_border

            ws.cell(row=row_idx, column=11, value=item.get("type_contrat", "")).border = thin_border
            row_idx += 1

        ws.cell(row=row_idx, column=1, value="TOTAL").font = Font(bold=True)
        ws.cell(row=row_idx, column=1).fill = subtotal_fill
        ws.cell(row=row_idx, column=1).border = thin_border
        for c in range(2, 12):
            ws.cell(row=row_idx, column=c).fill = subtotal_fill
            ws.cell(row=row_idx, column=c).border = thin_border

        ws.cell(row=row_idx, column=7, value=total_ca).number_format = money_fmt
        ws.cell(row=row_idx, column=7).font = Font(bold=True)
        ws.cell(row=row_idx, column=8, value=total_rfa).number_format = money_fmt
        ws.cell(row=row_idx, column=8).font = Font(bold=True)
        ws.cell(row=row_idx, column=9, value=total_bonus).number_format = money_fmt
        ws.cell(row=row_idx, column=9).font = Font(bold=True)
        ws.cell(row=row_idx, column=10, value=total_line).number_format = money_fmt
        ws.cell(row=row_idx, column=10).font = Font(bold=True)

        ws.column_dimensions["A"].width = 14
        ws.column_dimensions["B"].width = 18
        ws.column_dimensions["C"].width = 30
        ws.column_dimensions["D"].width = 16
        ws.column_dimensions["E"].width = 24
        ws.column_dimensions["F"].width = 28
        ws.column_dimensions["G"].width = 20
        ws.column_dimensions["H"].width = 16
        ws.column_dimensions["I"].width = 16
        ws.column_dimensions["J"].width = 16
        ws.column_dimensions["K"].width = 34

    # Feuille Synthèse (coût RFA sortante)
    independents = export_data.get("independents", [])
    groups = export_data.get("groups", [])
    ca_indep = sum(float(r.get("montant_total_realise", 0) or 0) for r in independents)
    rfa_indep = sum(float(r.get("rfa_client", 0) or 0) for r in independents)
    ca_groups = sum(float(r.get("montant_total_realise", 0) or 0) for r in groups)
    rfa_groups = sum(float(r.get("rfa_client", 0) or 0) for r in groups)

    ws_syn = wb.active
    ws_syn.title = "Synthese"
    ws_syn.merge_cells("A1:C1")
    ws_syn["A1"] = "COUT RFA SORTANTE — SYNTHESE RESEAU"
    ws_syn["A1"].font = Font(bold=True, size=14, color="1F4E79")
    ws_syn["A2"] = "RFA versée aux adhérents et groupes (sans double comptage)"
    ws_syn["A2"].font = Font(italic=True, color="808080")
    ws_syn["A3"] = f"Import ID: {import_id}"
    ws_syn["A3"].font = Font(italic=True, color="808080")

    syn_rows = [
        (5, "Indicateur", "Valeur", True),
        (6, "RFA sortante totale (grand total)", float(recap.grand_total), False),
        (7, "Total plateformes (RFA + Bonus)", float(recap.total_global), False),
        (8, "Total tripartites", float(recap.total_tri), False),
        (9, "RFA globale (hors bonus)", float(recap.total_global_rfa), False),
        (10, "Bonus global", float(recap.total_global_bonus), False),
    ]
    for row_idx, label, value, is_header in syn_rows:
        cell_a = ws_syn.cell(row=row_idx, column=1, value=label)
        cell_b = ws_syn.cell(row=row_idx, column=2, value=value if not is_header else value)
        cell_a.border = thin_border
        cell_b.border = thin_border
        if is_header:
            cell_a.font = header_font
            cell_a.fill = header_fill
            cell_b.font = header_font
            cell_b.fill = header_fill
        elif row_idx == 6:
            cell_a.font = Font(bold=True)
            cell_b.font = Font(bold=True)
            cell_a.fill = highlight_fill
            cell_b.fill = highlight_fill
            cell_b.number_format = money_fmt
        else:
            cell_b.number_format = money_fmt

    ws_syn.cell(row=12, column=1, value="Totaux par plateforme (RFA+Bonus)").font = Font(bold=True, size=12, color="1F4E79")
    ws_syn.cell(row=13, column=1, value="Plateforme").font = header_font
    ws_syn.cell(row=13, column=1).fill = header_fill
    ws_syn.cell(row=13, column=1).border = thin_border
    ws_syn.cell(row=13, column=2, value="RFA sortante").font = header_font
    ws_syn.cell(row=13, column=2).fill = header_fill
    ws_syn.cell(row=13, column=2).border = thin_border
    row_idx = 14
    for key, amount in (recap.global_rfa_by_platform or {}).items():
        ws_syn.cell(row=row_idx, column=1, value=platform_labels.get(key, key)).border = thin_border
        cell = ws_syn.cell(row=row_idx, column=2, value=float(amount or 0))
        cell.number_format = money_fmt
        cell.border = thin_border
        row_idx += 1

    row_idx += 1
    ws_syn.cell(row=row_idx, column=1, value="Effectifs et totaux par type").font = Font(bold=True, size=12, color="1F4E79")
    row_idx += 1
    for col, label in enumerate(["Type", "Nb entites", "CA realise", "RFA sortante"], 1):
        cell = ws_syn.cell(row=row_idx, column=col, value=label)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = thin_border
    row_idx += 1
    for label, n, ca, rfa in [
        ("Magasins independants", len(independents), ca_indep, rfa_indep),
        ("Groupes", len(groups), ca_groups, rfa_groups),
        ("TOTAL RESEAU", len(independents) + len(groups), ca_indep + ca_groups, rfa_indep + rfa_groups),
    ]:
        ws_syn.cell(row=row_idx, column=1, value=label).border = thin_border
        ws_syn.cell(row=row_idx, column=2, value=n).border = thin_border
        ca_cell = ws_syn.cell(row=row_idx, column=3, value=ca)
        ca_cell.number_format = money_fmt
        ca_cell.border = thin_border
        rfa_cell = ws_syn.cell(row=row_idx, column=4, value=rfa)
        rfa_cell.number_format = money_fmt
        rfa_cell.border = thin_border
        if label.startswith("TOTAL"):
            for c in range(1, 5):
                ws_syn.cell(row=row_idx, column=c).font = Font(bold=True)
                ws_syn.cell(row=row_idx, column=c).fill = subtotal_fill
        row_idx += 1

    ws_syn.column_dimensions["A"].width = 42
    ws_syn.column_dimensions["B"].width = 18
    ws_syn.column_dimensions["C"].width = 18
    ws_syn.column_dimensions["D"].width = 18

    ws_indep = wb.create_sheet("Magasins independants")
    _fill_sheet(ws_indep, "Magasins independants", independents)

    ws_groups = wb.create_sheet("Groupes")
    _fill_sheet(ws_groups, "Groupes", groups)

    ws_detail_indep = wb.create_sheet("Detail indep plateformes")
    _fill_detail_sheet(ws_detail_indep, "Independants", export_data.get("independents_details", []))

    ws_detail_groups = wb.create_sheet("Detail groupes plateformes")
    _fill_detail_sheet(ws_detail_groups, "Groupes", export_data.get("groups_details", []))

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="RFA_Sortante_{import_id[:8]}.xlsx"'},
    )


@router.get("/imports/{import_id}/recap/export-html")
async def export_global_recap_html(
    import_id: str,
    dissolved_groups: Optional[str] = Query(None, description="Liste des groupes dissous (séparés par des virgules)"),
    session: Session = Depends(get_session),
):
    """
    Export HTML autonome du dashboard coût RFA sortante (imprimable / partageable).
    Totaux alignés sur get_global_recap_rfa (sans double comptage).
    """
    from app.services.recap_html_export import build_recap_sortante_html

    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        raise HTTPException(status_code=404, detail="Import non trouve")

    dissolved_set = set()
    if dissolved_groups:
        dissolved_set = {g.strip().upper() for g in dissolved_groups.split(",") if g.strip()}

    try:
        export_data = build_client_rfa_export_rows(import_data, dissolved_groups=dissolved_set)
        recap = get_global_recap_rfa(import_data, dissolved_groups=dissolved_set)
        html = build_recap_sortante_html(
            import_id=import_id,
            recap=recap,
            independents=export_data.get("independents", []),
            groups=export_data.get("groups", []),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur export HTML recap: {str(e)}")

    return Response(
        content=html.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="RFA_Sortante_{import_id[:8]}.html"'},
    )


def _parse_query_bool01(raw: Optional[str]) -> Optional[bool]:
    """Parse cotisation_* query (0/1, true/false) — évite les ambiguïtés bool sur certains clients HTTP."""
    if raw is None or raw == "":
        return None
    s = str(raw).strip().lower()
    if s in ("1", "true", "yes", "on", "y"):
        return True
    if s in ("0", "false", "no", "off", "n"):
        return False
    try:
        i = int(s)
        if i == 0:
            return False
        if i == 1:
            return True
    except ValueError:
        pass
    return None


def _normalize_entity_pdf_cotisation(
    mode: str,
    c_amt: Optional[float],
    c_kind: Optional[str],
    c_fact: Optional[bool],
    c_ded: Optional[bool],
    c_mode_raw: Optional[str],
) -> tuple[Optional[float], Optional[str], Optional[bool], Optional[bool]]:
    """Logique alignée sur GET /entity/pdf : montant, puis cotisation_mode, puis booléens."""
    if mode not in ("client", "group"):
        return None, None, None, None
    if c_amt is not None and c_amt <= 0:
        c_amt = None
        c_kind = None
    cm = (c_mode_raw or "").strip().lower()
    if c_amt is not None and c_amt > 0:
        if cm in ("offerte", "geste", "geste_commercial"):
            c_fact, c_ded = False, False
        elif cm in ("facture", "facturer"):
            c_fact, c_ded = True, True
        else:
            if c_fact is None and c_ded is None:
                c_fact, c_ded = True, True
            elif c_fact is None:
                c_fact = bool(c_ded)
            elif c_ded is None:
                c_ded = bool(c_fact)
    return c_amt, c_kind, c_fact, c_ded


@router.post("/imports/{import_id}/entity/pdf")
async def post_entity_pdf(
    import_id: str,
    body: EntityPdfExportBody,
    session: Session = Depends(get_session),
):
    """Même PDF que GET, avec cotisation dans le corps JSON (fiable sous Tauri / certains clients HTTP)."""
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404,
            detail=f"Import non trouve (ID: {import_id}). Les imports sont stockes en memoire et peuvent etre perdus apres un redemarrage du serveur. Imports disponibles: {len(available_imports)}",
        )
    mode = body.mode
    if mode not in ["client", "group"]:
        raise HTTPException(status_code=400, detail="mode doit etre 'client' ou 'group'")
    entity_id = (body.entity_id or "").strip()
    if not entity_id:
        raise HTTPException(status_code=400, detail="entity_id requis")
    try:
        c_amt = body.cotisation_amount if mode in ("client", "group") else None
        c_kind = None
        c_fact = body.cotisation_facturee
        c_ded = body.cotisation_deduite
        c_amt, c_kind, c_fact, c_ded = _normalize_entity_pdf_cotisation(
            mode, c_amt, c_kind, c_fact, c_ded, body.cotisation_mode
        )
        b_amt = float(body.bonus_amount) if (body.bonus_amount and mode in ("client", "group")) else None
        b_label = (body.bonus_label or "").strip() or None
        pdf_buffer = generate_pdf_report(
            import_id,
            mode,
            entity_id,
            contract_id=body.contract_id,
            import_data=import_data,
            cotisation_amount=c_amt,
            cotisation_kind=c_kind,
            cotisation_facturee=c_fact,
            cotisation_deduite=c_ded,
            bonus_amount=b_amt,
            bonus_label=b_label,
        )
        entity_label = entity_id.replace(" ", "_")
        filename = f"RFA_{entity_label}_{mode}.pdf"
        return Response(
            content=pdf_buffer.getvalue(),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as e:
        msg = str(e)
        nl = msg.lower()
        is_not_found = (
            msg.startswith("Import non trouvé")
            or (msg.startswith("Client ") and ("non trouvé" in msg or "non trouve" in nl))
            or (msg.startswith("Groupe ") and ("non trouvé" in msg or "non trouve" in nl))
            or (msg.startswith("Contrat ") and ("non trouvé" in msg or "non trouve" in nl))
        )
        if is_not_found:
            raise HTTPException(status_code=404, detail=msg)
        raise HTTPException(status_code=500, detail=msg)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        import traceback
        print(f"Erreur lors de la generation du PDF: {e}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur lors de la generation du PDF: {str(e)}")


@router.get("/imports/{import_id}/entity/pdf")
async def get_entity_pdf(
    request: Request,
    import_id: str,
    mode: str,
    id: str,
    contract_id: Optional[int] = Query(None, description="ID du contrat pour simulation"),
    cotisation_amount: Optional[float] = Query(
        None,
        ge=0,
        description="Cotisation Union (client ou groupe) — transmis depuis l'outil liste adhérents",
    ),
    cotisation_kind: Optional[str] = Query(
        None,
        description="Obsolète si cotisation_facturee / cotisation_deduite fournis : facturee ou offerte",
    ),
    bonus_amount: Optional[float] = Query(
        None, ge=0, description="Bonus exceptionnel (client ou groupe) — s'ajoute au total RFA",
    ),
    bonus_label: Optional[str] = Query(None, description="Désignation du bonus exceptionnel"),
    session: Session = Depends(get_session),
):
    """
    Génère un PDF pour une entité (client ou groupe) avec calcul RFA.
    mode: "client" ou "group"
    id: code_union (si mode=client) ou groupe_client (si mode=group)

    Query (optionnel) : cotisation_facturee, cotisation_deduite (true/false ou 0/1),
    et surtout cotisation_mode = facture | offerte (recommandé — évite les ambiguïtés quand « Offrir » envoie deux false).
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404,
            detail=f"Import non trouve (ID: {import_id}). Les imports sont stockes en memoire et peuvent etre perdus apres un redemarrage du serveur. Imports disponibles: {len(available_imports)}"
        )
    
    if mode not in ["client", "group"]:
        raise HTTPException(status_code=400, detail="mode doit etre 'client' ou 'group'")
    
    try:
        c_amt = cotisation_amount if mode in ("client", "group") else None
        c_kind = cotisation_kind if mode in ("client", "group") else None
        qp = request.query_params
        c_fact = _parse_query_bool01(qp.get("cotisation_facturee"))
        c_ded = _parse_query_bool01(qp.get("cotisation_deduite"))
        c_mode_raw = qp.get("cotisation_mode")
        c_amt, c_kind, c_fact, c_ded = _normalize_entity_pdf_cotisation(
            mode, c_amt, c_kind, c_fact, c_ded, c_mode_raw
        )
        b_amt = float(bonus_amount) if (bonus_amount and mode in ("client", "group")) else None
        b_label = (bonus_label or "").strip() or None
        pdf_buffer = generate_pdf_report(
            import_id,
            mode,
            id,
            contract_id=contract_id,
            import_data=import_data,
            cotisation_amount=c_amt,
            cotisation_kind=c_kind,
            cotisation_facturee=c_fact,
            cotisation_deduite=c_ded,
            bonus_amount=b_amt,
            bonus_label=b_label,
        )
        
        # Déterminer le nom du fichier
        entity_label = id.replace(" ", "_")
        filename = f"RFA_{entity_label}_{mode}.pdf"
        
        return Response(
            content=pdf_buffer.getvalue(),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"'
            }
        )
    except ValueError as e:
        msg = str(e)
        nl = msg.lower()
        # Entité / contrat / import introuvable → 404 (évite un 500 trompeur)
        is_not_found = (
            msg.startswith("Import non trouvé")
            or (
                msg.startswith("Client ")
                and ("non trouvé" in msg or "non trouve" in nl)
            )
            or (
                msg.startswith("Groupe ")
                and ("non trouvé" in msg or "non trouve" in nl)
            )
            or (
                msg.startswith("Contrat ")
                and ("non trouvé" in msg or "non trouve" in nl)
            )
        )
        if is_not_found:
            raise HTTPException(status_code=404, detail=msg)
        raise HTTPException(status_code=500, detail=msg)
    except RuntimeError as e:
        # Ex. xhtml2pdf non installé (requirements incomplet sur le poste)
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        import traceback
        print(f"Erreur lors de la generation du PDF: {e}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur lors de la generation du PDF: {str(e)}")


@router.post("/imports/{import_id}/exports/pdf-drive")
async def export_all_pdfs_to_drive(
    import_id: str,
    body: BulkPdfDriveExportBody = Body(...),
    session: Session = Depends(get_session),
):
    """
    Exporte tous les rapports PDF (clients + groupes) dans Drive (`rfa <année>`)
    et génère une Google Sheet de pilotage avec :
    code union, nom client, groupe, type contrat, lien PDF, montant HT/TTC, cases Envoyer/Payer.
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404,
            detail=(
                f"Import non trouve (ID: {import_id}). Les imports sont stockes en memoire "
                f"et peuvent etre perdus apres un redemarrage du serveur. Imports disponibles: {len(available_imports)}"
            ),
        )

    if not body.include_clients and not body.include_groups:
        raise HTTPException(status_code=400, detail="Aucun export demandé (clients/groupes tous désactivés).")

    try:
        cotisation_rows = session.exec(select(CotisationSetting)).all()
        result = export_all_entity_pdfs_to_drive(
            import_id=import_id,
            import_data=import_data,
            export_year=body.export_year,
            tva_rate=body.tva_rate,
            include_clients=body.include_clients,
            include_groups=body.include_groups,
            cotisations={
                "client": {
                    (c.entity_key or "").strip().upper(): {
                        "amount": float(c.amount or 0.0),
                        "facturee": bool(c.facturee),
                        "deduite": bool(c.deduite),
                    }
                    for c in cotisation_rows
                    if (c.entity_type or "").strip().lower() == "client"
                },
                "group": {
                    (c.entity_key or "").strip().upper(): {
                        "amount": float(c.amount or 0.0),
                        "facturee": bool(c.facturee),
                        "deduite": bool(c.deduite),
                    }
                    for c in cotisation_rows
                    if (c.entity_type or "").strip().lower() == "group"
                },
            },
            generate_pdfs=True,
        )
        return result
    except Exception as e:
        import traceback
        print(f"Erreur export PDF Drive: {e}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur export PDF Drive: {str(e)}")


@router.post("/imports/{import_id}/exports/sheet-drive")
async def export_pilotage_sheet_only(
    import_id: str,
    body: BulkPdfDriveExportBody = Body(...),
    session: Session = Depends(get_session),
):
    """
    Génère uniquement la feuille Google Sheets de pilotage (sans générer les PDF).
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        available_imports = list_imports()
        raise HTTPException(
            status_code=404,
            detail=(
                f"Import non trouve (ID: {import_id}). Les imports sont stockes en memoire "
                f"et peuvent etre perdus apres un redemarrage du serveur. Imports disponibles: {len(available_imports)}"
            ),
        )

    if not body.include_clients and not body.include_groups:
        raise HTTPException(status_code=400, detail="Aucun export demandé (clients/groupes tous désactivés).")

    try:
        cotisation_rows = session.exec(select(CotisationSetting)).all()
        result = export_all_entity_pdfs_to_drive(
            import_id=import_id,
            import_data=import_data,
            export_year=body.export_year,
            tva_rate=body.tva_rate,
            include_clients=body.include_clients,
            include_groups=body.include_groups,
            cotisations={
                "client": {
                    (c.entity_key or "").strip().upper(): {
                        "amount": float(c.amount or 0.0),
                        "facturee": bool(c.facturee),
                        "deduite": bool(c.deduite),
                    }
                    for c in cotisation_rows
                    if (c.entity_type or "").strip().lower() == "client"
                },
                "group": {
                    (c.entity_key or "").strip().upper(): {
                        "amount": float(c.amount or 0.0),
                        "facturee": bool(c.facturee),
                        "deduite": bool(c.deduite),
                    }
                    for c in cotisation_rows
                    if (c.entity_type or "").strip().lower() == "group"
                },
            },
            generate_pdfs=False,
        )
        return result
    except Exception as e:
        import traceback
        print(f"Erreur export Sheet Drive: {e}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur export Sheet Drive: {str(e)}")


# ==================== ENDPOINTS COTISATION (DB — partagé browser/Tauri/prod) ====================

def _cotisation_year_filter(year: Optional[int]):
    """
    year=2026 → cotisations 2026 uniquement.
    year=2025 ou None → legacy (year IS NULL ou year=2025) pour ne pas mélanger avec 2026.
    """
    if year is not None and int(year) >= 2026:
        return CotisationSetting.year == int(year)
    # Legacy 2025
    return (CotisationSetting.year.is_(None)) | (CotisationSetting.year == 2025)


@router.get("/cotisations")
async def list_cotisations(
    entity_type: Optional[str] = Query(None, description="'client' ou 'group' — filtre optionnel"),
    year: Optional[int] = Query(None, description="Année RFA (2025 legacy / 2026). Défaut = legacy 2025."),
    session: Session = Depends(get_session),
):
    """Retourne les cotisations enregistrées, filtrées par entity_type / year."""
    stmt = select(CotisationSetting).where(_cotisation_year_filter(year))
    if entity_type:
        stmt = stmt.where(CotisationSetting.entity_type == entity_type)
    return session.exec(stmt).all()


@router.put("/cotisations/{entity_type}/{entity_key}")
async def upsert_cotisation(
    entity_type: str,
    entity_key: str,
    body: CotisationSettingBody,
    session: Session = Depends(get_session),
):
    """Crée ou met à jour la cotisation d'un adhérent/groupe. amount <= 0 = suppression."""
    key = (entity_key or "").strip().upper()
    if not key:
        raise HTTPException(status_code=400, detail="entity_key requis")
    year = int(body.year) if body.year is not None else None
    if year is not None and year >= 2026:
        existing = session.exec(
            select(CotisationSetting).where(
                CotisationSetting.entity_key == key,
                CotisationSetting.entity_type == entity_type,
                CotisationSetting.year == year,
            )
        ).first()
    else:
        # Legacy : cibler la ligne year NULL ou 2025
        rows = session.exec(
            select(CotisationSetting).where(
                CotisationSetting.entity_key == key,
                CotisationSetting.entity_type == entity_type,
            )
        ).all()
        existing = None
        for r in rows:
            ry = getattr(r, "year", None)
            if ry is None or ry == 2025:
                existing = r
                break
    if body.amount <= 0:
        if existing:
            session.delete(existing)
            session.commit()
        return {"ok": True, "deleted": True}
    now = datetime.now()
    if existing:
        existing.amount = body.amount
        existing.facturee = body.facturee
        existing.deduite = body.deduite
        if year is not None:
            existing.year = year
        existing.updated_at = now
        session.add(existing)
    else:
        session.add(CotisationSetting(
            entity_key=key,
            entity_type=entity_type,
            amount=body.amount,
            facturee=body.facturee,
            deduite=body.deduite,
            year=year if year is not None else None,
            updated_at=now,
        ))
    session.commit()
    return {"ok": True}


@router.delete("/cotisations/{entity_type}/{entity_key}")
async def delete_cotisation(
    entity_type: str,
    entity_key: str,
    year: Optional[int] = Query(None),
    session: Session = Depends(get_session),
):
    """Supprime la cotisation d'un adhérent/groupe."""
    key = (entity_key or "").strip().upper()
    stmt = select(CotisationSetting).where(
        CotisationSetting.entity_key == key,
        CotisationSetting.entity_type == entity_type,
    )
    if year is not None and int(year) >= 2026:
        stmt = stmt.where(CotisationSetting.year == int(year))
    else:
        rows = session.exec(stmt).all()
        existing = None
        for r in rows:
            ry = getattr(r, "year", None)
            if ry is None or ry == 2025:
                existing = r
                break
        if existing:
            session.delete(existing)
            session.commit()
        return {"ok": True}
    existing = session.exec(stmt).first()
    if existing:
        session.delete(existing)
        session.commit()
    return {"ok": True}


# ==================== ENDPOINTS BONUS EXCEPTIONNEL (DB) ====================

@router.get("/bonuses")
async def list_bonuses(
    entity_type: Optional[str] = Query(None, description="'client' ou 'group' — filtre optionnel"),
    session: Session = Depends(get_session),
):
    """Retourne tous les bonus exceptionnels enregistrés, filtrés par entity_type si précisé."""
    stmt = select(BonusSetting)
    if entity_type:
        stmt = stmt.where(BonusSetting.entity_type == entity_type)
    return session.exec(stmt).all()


@router.put("/bonuses/{entity_type}/{entity_key}")
async def upsert_bonus(
    entity_type: str,
    entity_key: str,
    body: BonusSettingBody,
    session: Session = Depends(get_session),
):
    """Crée ou met à jour le bonus exceptionnel d'un adhérent/groupe. amount <= 0 = suppression."""
    key = (entity_key or "").strip().upper()
    if not key:
        raise HTTPException(status_code=400, detail="entity_key requis")
    existing = session.exec(
        select(BonusSetting).where(
            BonusSetting.entity_key == key,
            BonusSetting.entity_type == entity_type,
        )
    ).first()
    if body.amount <= 0:
        if existing:
            session.delete(existing)
            session.commit()
        return {"ok": True, "deleted": True}
    now = datetime.now()
    designation = (body.designation or "").strip() or "Bonus exceptionnel — accord direction"
    if existing:
        existing.amount = body.amount
        existing.designation = designation
        existing.updated_at = now
        session.add(existing)
    else:
        session.add(BonusSetting(
            entity_key=key,
            entity_type=entity_type,
            amount=body.amount,
            designation=designation,
            updated_at=now,
        ))
    session.commit()
    return {"ok": True}


@router.delete("/bonuses/{entity_type}/{entity_key}")
async def delete_bonus(
    entity_type: str,
    entity_key: str,
    session: Session = Depends(get_session),
):
    """Supprime le bonus exceptionnel d'un adhérent/groupe."""
    key = (entity_key or "").strip().upper()
    existing = session.exec(
        select(BonusSetting).where(
            BonusSetting.entity_key == key,
            BonusSetting.entity_type == entity_type,
        )
    ).first()
    if existing:
        session.delete(existing)
        session.commit()
    return {"ok": True}


# ==================== ENDPOINTS CONTRATS ====================

@router.get("/contracts")
async def list_contracts(session: Session = Depends(get_session)):
    """Liste tous les contrats."""
    statement = select(Contract).order_by(Contract.is_default.desc(), Contract.name)
    contracts = session.exec(statement).all()
    return contracts


@router.post("/contracts")
async def create_contract(contract: Contract, session: Session = Depends(get_session)):
    """Crée un nouveau contrat."""
    from app.models import ContractScope
    from app.services.elite_groupe import is_elite_groupe_contract, ELITE_ACTIVATION_REFUSED
    if contract.is_default and is_elite_groupe_contract(contract):
        raise HTTPException(status_code=400, detail=ELITE_ACTIVATION_REFUSED)
    # Un seul contrat par défaut par scope (Adhérent / Union)
    if contract.is_default:
        statement = select(Contract).where(
            Contract.is_default == True,
            Contract.scope == contract.scope,
        )
        existing_default = session.exec(statement).first()
        if existing_default:
            existing_default.is_default = False
            session.add(existing_default)
    
    session.add(contract)
    session.commit()
    session.refresh(contract)
    return contract


@router.get("/contracts/{contract_id}")
async def get_contract(contract_id: int, session: Session = Depends(get_session)):
    """Récupère un contrat par ID."""
    contract = session.get(Contract, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contrat non trouvé")
    return contract


@router.put("/contracts/{contract_id}")
async def update_contract(contract_id: int, contract_update: Contract, session: Session = Depends(get_session)):
    """Met à jour un contrat."""
    contract = session.get(Contract, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contrat non trouvé")

    from app.services.elite_groupe import is_elite_groupe_contract, ELITE_ACTIVATION_REFUSED
    if contract_update.is_default and is_elite_groupe_contract(contract):
        raise HTTPException(status_code=400, detail=ELITE_ACTIVATION_REFUSED)
    
    from app.models import ContractScope
    # Un seul contrat par défaut par scope
    if contract_update.is_default and not contract.is_default:
        statement = select(Contract).where(
            Contract.is_default == True,
            Contract.scope == contract_update.scope,
        )
        existing_default = session.exec(statement).first()
        if existing_default:
            existing_default.is_default = False
            session.add(existing_default)
    
    contract.name = contract_update.name
    contract.description = contract_update.description
    # Persister le scope (normaliser string -> enum au cas où le client envoie une chaîne)
    scope_val = getattr(contract_update, "scope", None)
    if scope_val is not None:
        if isinstance(scope_val, str):
            try:
                contract.scope = ContractScope[scope_val.upper()]
            except KeyError:
                pass  # garder la valeur existante
        else:
            contract.scope = scope_val
    contract.marketing_rules = contract_update.marketing_rules
    if hasattr(contract_update, "use_combined_global_rate"):
        contract.use_combined_global_rate = contract_update.use_combined_global_rate
    if hasattr(contract_update, "level_baremes"):
        contract.level_baremes = contract_update.level_baremes
    contract.is_default = contract_update.is_default
    contract.is_active = contract_update.is_active
    contract.updated_at = datetime.now()
    
    session.add(contract)
    session.commit()
    session.refresh(contract)
    return contract


@router.put("/contracts/{contract_id}/set-default")
async def set_default_contract(contract_id: int, session: Session = Depends(get_session)):
    """Définit un contrat comme défaut (un défaut par scope : un pour Adhérent, un pour Union/DAF)."""
    contract = session.get(Contract, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contrat non trouvé")

    from app.services.elite_groupe import is_elite_groupe_contract, ELITE_ACTIVATION_REFUSED
    if is_elite_groupe_contract(contract):
        raise HTTPException(status_code=400, detail=ELITE_ACTIVATION_REFUSED)
    
    # Désactiver les autres par défaut du même scope uniquement
    from app.models import ContractScope
    statement = select(Contract).where(
        Contract.is_default == True,
        Contract.scope == contract.scope,
    )
    existing_defaults = session.exec(statement).all()
    for c in existing_defaults:
        c.is_default = False
        session.add(c)
    
    contract.is_default = True
    session.add(contract)
    session.commit()
    session.refresh(contract)
    return contract


@router.put("/contracts/{contract_id}/toggle-active")
async def toggle_active_contract(contract_id: int, session: Session = Depends(get_session)):
    """Active/désactive un contrat."""
    contract = session.get(Contract, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contrat non trouvé")
    
    contract.is_active = not contract.is_active
    contract.updated_at = datetime.now()
    
    session.add(contract)
    session.commit()
    session.refresh(contract)
    return contract


@router.post("/contracts/{contract_id}/duplicate")
async def duplicate_contract(contract_id: int, session: Session = Depends(get_session)):
    """Duplique un contrat avec toutes ses règles."""
    contract = session.get(Contract, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contrat non trouvé")
    
    # Créer le nouveau contrat
    new_contract = Contract(
        name=f"{contract.name} (copie)",
        description=contract.description,
        scope=contract.scope,
        is_default=False,
        is_active=True,
        use_combined_global_rate=getattr(contract, "use_combined_global_rate", False),
        level_baremes=getattr(contract, "level_baremes", None),
        marketing_rules=getattr(contract, "marketing_rules", None),
    )
    session.add(new_contract)
    session.commit()
    session.refresh(new_contract)
    
    # Dupliquer les règles
    statement = select(ContractRule).where(ContractRule.contract_id == contract.id)
    rules = session.exec(statement).all()
    for rule in rules:
        new_rule = ContractRule(
            contract_id=new_contract.id,
            key=rule.key,
            scope=rule.scope,
            label=rule.label,
            tiers_rfa=rule.tiers_rfa,
            tiers_bonus=rule.tiers_bonus,
            tiers=rule.tiers
        )
        session.add(new_rule)
    
    session.commit()
    session.refresh(new_contract)
    return new_contract


@router.delete("/contracts/{contract_id}")
async def delete_contract(contract_id: int, session: Session = Depends(get_session)):
    """Supprime un contrat et toutes ses règles et affectations."""
    contract = session.get(Contract, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contrat non trouvé")
    
    # Vérifier si c'est le contrat par défaut
    if contract.is_default:
        raise HTTPException(
            status_code=400,
            detail="Impossible de supprimer le contrat par défaut. Définissez un autre contrat par défaut d'abord."
        )
    
    # Supprimer les affectations associées
    statement_assignments = select(ContractAssignment).where(
        ContractAssignment.contract_id == contract_id
    )
    assignments = session.exec(statement_assignments).all()
    for assignment in assignments:
        session.delete(assignment)
    
    # Supprimer les règles
    statement_rules = select(ContractRule).where(
        ContractRule.contract_id == contract_id
    )
    rules = session.exec(statement_rules).all()
    for rule in rules:
        session.delete(rule)
    
    # Supprimer le contrat
    session.delete(contract)
    session.commit()
    
    return {"message": f"Contrat '{contract.name}' supprimé avec succès"}


# ==================== ENDPOINTS RÈGLES ====================

@router.get("/contracts/available-tri-fields")
async def get_available_tri_fields():
    """Retourne la liste de toutes les clés tri-partites connues (key + label). Permet à l'éditeur de contrat d'afficher toutes les colonnes, y compris celles sans règle."""
    from app.core.fields import get_editor_tri_fields, get_field_by_key
    result = []
    for key in get_editor_tri_fields():
        _, label = get_field_by_key(key)
        result.append({"key": key, "label": label})
    return result


@router.get("/contracts/{contract_id}/rules")
async def get_contract_rules(contract_id: int, session: Session = Depends(get_session)):
    """Récupère toutes les règles d'un contrat."""
    contract = session.get(Contract, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contrat non trouvé")
    
    statement = select(ContractRule).where(ContractRule.contract_id == contract_id)
    rules = session.exec(statement).all()
    return rules


@router.put("/contracts/{contract_id}/rules/{rule_id}")
async def update_contract_rule(
    contract_id: int,
    rule_id: int,
    rule_update: ContractRule,
    session: Session = Depends(get_session)
):
    """Met à jour une règle de contrat."""
    rule = session.get(ContractRule, rule_id)
    if not rule or rule.contract_id != contract_id:
        raise HTTPException(status_code=404, detail="Règle non trouvée")
    
    rule.label = rule_update.label
    rule.tiers_rfa = rule_update.tiers_rfa
    rule.tiers_bonus = rule_update.tiers_bonus
    rule.tiers = rule_update.tiers
    rule.updated_at = datetime.now()
    
    session.add(rule)
    session.commit()
    session.refresh(rule)
    return rule


@router.post("/contracts/{contract_id}/rules")
async def create_contract_rule(
    contract_id: int,
    body: dict,
    session: Session = Depends(get_session)
):
    """Crée une nouvelle règle de contrat (ex: pour une tri-partite non encore configurée)."""
    contract = session.get(Contract, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contrat non trouvé")
    key = body.get("key")
    label = body.get("label", key or "")
    scope_str = body.get("scope", "TRI")
    try:
        scope = RuleScope[scope_str]
    except KeyError:
        scope = RuleScope.TRI
    # Vérifier qu'une règle avec cette clé n'existe pas déjà
    statement = select(ContractRule).where(
        ContractRule.contract_id == contract_id,
        ContractRule.key == key
    )
    if session.exec(statement).first():
        raise HTTPException(status_code=400, detail=f"Une règle pour '{key}' existe déjà")
    from app.core.fields import get_editor_tri_fields, get_field_by_key
    if scope == RuleScope.TRI and key not in get_editor_tri_fields():
        raise HTTPException(status_code=400, detail=f"Clé tri-partite inconnue: {key}")
    if scope == RuleScope.TRI:
        _, label = get_field_by_key(key)
    tiers = body.get("tiers")
    if tiers is None and scope == RuleScope.TRI:
        tiers = []
    tiers_rfa = body.get("tiers_rfa")
    tiers_bonus = body.get("tiers_bonus")
    rule = ContractRule(
        contract_id=contract_id,
        key=key,
        scope=scope,
        label=label,
        tiers=json.dumps(tiers) if isinstance(tiers, list) else tiers,
        tiers_rfa=json.dumps(tiers_rfa) if isinstance(tiers_rfa, list) else tiers_rfa,
        tiers_bonus=json.dumps(tiers_bonus) if isinstance(tiers_bonus, list) else tiers_bonus,
    )
    session.add(rule)
    session.commit()
    session.refresh(rule)
    return rule


# ==================== ENDPOINTS AFFECTATIONS ====================

@router.get("/assignments")
async def list_assignments(session: Session = Depends(get_session)):
    """Liste toutes les affectations."""
    statement = select(ContractAssignment).order_by(ContractAssignment.target_type, ContractAssignment.target_value)
    assignments = session.exec(statement).all()
    return assignments


@router.post("/assignments")
async def create_assignment(assignment: ContractAssignment, session: Session = Depends(get_session)):
    """Crée une nouvelle affectation."""
    from app.services.elite_groupe import is_elite_groupe_contract, ELITE_ACTIVATION_REFUSED
    linked = session.get(Contract, assignment.contract_id)
    if linked and is_elite_groupe_contract(linked):
        raise HTTPException(status_code=400, detail=ELITE_ACTIVATION_REFUSED)
    # Normaliser la valeur (trim + uppercase pour cohérence)
    normalized_value = assignment.target_value.strip().upper()
    
    # Vérifier unicité (target_type + target_value normalisé)
    statement = select(ContractAssignment).where(
        ContractAssignment.target_type == assignment.target_type
    )
    all_assignments = session.exec(statement).all()
    for existing in all_assignments:
        if existing.target_value.strip().upper() == normalized_value:
            raise HTTPException(
                status_code=400,
                detail=f"Une affectation existe déjà pour {assignment.target_type.value}={normalized_value}"
            )
    
    # Stocker la valeur normalisée
    assignment.target_value = normalized_value
    
    # Définir la priorité automatiquement
    if assignment.target_type == TargetType.CODE_UNION:
        assignment.priority = 100
    else:
        assignment.priority = 50
    
    from app.database import ensure_sequence_sync
    ensure_sequence_sync("contractassignment", session)
    session.add(assignment)
    session.commit()
    session.refresh(assignment)
    return assignment


@router.delete("/assignments/{assignment_id}")
async def delete_assignment(assignment_id: int, session: Session = Depends(get_session)):
    """Supprime une affectation."""
    assignment = session.get(ContractAssignment, assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Affectation non trouvée")
    
    session.delete(assignment)
    session.commit()
    return {"message": "Affectation supprimée"}


# ==================== ENDPOINTS OVERRIDES (Taux personnalises par client) ====================

@router.get("/overrides")
async def list_overrides(
    target_type: Optional[str] = Query(None, description="Filtrer par type (CODE_UNION ou GROUPE_CLIENT)"),
    target_value: Optional[str] = Query(None, description="Filtrer par valeur cible"),
    session: Session = Depends(get_session)
):
    """Liste tous les overrides, optionnellement filtres par target_type et target_value."""
    statement = select(ContractOverride)
    
    if target_type:
        try:
            target_type_enum = TargetType(target_type)
            statement = statement.where(ContractOverride.target_type == target_type_enum)
        except ValueError:
            pass  # Type invalide, ignorer le filtre
    
    if target_value:
        normalized = target_value.strip().upper()
        statement = statement.where(ContractOverride.target_value == normalized)
    
    statement = statement.order_by(ContractOverride.target_type, ContractOverride.target_value, ContractOverride.field_key)
    
    overrides = session.exec(statement).all()
    return overrides


@router.get("/overrides/entity/{target_type}/{target_value}")
async def get_entity_overrides(target_type: str, target_value: str, session: Session = Depends(get_session)):
    """Recupere tous les overrides pour une entite (client ou groupe)."""
    normalized = target_value.strip().upper()
    
    try:
        target_type_enum = TargetType(target_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"target_type invalide: {target_type}. Utiliser CODE_UNION ou GROUPE_CLIENT")
    
    statement = select(ContractOverride).where(
        ContractOverride.target_type == target_type_enum,
        ContractOverride.target_value == normalized
    ).order_by(ContractOverride.field_key)
    
    overrides = session.exec(statement).all()
    return overrides


@router.post("/overrides")
async def create_override(override: ContractOverride, session: Session = Depends(get_session)):
    """Cree un nouvel override de taux pour un client ou groupe."""
    # Normaliser la valeur cible
    normalized_value = override.target_value.strip().upper()
    
    # Verifier si un override existe deja pour cette combinaison
    statement = select(ContractOverride).where(
        ContractOverride.target_type == override.target_type,
        ContractOverride.target_value == normalized_value,
        ContractOverride.field_key == override.field_key,
        ContractOverride.tier_type == override.tier_type
    )
    existing = session.exec(statement).first()
    
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Un override existe deja pour {override.target_type.value}/{normalized_value} / {override.field_key} / {override.tier_type.value}. Utilisez PUT pour le mettre a jour."
        )
    
    # Valider le JSON des tiers
    try:
        import json
        tiers = json.loads(override.custom_tiers)
        if not isinstance(tiers, list):
            raise ValueError("custom_tiers doit etre un tableau")
        for tier in tiers:
            if "min" not in tier or "rate" not in tier:
                raise ValueError("Chaque tier doit avoir 'min' et 'rate'")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="custom_tiers doit etre un JSON valide")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    
    # Creer l'override
    override.target_value = normalized_value
    session.add(override)
    session.commit()
    session.refresh(override)
    return override


@router.put("/overrides/{override_id}")
async def update_override(
    override_id: int,
    override_update: ContractOverride,
    session: Session = Depends(get_session)
):
    """Met a jour un override existant."""
    override = session.get(ContractOverride, override_id)
    if not override:
        raise HTTPException(status_code=404, detail="Override non trouve")
    
    # Valider le JSON des tiers
    try:
        import json
        tiers = json.loads(override_update.custom_tiers)
        if not isinstance(tiers, list):
            raise ValueError("custom_tiers doit etre un tableau")
        for tier in tiers:
            if "min" not in tier or "rate" not in tier:
                raise ValueError("Chaque tier doit avoir 'min' et 'rate'")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="custom_tiers doit etre un JSON valide")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    
    # Mettre a jour
    override.custom_tiers = override_update.custom_tiers
    override.is_active = override_update.is_active
    override.updated_at = datetime.now()
    
    session.add(override)
    session.commit()
    session.refresh(override)
    return override


@router.delete("/overrides/{override_id}")
async def delete_override(override_id: int, session: Session = Depends(get_session)):
    """Supprime un override."""
    override = session.get(ContractOverride, override_id)
    if not override:
        raise HTTPException(status_code=404, detail="Override non trouve")
    
    session.delete(override)
    session.commit()
    return {"message": "Override supprime avec succes"}


@router.delete("/overrides/entity/{target_type}/{target_value}")
async def delete_all_entity_overrides(target_type: str, target_value: str, session: Session = Depends(get_session)):
    """Supprime tous les overrides d'une entite (client ou groupe)."""
    normalized = target_value.strip().upper()
    
    try:
        target_type_enum = TargetType(target_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"target_type invalide: {target_type}. Utiliser CODE_UNION ou GROUPE_CLIENT")
    
    statement = select(ContractOverride).where(
        ContractOverride.target_type == target_type_enum,
        ContractOverride.target_value == normalized
    )
    overrides = session.exec(statement).all()
    
    count = len(overrides)
    for override in overrides:
        session.delete(override)
    
    session.commit()
    return {"message": f"{count} override(s) supprime(s) pour {target_type}/{normalized}"}


# ==================== ENDPOINTS PUBLICITES ====================

@router.get("/ads", response_model=List[AdResponse])
async def list_ads(
    active_only: bool = Query(True, description="Ne retourner que les annonces actives et dans la periode"),
    session: Session = Depends(get_session)
):
    """Liste des annonces (logos/promo)."""
    statement = select(Ad)
    if active_only:
        now = datetime.now()
        statement = statement.where(
            Ad.is_active == True,
            (Ad.start_at == None) | (Ad.start_at <= now),
            (Ad.end_at == None) | (Ad.end_at >= now)
        )
    statement = statement.order_by(Ad.sort_order, Ad.created_at.desc())
    ads = session.exec(statement).all()
    return ads


@router.post("/ads", response_model=AdResponse)
async def create_ad(ad: AdCreate, session: Session = Depends(get_session)):
    """Cree une annonce."""
    ad_model = Ad(**ad.dict())
    ad_model.created_at = datetime.now()
    ad_model.updated_at = datetime.now()
    session.add(ad_model)
    session.commit()
    session.refresh(ad_model)
    return ad_model


@router.put("/ads/{ad_id}", response_model=AdResponse)
async def update_ad(ad_id: int, ad_update: AdUpdate, session: Session = Depends(get_session)):
    """Met a jour une annonce."""
    ad = session.get(Ad, ad_id)
    if not ad:
        raise HTTPException(status_code=404, detail="Annonce non trouvee")
    data = ad_update.dict(exclude_unset=True)
    for key, value in data.items():
        setattr(ad, key, value)
    ad.updated_at = datetime.now()
    session.add(ad)
    session.commit()
    session.refresh(ad)
    return ad


@router.delete("/ads/{ad_id}")
async def delete_ad(ad_id: int, session: Session = Depends(get_session)):
    """Supprime une annonce."""
    ad = session.get(Ad, ad_id)
    if not ad:
        raise HTTPException(status_code=404, detail="Annonce non trouvee")
    session.delete(ad)
    session.commit()
    return {"message": "Annonce supprimee"}


# ==================== IMPORT JSON ====================

@router.post("/contracts/import-json")
async def import_contracts_json(
    mode: str = Query("merge", description="Mode: 'merge' ou 'replace'"),
    file: Optional[UploadFile] = File(None),
    body: Optional[str] = None,
    session: Session = Depends(get_session)
):
    """
    Importe des contrats depuis un fichier JSON ou un body JSON.
    
    - file: Fichier JSON (multipart/form-data)
    - body: JSON direct (application/json)
    - mode: "merge" (met à jour) ou "replace" (remplace)
    """
    from app.services.contract_json_importer import import_contracts_from_json
    
    if mode not in ["merge", "replace"]:
        raise HTTPException(status_code=400, detail="mode doit être 'merge' ou 'replace'")
    
    json_data = None
    
    if file:
        # Lire depuis le fichier uploadé
        content = await file.read()
        try:
            json_data = json.loads(content.decode('utf-8'))
        except json.JSONDecodeError as e:
            raise HTTPException(status_code=400, detail=f"JSON invalide: {str(e)}")
    elif body:
        # Lire depuis le body
        try:
            json_data = json.loads(body)
        except json.JSONDecodeError as e:
            raise HTTPException(status_code=400, detail=f"JSON invalide: {str(e)}")
    else:
        raise HTTPException(status_code=400, detail="Fournir soit 'file' soit 'body' JSON")
    
    try:
        result = import_contracts_from_json(json_data, mode=mode, session=session)
        return {
            "message": "Import terminé",
            "imported": result["imported"],
            "updated": result["updated"],
            "errors": result["errors"]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur lors de l'import: {str(e)}")


# ==================== AUTH ====================

def decode_token(token: str) -> Optional[int]:
    """Décode un token simple et retourne l'user_id."""
    try:
        decoded = base64.b64decode(token).decode()
        user_id_str, timestamp = decoded.split(":")
        return int(user_id_str)
    except Exception:
        return None


def get_current_user(
    authorization: Optional[str] = Header(None),
    session: Session = Depends(get_session)
) -> Optional[User]:
    """Récupère l'utilisateur courant depuis le token."""
    if not authorization:
        return None
    
    # Format: "Bearer <token>"
    if not authorization.startswith("Bearer "):
        return None
    
    token = authorization[7:]
    user_id = decode_token(token)
    if not user_id:
        return None
    
    user = session.get(User, user_id)
    if not user or not user.is_active:
        return None
    
    return user


def require_admin(user: Optional[User] = Depends(get_current_user)) -> User:
    """Vérifie que l'utilisateur est un admin."""
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Accès réservé aux administrateurs")
    return user


def require_staff(user: Optional[User] = Depends(get_current_user)) -> User:
    """Autorise ADMIN et COMMERCIAL."""
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")
    if user.role not in (UserRole.ADMIN, UserRole.COMMERCIAL):
        raise HTTPException(status_code=403, detail="Accès réservé à l'équipe commerciale")
    return user


def require_staff_or_adherent(user: Optional[User] = Depends(get_current_user)) -> User:
    """Autorise ADMIN, COMMERCIAL et ADHERENT."""
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")
    if user.role not in (UserRole.ADMIN, UserRole.COMMERCIAL, UserRole.ADHERENT):
        raise HTTPException(status_code=403, detail="Accès non autorisé")
    return user


# ==================== CONTRAT GROUPE ÉLITE 2026 ====================

@router.get("/elite/overview")
async def elite_overview(
    session: Session = Depends(get_session),
    user: User = Depends(require_admin),
):
    """Barème, simulations et groupes du Contrat Élite. Lecture seule."""
    from app.services.elite_groupe_store import build_overview
    return build_overview(session)


@router.get("/elite/groupes")
async def elite_groupes(
    session: Session = Depends(get_session),
    user: User = Depends(require_admin),
):
    """Groupes rattachés. Vide tant que le script SQL n'a inséré personne."""
    from app.services.elite_groupe_store import build_overview
    overview = build_overview(session)
    return {
        "groupes": overview["groupes"],
        "message": overview["groupes_message"],
        "schema_ready": overview["schema_ready"],
        "assignment_count": overview["assignment_count"],
    }


# ==================== FUSIONS DE COMPTES (changement de Kbis) ====================

@router.get("/rfa-fusions")
async def list_rfa_fusions(
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """Liste les fusions de codes Union (CA additionné, un seul contrat)."""
    from app.services.rfa_fusion import list_fusions
    return list_fusions(session)


@router.post("/rfa-fusions")
async def create_rfa_fusion(
    payload: Dict[str, Any] = Body(...),
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """Crée une fusion : au moins deux codes, un contrat."""
    from app.services.rfa_fusion import create_fusion
    try:
        return create_fusion(
            session,
            label=str(payload.get("label") or ""),
            contract_id=int(payload.get("contract_id")),
            codes=payload.get("codes"),
        )
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e) or "Fusion invalide")


@router.patch("/rfa-fusions/{fusion_id}")
async def update_rfa_fusion(
    fusion_id: int,
    payload: Dict[str, Any] = Body(...),
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """Met à jour le nom, le contrat ou les comptes d'une fusion."""
    from app.services.rfa_fusion import update_fusion
    try:
        return update_fusion(
            session,
            fusion_id,
            label=payload.get("label") if "label" in payload else None,
            contract_id=int(payload["contract_id"]) if payload.get("contract_id") is not None else None,
            codes=payload.get("codes") if "codes" in payload else None,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Fusion introuvable")
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e) or "Fusion invalide")


@router.delete("/rfa-fusions/{fusion_id}")
async def delete_rfa_fusion(
    fusion_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    from app.services.rfa_fusion import delete_fusion
    try:
        delete_fusion(session, fusion_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Fusion introuvable")
    return {"message": "Fusion supprimée"}


def _assert_contract_pdf_access(
    user: User,
    *,
    mode: str,
    entity_id: str,
) -> None:
    """Un adhérent ne peut consulter que son propre code Union / groupe lié."""
    if user.role != UserRole.ADHERENT:
        return
    eid = (entity_id or "").strip().upper()
    linked_code = (user.linked_code_union or "").strip().upper()
    linked_groupe = (user.linked_groupe or "").strip().upper()
    if mode == "client" and linked_code and eid == linked_code:
        return
    if mode == "group" and linked_groupe and eid == linked_groupe:
        return
    raise HTTPException(
        status_code=403,
        detail="Accès limité à votre propre contrat",
    )


# ==================== PDF CONTRAT / ANNEXE (espace commercial + adhérent) ====================

@router.get("/commercial/contract-pdf/meta")
async def get_commercial_contract_pdf_meta(
    mode: str = Query(..., pattern="^(client|group)$"),
    id: str = Query(..., min_length=1, description="code_union ou groupe_client"),
    groupe_client: Optional[str] = Query(None, description="Groupe du client (mode=client)"),
    session: Session = Depends(get_session),
    user: User = Depends(require_staff_or_adherent),
):
    """Indique si un PDF de contrat/annexe est disponible pour l'entité."""
    from app.services.contract_pdf import resolve_contract_pdf

    _assert_contract_pdf_access(user, mode=mode, entity_id=id)
    info = resolve_contract_pdf(
        session,
        mode=mode,
        entity_id=id,
        groupe_client=groupe_client,
    )
    return {
        "available": info.available,
        "kind": info.kind,
        "label": info.label,
        "contract_name": info.contract_name,
        "filename": info.filename,
        "reason": info.reason,
    }


@router.get("/commercial/contract-pdf")
async def get_commercial_contract_pdf(
    mode: str = Query(..., pattern="^(client|group)$"),
    id: str = Query(..., min_length=1, description="code_union ou groupe_client"),
    groupe_client: Optional[str] = Query(None, description="Groupe du client (mode=client)"),
    session: Session = Depends(get_session),
    user: User = Depends(require_staff_or_adherent),
):
    """Télécharge le PDF de contrat / annexe rémunération applicable (année 2026)."""
    from app.services.contract_pdf import resolve_contract_pdf

    _assert_contract_pdf_access(user, mode=mode, entity_id=id)
    info = resolve_contract_pdf(
        session,
        mode=mode,
        entity_id=id,
        groupe_client=groupe_client,
    )
    if not info.available or not info.path or not info.path.is_file():
        raise HTTPException(
            status_code=404,
            detail=info.reason or "PDF de contrat indisponible pour cette entité",
        )

    download_name = info.filename
    if info.kind == "special":
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", (info.contract_name or id).strip())[:60]
        download_name = f"Annexe_{safe}.pdf"
    elif info.kind == "standard":
        download_name = "Contrat_Adherents_2026_Annexe_Remuneration.pdf"

    return FileResponse(
        path=str(info.path),
        media_type="application/pdf",
        filename=download_name,
        content_disposition_type="inline",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )


@router.post("/auth/login", response_model=LoginResponse)
async def login(
    request: LoginRequest,
    session: Session = Depends(get_session),
    x_rfa_client: Optional[str] = Header(default=None),
    user_agent: Optional[str] = Header(default=None),
):
    """Connexion utilisateur."""
    try:
        statement = select(User).where(User.username == request.username)
        user = session.exec(statement).first()

        if not user or not verify_password(request.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Identifiants incorrects")

        if not user.is_active:
            raise HTTPException(status_code=403, detail="Compte désactivé")

        # last_login d'abord, puis une ligne du journal dans la même session.
        # X-Rfa-Client vaut web (site admin) ou mobile (PWA). Sans cet en-tête,
        # on ne journalise pas : un vieux client ne doit pas être classé au hasard.
        logged_at = datetime.now(timezone.utc)
        user.last_login = logged_at
        session.add(user)
        session.flush()
        record_login_event(
            session,
            user_id=user.id,
            channel=x_rfa_client,
            user_agent=user_agent,
            logged_at=logged_at,
        )
        session.commit()
        session.refresh(user)

        # Générer un token simple
        token_data = f"{user.id}:{datetime.now().timestamp()}"
        token = base64.b64encode(token_data.encode()).decode()

        return LoginResponse(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=_user_role_str(user),
            linked_code_union=user.linked_code_union,
            linked_groupe=user.linked_groupe,
            avatar_url=user.avatar_url,
            token=token,
            **_user_scope_fields(user),
        )
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Erreur serveur: {str(e)}")


def _user_role_str(user) -> str:
    """Retourne le rôle sous forme de chaîne, même si enum ou valeur inattendue."""
    r = getattr(user, "role", None)
    if r is None:
        return "ADHERENT"
    return getattr(r, "value", None) or str(r)


def _user_scope_fields(user) -> dict:
    from app.services.commercial_scope import has_network_full_access, resolve_commercial_scope

    return {
        "network_full_access": has_network_full_access(user),
        "commercial_scope": resolve_commercial_scope(user),
    }


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=_user_role_str(user),
        linked_code_union=user.linked_code_union,
        linked_groupe=user.linked_groupe,
        avatar_url=user.avatar_url,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login=user.last_login,
        **_user_scope_fields(user),
    )


@router.get("/auth/me", response_model=UserResponse)
async def get_me(user: User = Depends(get_current_user)):
    """Récupère l'utilisateur courant."""
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")

    return UserResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=_user_role_str(user),
        linked_code_union=user.linked_code_union,
        linked_groupe=user.linked_groupe,
        avatar_url=user.avatar_url,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login=user.last_login,
        **_user_scope_fields(user),
    )


@router.post("/auth/logout")
async def logout():
    """Déconnexion (côté client, invalider le token)."""
    return {"message": "Déconnecté"}


# ==================== USERS (Admin only) ====================

@router.get("/users", response_model=List[UserResponse])
async def list_users(admin: User = Depends(require_admin), session: Session = Depends(get_session)):
    """Liste tous les utilisateurs (admin only)."""
    statement = select(User).order_by(User.role, User.username)
    users = session.exec(statement).all()
    return [_to_user_response(u) for u in users]


@router.get("/users/login-activity", response_model=LoginActivityResponse)
async def get_login_activity(
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
    recent_limit: int = Query(20, ge=1, le=50),
):
    """Connexions web et mobile par utilisateur (admin only). Lecture seule."""
    return LoginActivityResponse(
        users=list_login_activity(session, recent_limit=recent_limit)
    )


@router.post("/users", response_model=UserResponse)
async def create_user(
    user_data: UserCreate,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session)
):
    """Crée un nouvel utilisateur (admin only)."""
    # Vérifier que le username n'existe pas
    statement = select(User).where(User.username == user_data.username)
    existing = session.exec(statement).first()
    if existing:
        raise HTTPException(status_code=400, detail="Ce nom d'utilisateur existe déjà")
    
    # Valider le rôle
    try:
        role = UserRole(user_data.role)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Rôle invalide: {user_data.role}")
    
    user = User(
        username=user_data.username,
        password_hash=hash_password(user_data.password),
        display_name=user_data.display_name,
        role=role,
        linked_code_union=user_data.linked_code_union.upper() if user_data.linked_code_union else None,
        linked_groupe=user_data.linked_groupe.upper() if user_data.linked_groupe else None,
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    
    return _to_user_response(user)


@router.put("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    user_data: UserUpdate,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session)
):
    """Met à jour un utilisateur (admin only)."""
    user = session.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur non trouvé")

    if user_data.username is not None:
        new_username = user_data.username.strip()
        if not new_username:
            raise HTTPException(status_code=400, detail="L'identifiant ne peut pas être vide")
        if new_username != user.username:
            existing = session.exec(select(User).where(User.username == new_username)).first()
            if existing:
                raise HTTPException(status_code=400, detail="Ce nom d'utilisateur existe déjà")
            user.username = new_username

    if user_data.display_name is not None:
        user.display_name = user_data.display_name
    if user_data.password:
        user.password_hash = hash_password(user_data.password)
    if user_data.role is not None:
        try:
            user.role = UserRole(user_data.role)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Rôle invalide: {user_data.role}")
    if user_data.linked_code_union is not None:
        user.linked_code_union = user_data.linked_code_union.upper() if user_data.linked_code_union else None
    if user_data.linked_groupe is not None:
        user.linked_groupe = user_data.linked_groupe.upper() if user_data.linked_groupe else None
    if user_data.avatar_url is not None:
        user.avatar_url = user_data.avatar_url
    if user_data.is_active is not None:
        user.is_active = user_data.is_active

    rights_touch = any(
        value is not None
        for value in (
            user_data.role,
            user_data.username,
            user_data.display_name,
            user_data.is_active,
            user_data.linked_code_union,
            user_data.linked_groupe,
        )
    )
    session.add(user)
    if rights_touch:
        from app.services.network_cache import invalidate_network_cache
        invalidate_network_cache()
    session.commit()
    if rights_touch:
        from app.services.network_cache import invalidate_network_cache
        invalidate_network_cache()
    session.refresh(user)

    return _to_user_response(user)


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session)
):
    """Supprime un utilisateur (admin only)."""
    user = session.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur non trouvé")
    
    # Ne pas supprimer son propre compte
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Impossible de supprimer son propre compte")
    
    session.delete(user)
    from app.services.network_cache import invalidate_network_cache
    invalidate_network_cache()
    session.commit()
    invalidate_network_cache()
    return {"message": "Utilisateur supprimé"}


# ==================== IMAGE UPLOAD ====================

@router.post("/uploads/ads")
async def upload_ad_image(
    file: UploadFile = File(...),
    admin: User = Depends(require_admin)
):
    """Upload une image pour une annonce (admin only)."""
    allowed_types = ["image/jpeg", "image/jpg", "image/png", "image/gif", "image/webp", "image/svg+xml", "image/pjpeg"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail=f"Type non supporté: {file.content_type}")
    ext = os.path.splitext(file.filename)[1] if file.filename else ".png"
    filename = f"{uuid.uuid4().hex}{ext}"
    try:
        from app.services.supabase_storage import upload_image
        content = await file.read()
        url = upload_image(content, filename, "ads", file.content_type or "image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur upload: {str(e)}")
    return {"filename": filename, "url": url}


@router.get("/uploads/ads/{filename}")
async def get_ad_image(filename: str):
    """Récupère une image uploadée."""
    filepath = os.path.join(UPLOADS_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Image non trouvée")
    
    return FileResponse(filepath)


# ==================== AVATAR UPLOAD ====================

@router.post("/uploads/avatars")
async def upload_avatar(
    file: UploadFile = File(...),
    admin: User = Depends(require_admin)
):
    """Upload une photo de profil (admin only)."""
    allowed_types = ["image/jpeg", "image/jpg", "image/png", "image/gif", "image/webp", "image/pjpeg"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail=f"Type non supporté: {file.content_type}")
    ext = os.path.splitext(file.filename)[1] if file.filename else ".png"
    filename = f"{uuid.uuid4().hex}{ext}"
    try:
        from app.services.supabase_storage import upload_image
        content = await file.read()
        url = upload_image(content, filename, "avatars", file.content_type or "image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur upload: {str(e)}")
    return {"filename": filename, "url": url}


@router.get("/uploads/avatars/{filename}")
async def get_avatar(filename: str):
    """Récupère une photo de profil."""
    filepath = os.path.join(AVATARS_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Image non trouvée")
    
    return FileResponse(filepath)


# ==================== LOGO UPLOAD ====================

@router.post("/uploads/logos")
async def upload_logo(
    file: UploadFile = File(...),
    admin: User = Depends(require_admin)
):
    """Upload le logo de l'entreprise (admin only)."""
    allowed_types = ["image/jpeg", "image/jpg", "image/png", "image/gif", "image/webp", "image/svg+xml", "image/pjpeg"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail=f"Type non supporté: {file.content_type}")
    ext = os.path.splitext(file.filename)[1] if file.filename else ".png"
    filename = f"company_logo{ext}"
    try:
        from app.services.supabase_storage import upload_image
        content = await file.read()
        url = upload_image(content, filename, "logos", file.content_type or "image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur upload: {str(e)}")
    return {"filename": filename, "url": url}


@router.get("/uploads/logos/{filename}")
async def get_logo(filename: str):
    """Récupère le logo."""
    filepath = os.path.join(LOGOS_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Image non trouvée")
    
    return FileResponse(filepath)


# ==================== SUPPLIER LOGOS ====================

@router.get("/supplier-logos")
async def get_supplier_logos(session: Session = Depends(get_session)):
    """Liste tous les logos fournisseurs."""
    logos = session.exec(select(SupplierLogo).order_by(SupplierLogo.supplier_key)).all()
    return [
        {
            "id": logo.id,
            "supplier_key": logo.supplier_key,
            "supplier_name": logo.supplier_name,
            "image_url": logo.image_url,
            "is_active": logo.is_active,
        }
        for logo in logos
    ]


@router.post("/supplier-logos")
async def create_supplier_logo(
    supplier_key: str = Form(...),
    supplier_name: str = Form(...),
    file: UploadFile = File(...),
    session: Session = Depends(get_session)
):
    """Upload un logo fournisseur."""
    # Verifier si le supplier_key existe deja
    existing = session.exec(
        select(SupplierLogo).where(SupplierLogo.supplier_key == supplier_key.upper())
    ).first()
    
    # Sauvegarder l'image (Supabase Storage sur Vercel, disque en local)
    ext = os.path.splitext(file.filename)[1] or ".png"
    filename = f"{supplier_key.upper()}{ext}"
    content = await file.read()
    try:
        from app.services.supabase_storage import upload_image
        image_url = upload_image(content, filename, "supplier_logos", file.content_type or "image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur upload: {str(e)}")
    
    if existing:
        existing.supplier_name = supplier_name
        existing.image_url = image_url
        existing.updated_at = datetime.now()
        session.add(existing)
        session.commit()
        session.refresh(existing)
        return {"id": existing.id, "supplier_key": existing.supplier_key, "supplier_name": existing.supplier_name, "image_url": existing.image_url, "is_active": existing.is_active}
    else:
        logo = SupplierLogo(
            supplier_key=supplier_key.upper(),
            supplier_name=supplier_name,
            image_url=image_url,
            is_active=True
        )
        session.add(logo)
        session.commit()
        session.refresh(logo)
        return {"id": logo.id, "supplier_key": logo.supplier_key, "supplier_name": logo.supplier_name, "image_url": logo.image_url, "is_active": logo.is_active}


@router.delete("/supplier-logos/{logo_id}")
async def delete_supplier_logo(logo_id: int, session: Session = Depends(get_session)):
    """Supprime un logo fournisseur."""
    logo = session.get(SupplierLogo, logo_id)
    if not logo:
        raise HTTPException(status_code=404, detail="Logo non trouve")
    
    # Supprimer le fichier
    if logo.image_url:
        filename = logo.image_url.split("/")[-1]
        filepath = os.path.join(SUPPLIER_LOGOS_DIR, filename)
        if os.path.exists(filepath):
            os.remove(filepath)
    
    session.delete(logo)
    session.commit()
    return {"ok": True}


@router.get("/uploads/supplier-logos/{filename}")
async def get_supplier_logo_file(filename: str):
    """Sert un fichier logo fournisseur."""
    filepath = os.path.join(SUPPLIER_LOGOS_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Image non trouvee")
    return FileResponse(filepath)


# ==================== SETTINGS ====================

@router.get("/settings/{key}")
async def get_setting(key: str, session: Session = Depends(get_session)):
    """Récupère un paramètre."""
    statement = select(AppSettings).where(AppSettings.key == key)
    setting = session.exec(statement).first()
    if not setting:
        return {"key": key, "value": None}
    return {"key": setting.key, "value": setting.value}


@router.put("/settings/{key}")
async def set_setting(
    key: str,
    value: str = Query(...),
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session)
):
    """Met à jour un paramètre (admin only)."""
    statement = select(AppSettings).where(AppSettings.key == key)
    setting = session.exec(statement).first()
    
    if setting:
        setting.value = value
        setting.updated_at = datetime.now()
    else:
        setting = AppSettings(key=key, value=value)
    
    session.add(setting)
    session.commit()
    session.refresh(setting)
    
    return {"key": setting.key, "value": setting.value}


@router.get("/settings")
async def list_settings(session: Session = Depends(get_session)):
    """Liste tous les paramètres."""
    statement = select(AppSettings)
    settings = session.exec(statement).all()
    return {s.key: s.value for s in settings}


# ==================== TEST IMPORT BRUT (ISOLÉ - NE MODIFIE PAS LE CODE EXISTANT) ====================

@router.post("/test/upload-raw")
async def test_upload_raw(file: UploadFile = File(...), year_filter: Optional[int] = None):
    """
    TEST UNIQUEMENT - Analyse un fichier brut sans rien sauvegarder.
    Ce endpoint est complètement isolé et ne modifie pas le code existant.
    Retourne un rapport détaillé de validation.
    """
    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(status_code=400, detail="Le fichier doit être un .xlsx ou .xls")
    
    tmp_path = None
    try:
        # Sauvegarder temporairement
        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name
        
        # Importer le service de test (isolé)
        from app.services.test_raw_import import (
            detect_file_format,
            load_excel_raw,
            validate_rules,
            calculate_rfa_from_raw,
            generate_validation_report
        )
        import pandas as pd
        
        # Détecter le format
        df = pd.read_excel(tmp_path, engine='openpyxl')
        raw_columns = list(df.columns)
        file_format = detect_file_format(raw_columns)
        
        if file_format == "large":
            # C'est un fichier FORMAT LARGE (déjà calculé par AppScript)
            # Utiliser le système existant pour le lire
            from app.services.excel_import import load_excel
            
            data, raw_columns_loaded, column_mapping = load_excel(tmp_path)
            
            # Générer un rapport pour format large
            report = {
                "file_format": "large",
                "message": "Fichier FORMAT LARGE détecté (déjà calculé par AppScript)",
                "summary": {
                    "total_lignes_brutes": len(data),
                    "colonnes_reconnues": len(column_mapping),
                    "colonnes_totales": len(raw_columns),
                },
                "columns_validation": {
                    "mapped_columns": column_mapping,
                    "all_raw_columns": raw_columns,
                    "columns_diagnostic": [
                        {
                            "field": key,
                            "label": label,
                            "found": key in column_mapping,
                            "excel_column": column_mapping.get(key),
                            "status": "✅ Reconnue" if key in column_mapping else "❌ Non reconnue"
                        }
                        for key, label, _ in [
                            ("code_union", "Code Union", []),
                            ("nom_client", "Nom Client", []),
                            ("groupe_client", "Groupe Client", []),
                            ("GLOBAL_ACR", "CA RFA GLOBALE ACR", []),
                            ("GLOBAL_ALLIANCE", "CA RFA GLOBALE ALLIANCE", []),
                            ("GLOBAL_DCA", "CA RFA GLOBALE DCA", []),
                            ("GLOBAL_EXADIS", "CA RFA GLOBALE EXADIS", []),
                        ]
                    ]
                },
                "note": "Ce fichier est au format LARGE (déjà calculé). Pour tester le calcul depuis le fichier BRUT, utilisez le fichier d'entrée du script AppScript (feuille 'global New')."
            }
        else:
            # C'est un fichier BRUT
            # Charger les données brutes (sans sauvegarder)
            data, raw_columns_loaded, column_mapping, detected_month, detected_year, mapping_method, load_stats = load_excel_raw(tmp_path)
            
            # Détecter l'année si non fournie
            if not year_filter:
                year_filter = detected_year or datetime.now().year
            
            # Validation des règles
            rules_validation = validate_rules()
            
            # Calcul des RFA (sans sauvegarder)
            rfa_results = calculate_rfa_from_raw(data, year_filter)
            
            # Générer un rapport détaillé
            report = generate_validation_report(
                data=data,
                rfa_results=rfa_results,
                rules_validation=rules_validation,
                column_mapping=column_mapping,
                raw_columns=raw_columns,
                year_filter=year_filter
            )
            
            # Ajouter les statistiques de chargement
            report["load_statistics"] = load_stats
            report["detected_year"] = detected_year
            report["years_in_file"] = list(load_stats.get("exemples_annees", []))
            
            # Ajouter la méthode de mapping utilisée
            report["mapping_method"] = mapping_method
            report["mapping_method_description"] = {
                "name": "Mapping par nom de colonne",
                "position": "Mapping par position (comme AppScript - colonnes 1,2,3,4,6,7,8,9,10,11)",
                "mixed": "Mapping mixte (nom + position pour les colonnes non reconnues)"
            }.get(mapping_method, "Inconnu")
        
        # Ajouter le format du fichier
        report["file_format"] = file_format
        
        # Ajouter les statistiques de chargement
        report["load_statistics"] = load_stats
        report["detected_year"] = detected_year
        report["years_in_file"] = list(load_stats.get("exemples_annees", []))
        
        return report

    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        print(f"Erreur dans test_upload_raw: {e}")
        print(error_trace)
        return {
            "error": str(e),
            "traceback": error_trace,
            "message": "Une erreur est survenue lors de l'analyse du fichier. Vérifiez les logs du serveur."
        }
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except:
                pass


@router.get("/pure-data/load-from-supabase")
async def load_pure_data_from_supabase_endpoint(
    year_current: Optional[int] = None,
    year_previous: Optional[int] = None,
    month: Optional[int] = None,
):
    """
    Charge les données Pure Data depuis Supabase (sans upload fichier).
    Utilisé quand Google Sheets a déjà été synchronisé vers Supabase.
    """
    try:
        import sys
        sys.setrecursionlimit(5000)  # hausse la limite pour les grandes listes JSON

        from app.services.pure_data_import import filter_rows, aggregate_rows, build_comparison
        from app.services.pure_data_supabase import read_pure_data_from_supabase, count_pure_data_rows

        if count_pure_data_rows() == 0:
            raise HTTPException(status_code=404, detail="Aucune donnée Pure Data dans Supabase. Cliquez sur 'Synchroniser depuis Sheets'.")

        # Lire directement depuis Supabase avec filtre pour ne charger que l'utile
        # Si filtre sur mois : on charge year_current + year_previous seulement
        # Sans filtre : on charge tout (nécessaire pour la vue globale)
        current_rows_db, _, _ = read_pure_data_from_supabase(year=year_current, month=month)
        previous_rows_db, _, _ = read_pure_data_from_supabase(year=year_previous, month=month)

        current_agg  = aggregate_rows(current_rows_db)
        previous_agg = aggregate_rows(previous_rows_db)
        comparison   = build_comparison(current_agg, previous_agg)

        # Limiter les listes clients/commerciaux pour éviter des réponses JSON trop lourdes
        MAX_ITEMS = 500
        if "clients" in comparison:
            comparison["clients"] = comparison["clients"][:MAX_ITEMS]
        if "commercials" in comparison:
            comparison["commercials"] = comparison["commercials"][:MAX_ITEMS]

        return {
            "pure_data_id": "sheets_live",
            "current":  {"year": year_current, "month": month, "total_ca": current_agg["total_ca"], "row_count": len(current_rows_db)},
            "previous": {"year": year_previous, "month": month, "total_ca": previous_agg["total_ca"], "row_count": len(previous_rows_db)},
            "comparison": comparison,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback; print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur chargement Pure Data: {str(e)}")


@router.get("/pure-data/sheets-status")
async def pure_data_sheets_status():
    """Vérifie si des données Pure Data sont disponibles dans Supabase."""
    try:
        from app.services.pure_data_supabase import count_pure_data_rows
        count = count_pure_data_rows()
        return {
            "has_data": count > 0,
            "row_count": count,
            "sheet_name": __import__("os").environ.get("PURE_DATA_SHEET_NAME", "global New"),
            "spreadsheet_id": __import__("os").environ.get("RFA_SHEETS_SPREADSHEET_ID", "16Hog9Dc43vwj_JmjRBLlIPaYoHoxLKVB7eSrBVXOLM0"),
        }
    except Exception as e:
        return {"has_data": False, "row_count": 0, "error": str(e)}


@router.post("/pure-data/sync-sheets")
async def sync_pure_data_from_sheets(admin: User = Depends(require_admin)):
    """
    Charge la feuille 'global New' depuis Google Sheets et stocke dans Supabase.
    Déclenché manuellement par un admin.
    """
    try:
        from app.services.pure_data_sheets import load_pure_data_from_sheets
        from app.services.pure_data_supabase import write_pure_data_to_supabase

        rows, columns, mapping = load_pure_data_from_sheets()
        if not rows:
            raise HTTPException(status_code=400, detail="Aucune donnée trouvée dans la feuille Google Sheets")

        n = write_pure_data_to_supabase(rows)

        # Invalider le cache mémoire
        from app.storage import _pure_data_imports
        _pure_data_imports.pop("sheets_live", None)

        return {
            "success": True,
            "rows_imported": n,
            "columns": columns[:10],
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur sync Pure Data Sheets: {str(e)}")


PURE_DATA_CUMULATIVE_MONTH_KEY = "pure_data_cumulative_reporting_month"
PURE_DATA_CUMULATIVE_YEAR_KEY = "pure_data_cumulative_reporting_year"
PURE_DATA_CUMULATIVE_FILENAME_KEY = "pure_data_cumulative_last_filename"
PURE_DATA_CUMULATIVE_ROWS_KEY = "pure_data_cumulative_last_row_count"
PURE_DATA_CUMULATIVE_UPDATED_AT_KEY = "pure_data_cumulative_last_updated_at"
PURE_DATA_CUMULATIVE_PLATFORMS_KEY = "pure_data_cumulative_platforms"


def _get_setting_value(session: Session, key: str) -> Optional[str]:
    st = session.exec(select(AppSettings).where(AppSettings.key == key)).first()
    return st.value if st and st.value is not None else None


def _safe_int(value: Optional[str]) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


def _load_cumulative_platforms_meta(session: Session) -> Dict[str, Any]:
    raw = _get_setting_value(session, PURE_DATA_CUMULATIVE_PLATFORMS_KEY)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cumulative_platforms_meta(session: Session, meta: Dict[str, Any]) -> None:
    _upsert_setting(session, PURE_DATA_CUMULATIVE_PLATFORMS_KEY, json.dumps(meta, ensure_ascii=False))


def _platform_months_from_meta(platforms_meta: Dict[str, Any]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for key, info in (platforms_meta or {}).items():
        if not isinstance(info, dict):
            continue
        month = info.get("reporting_month")
        try:
            m = int(month)
        except (TypeError, ValueError):
            continue
        if 1 <= m <= 12:
            out[str(key).strip().upper()] = m
    return out


def _effective_platform_months(session: Session, year: int = 2026) -> Dict[str, int]:
    """Mois de référence affiché : dernier mois réellement présent, par plateforme.

    Le réglage d'import peut rester en retard (ex. août) alors que les lignes
    de septembre sont déjà en base. L'indicateur suit les données.
    """
    meta = _platform_months_from_meta(_load_cumulative_platforms_meta(session))
    try:
        from app.services.pure_data_cumulative_supabase import months_in_data_by_platform
        data_months = months_in_data_by_platform(year)
    except Exception:
        data_months = {}
    out = dict(meta)
    for platform, months in (data_months or {}).items():
        if not months:
            continue
        try:
            out[str(platform).strip().upper()] = max(int(m) for m in months)
        except (TypeError, ValueError):
            continue
    return out


def _sync_legacy_cumulative_month_keys(session: Session, platforms_meta: Dict[str, Any]) -> None:
    """Maintient les cles globales (compat) = min mois / max annee des plateformes."""
    months = []
    years = []
    latest_filename = None
    latest_updated = None
    latest_rows = None
    for info in (platforms_meta or {}).values():
        if not isinstance(info, dict):
            continue
        m = info.get("reporting_month")
        y = info.get("reporting_year")
        if m is not None:
            try:
                months.append(int(m))
            except (TypeError, ValueError):
                pass
        if y is not None:
            try:
                years.append(int(y))
            except (TypeError, ValueError):
                pass
        updated = info.get("updated_at")
        if updated and (latest_updated is None or str(updated) > str(latest_updated)):
            latest_updated = updated
            latest_filename = info.get("filename")
            latest_rows = info.get("rows_imported")
    if months:
        _upsert_setting(session, PURE_DATA_CUMULATIVE_MONTH_KEY, str(min(months)))
    if years:
        _upsert_setting(session, PURE_DATA_CUMULATIVE_YEAR_KEY, str(max(years)))
    if latest_filename:
        _upsert_setting(session, PURE_DATA_CUMULATIVE_FILENAME_KEY, str(latest_filename))
    if latest_rows is not None:
        _upsert_setting(session, PURE_DATA_CUMULATIVE_ROWS_KEY, str(latest_rows))
    if latest_updated:
        _upsert_setting(session, PURE_DATA_CUMULATIVE_UPDATED_AT_KEY, str(latest_updated))


@router.get("/pure-data/cumulative/status")
async def pure_data_cumulative_status(
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """Etat du flux Pure Data cumule (par plateforme)."""
    try:
        from app.services.pure_data_cumulative_supabase import (
            CANONICAL_PLATFORMS,
            count_cumulative_rows,
            count_cumulative_rows_by_platform,
            months_in_data_by_platform,
        )

        platforms_meta = _load_cumulative_platforms_meta(session)
        counts = count_cumulative_rows_by_platform()
        year = _safe_int(_get_setting_value(session, PURE_DATA_CUMULATIVE_YEAR_KEY))
        months_by_platform = months_in_data_by_platform(year)

        platforms = {}
        for p in CANONICAL_PLATFORMS:
            info = platforms_meta.get(p) if isinstance(platforms_meta.get(p), dict) else {}
            platforms[p] = {
                "reporting_month": info.get("reporting_month"),
                "reporting_year": info.get("reporting_year"),
                "last_filename": info.get("filename"),
                "last_rows_imported": info.get("rows_imported"),
                "last_updated_at": info.get("updated_at"),
                "row_count": counts.get(p, 0),
                "months_in_data": months_by_platform.get(p, []),
            }

        month = _safe_int(_get_setting_value(session, PURE_DATA_CUMULATIVE_MONTH_KEY))
        filename = _get_setting_value(session, PURE_DATA_CUMULATIVE_FILENAME_KEY)
        updated_at = _get_setting_value(session, PURE_DATA_CUMULATIVE_UPDATED_AT_KEY)
        rows_last_import = _safe_int(_get_setting_value(session, PURE_DATA_CUMULATIVE_ROWS_KEY))
        row_count = count_cumulative_rows()
        return {
            "has_data": row_count > 0,
            "row_count": row_count,
            "reporting_month": month,
            "reporting_year": year,
            "last_filename": filename,
            "last_rows_imported": rows_last_import,
            "last_updated_at": updated_at,
            "platforms": platforms,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur status Pure Data cumule: {str(e)}")


@router.get("/pure-data/cumulative/network-dashboard")
async def pure_data_network_dashboard(
    year_current: int = 2026,
    year_previous: int = 2025,
    fournisseur: Optional[str] = None,
    commercial: Optional[str] = None,
    region: Optional[str] = None,
    marque: Optional[str] = None,
    famille: Optional[str] = None,
    sous_famille: Optional[str] = None,
    groupe_client: Optional[str] = None,
    alert_pct: float = 15.0,
    alert_ca_min: float = 5000.0,
    full: bool = False,
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """
    Dashboard Accueil / Pilotage Union :
    KPI, alertes, cross-plateformes, classements par dimension.
    Filtres optionnels non breaking : fournisseur, commercial, region, marque.
    full=true : listes sans plafond (tous les adhérents, toutes les marques…).
    COMMERCIAL hors Vanessa : filtre commercial forcé sur leur portefeuille.
    """
    try:
        from app.services.pure_data_network_dashboard import build_network_dashboard
        from app.services.commercial_scope import resolve_commercial_scope

        # Sécurité : un commercial ne peut pas élargir son filtre
        forced = resolve_commercial_scope(user)
        if forced:
            commercial = forced
        scope = commercial

        obj_raw = _get_setting_value(session, "ca_objectif_2026")
        try:
            objectif_f = float(obj_raw) if obj_raw not in (None, "") else 21000000.0
        except Exception:
            objectif_f = 21000000.0

        ca25_raw = _get_setting_value(session, "ca_2025_realise")
        try:
            ca25_f = float(ca25_raw) if ca25_raw not in (None, "") else None
        except Exception:
            ca25_f = None

        from app.database import release_request_connection
        from app.services.network_cache import cached_network_value

        cache_key = json.dumps(
            {
                "kind": "full",
                "y": year_current,
                "yp": year_previous,
                "frs": fournisseur,
                "com": scope,
                "reg": region,
                "mq": marque,
                "fa": famille,
                "sf": sous_famille,
                "gr": groupe_client,
                "ap": alert_pct,
                "am": alert_ca_min,
                "full": bool(full),
                "obj": objectif_f,
                "n1": ca25_f,
            },
            sort_keys=True,
            default=str,
        )
        release_request_connection(session)

        def _build():
            from app.database import engine, lease_session

            with lease_session(engine) as calc_session:
                platform_months = _effective_platform_months(calc_session, year_current)
                return build_network_dashboard(
                    year_current=year_current,
                    year_previous=year_previous,
                    fournisseur=fournisseur,
                    commercial=scope,
                    region=region,
                    marque=marque,
                    famille=famille,
                    sous_famille=sous_famille,
                    groupe_client=groupe_client,
                    objectif=objectif_f,
                    ca_n1_realise=ca25_f,
                    platform_months=platform_months,
                    alert_pct=alert_pct,
                    alert_ca_min=alert_ca_min,
                    full_lists=full,
                )

        return cached_network_value(cache_key, _build)
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur dashboard réseau: {str(e)}")


@router.get("/pure-data/cumulative/palier-alerts")
async def pure_data_palier_alerts(
    year_current: int = 2026,
    commercial: Optional[str] = None,
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """
    Paliers proches et paliers franchis sur le dernier mois importé.
    Écart calculé sur le CA à date (pas la projection de fin d'année).
    Le mois est le max des mois présents dans les lignes de l'année.
    """
    try:
        from app.services.commercial_scope import resolve_commercial_scope
        from app.services.network_cache import cached_network_value

        forced = resolve_commercial_scope(user)
        if forced:
            commercial = forced
        scope = commercial
        from app.database import release_request_connection

        cache_key = json.dumps(
            {"kind": "palier-alerts", "y": year_current, "com": scope},
            sort_keys=True,
            default=str,
        )
        release_request_connection(session)

        def _build():
            from app.services.contract_resolver import BatchContractResolver
            from app.services.palier_alerts import build_palier_alerts
            from app.services.pure_data_sales_source import load_evolution_sales_rows
            from app.services.rfa_calculator import load_contract_rules

            from app.database import engine, lease_session

            rows, source = load_evolution_sales_rows()
            with lease_session(engine) as calc_session:
                platform_months = _effective_platform_months(calc_session, year_current)
            resolver = BatchContractResolver()
            rules_cache: dict = {}

            def rules_for(contract):
                cid = getattr(contract, "id", None)
                if cid not in rules_cache:
                    rules_cache[cid] = load_contract_rules(contract)
                return rules_cache[cid]

            def resolve(code, groupe):
                return resolver.resolve(code_union=code, groupe_client=groupe, year=year_current)

            return build_palier_alerts(
                rows,
                year=year_current,
                resolve=resolve,
                rules_for=rules_for,
                commercial=scope,
                data_source=source,
                platform_months=platform_months,
            )

        return cached_network_value(cache_key, _build)
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur alertes paliers: {str(e)}")


@router.get("/pure-data/cumulative/network-kpis")
async def pure_data_network_kpis(
    year_current: int = 2026,
    year_previous: int = 2025,
    commercial: Optional[str] = None,
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """
    Chiffre d'accueil sans les classements. Même périmètre que le dashboard.
    Les montants viennent des lignes agrégées puis du même calculateur.
    """
    try:
        from app.services.commercial_scope import resolve_commercial_scope
        from app.services.network_cache import cached_network_value
        from app.services.pure_data_network_dashboard import build_network_dashboard
        from app.services.pure_data_sales_source import load_evolution_grouped_rows

        forced = resolve_commercial_scope(user)
        if forced:
            commercial = forced
        scope = commercial
        obj_raw = _get_setting_value(session, "ca_objectif_2026")
        try:
            objectif_f = float(obj_raw) if obj_raw not in (None, "") else 21000000.0
        except Exception:
            objectif_f = 21000000.0
        ca25_raw = _get_setting_value(session, "ca_2025_realise")
        try:
            ca25_f = float(ca25_raw) if ca25_raw not in (None, "") else None
        except Exception:
            ca25_f = None
        from app.database import release_request_connection

        cache_key = json.dumps(
            {
                "kind": "kpi",
                "y": year_current,
                "yp": year_previous,
                "com": scope,
                "obj": objectif_f,
                "n1": ca25_f,
            },
            sort_keys=True,
            default=str,
        )
        release_request_connection(session)

        def _build():
            from app.database import engine, lease_session

            with lease_session(engine) as calc_session:
                platform_months = _effective_platform_months(calc_session, year_current)
                grouped, source = load_evolution_grouped_rows()
                full = build_network_dashboard(
                    year_current=year_current,
                    year_previous=year_previous,
                    commercial=scope,
                    objectif=objectif_f,
                    ca_n1_realise=ca25_f,
                    platform_months=platform_months,
                    preloaded_rows=grouped,
                    preloaded_source=source,
                )
            return {
                "available": full.get("available"),
                "message": full.get("message"),
                "data_source": full.get("data_source"),
                "year_current": full.get("year_current"),
                "year_previous": full.get("year_previous"),
                "reporting_month": full.get("reporting_month"),
                "kpis": full.get("kpis"),
                "platforms": full.get("platforms"),
                "months": full.get("months"),
            }

        return cached_network_value(cache_key, _build)
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur KPI réseau: {str(e)}")


@router.post("/pure-data/cumulative/import-excel")
async def import_pure_data_cumulative_excel(
    file: UploadFile = File(...),
    reporting_month: int = Form(...),
    reporting_year: int = Form(...),
    fournisseur: str = Form(...),
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """
    Import Pure Data cumule PAR PLATEFORME:
    - remplace uniquement les lignes de la plateforme pour les annees du fichier
    - conserve le mois reel de chaque ligne (fallback = reporting_month)
    - enregistre le mois de reference par plateforme (decalage EXADIS/DCA OK)
    """
    if not file.filename or not file.filename.lower().endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Fichier .xlsx ou .xls requis")
    if reporting_month < 1 or reporting_month > 12:
        raise HTTPException(status_code=400, detail="Le mois de reference doit etre entre 1 et 12.")
    if reporting_year < 2000 or reporting_year > 2100:
        raise HTTPException(status_code=400, detail="L'annee de reference est invalide.")

    from app.services.pure_data_cumulative_supabase import normalize_platform
    platform = normalize_platform(fournisseur)
    if not platform:
        raise HTTPException(
            status_code=400,
            detail="Plateforme invalide. Utiliser ACR, DCA, EXADIS ou ALLIANCE.",
        )

    tmp_path = None
    try:
        from app.services.pure_data_import import load_pure_data
        from app.services.pure_data_cumulative_supabase import write_cumulative_platform_rows
        from app.storage import _pure_data_imports
        from starlette.concurrency import run_in_threadpool

        with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
            tmp.write(await file.read())
            tmp_path = tmp.name

        rows, columns, _mapping = await run_in_threadpool(load_pure_data, tmp_path)
        if not rows:
            raise HTTPException(status_code=400, detail="Aucune donnee exploitable dans le fichier.")

        try:
            result = await run_in_threadpool(
                lambda: write_cumulative_platform_rows(
                    rows,
                    fournisseur=platform,
                    reporting_month=reporting_month,
                    reporting_year=reporting_year,
                )
            )
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=str(ve))

        now_iso = datetime.now().isoformat()
        stored_month = reporting_month
        if result.get("months_in_file"):
            stored_month = max(int(m) for m in result["months_in_file"])
        platforms_meta = _load_cumulative_platforms_meta(session)
        platforms_meta[platform] = {
            "reporting_month": stored_month,
            "reporting_year": reporting_year,
            "filename": file.filename,
            "rows_imported": result["rows_inserted"],
            "rows_deleted": result["rows_deleted"],
            "rows_skipped": result["rows_skipped"],
            "years": result["years"],
            "months_in_file": result["months_in_file"],
            "updated_at": now_iso,
        }
        _save_cumulative_platforms_meta(session, platforms_meta)
        _sync_legacy_cumulative_month_keys(session, platforms_meta)
        session.commit()

        _pure_data_imports.pop("cumulative_live", None)

        month_mismatch = False
        if result["months_in_file"]:
            month_mismatch = max(result["months_in_file"]) != reporting_month

        from app.services.push_notifications import note_after_import
        push_after_import = note_after_import(stored_month)

        return {
            "success": True,
            "filename": file.filename,
            "fournisseur": platform,
            "rows_inserted": result["rows_inserted"],
            "rows_deleted": result["rows_deleted"],
            "rows_skipped": result["rows_skipped"],
            "years": result["years"],
            "months_in_file": result["months_in_file"],
            "reporting_month": stored_month,
            "reporting_year": reporting_year,
            "month_mismatch": month_mismatch,
            "push": push_after_import,
            "columns_detected": columns[:12],
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur import Pure Data cumule: {str(e)}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


@router.get("/pure-data/cumulative/client-dashboard")
async def pure_data_cumulative_client_dashboard(
    code_union: Optional[str] = None,
    groupe_client: Optional[str] = None,
    year_current: int = 2026,
    year_previous: int = 2025,
    fournisseur: Optional[str] = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """
    Dashboard YTD Pure Data (cumule), avec detail plateforme > marque > famille > sous-famille.
    Endpoint dedie espace client et strictement separe du flux mensuel.
    """
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifie")

    if user.role == UserRole.ADHERENT:
        if user.linked_code_union:
            code_union = user.linked_code_union.strip().upper()
            groupe_client = None
        elif user.linked_groupe:
            groupe_client = user.linked_groupe.strip().upper()
            code_union = None
        else:
            raise HTTPException(status_code=403, detail="Aucun client lie a ce compte.")
    elif not code_union and not groupe_client:
        raise HTTPException(status_code=400, detail="Fournir code_union ou groupe_client.")

    from app.services.commercial_scope import enforce_commercial_entity_access
    enforce_commercial_entity_access(
        user, code_union=code_union, groupe_client=groupe_client
    )

    try:
        from app.services.pure_data_cumulative_supabase import read_cumulative_rows_scoped
        from app.services.pure_data_cumulative_service import build_cumulative_dashboard
        from app.services.pure_data_monthly_supabase import read_monthly_rows_scoped
        from app.services.rfa_fusion import fusion_for_code

        fusion = fusion_for_code(session, code_union) if code_union else None
        code_unions = fusion["codes"] if fusion and len(fusion.get("codes") or []) >= 2 else None

        payload = None
        data_source = None

        dash_kwargs = dict(
            year_current=year_current,
            year_previous=year_previous,
            code_union=None if code_unions else code_union,
            groupe_client=None if code_unions else groupe_client,
            fournisseur=fournisseur,
            code_unions=code_unions,
        )
        # Années non poussées en SQL : le libellé et available dépendent aussi
        # des lignes hors  N / N-1. Le filtre entité suffit à éviter la table entière.
        scope = dict(
            code_union=None if code_unions else code_union,
            groupe_client=None if code_unions else groupe_client,
            code_unions=code_unions,
        )

        rows, _, _ = read_cumulative_rows_scoped(**scope)
        if rows:
            payload = build_cumulative_dashboard(rows=rows, **dash_kwargs)
            if payload.get("available"):
                data_source = "cumulative"

        # Fallback mensuel si l'entité est absente du cumulé (ex. nouveau groupe CODIFA)
        if not payload or not payload.get("available"):
            monthly_rows, _, _ = read_monthly_rows_scoped(**scope)
            if monthly_rows:
                payload = build_cumulative_dashboard(rows=monthly_rows, **dash_kwargs)
                if payload.get("available"):
                    data_source = "monthly"

        if not payload or not payload.get("available"):
            return {
                "available": False,
                "message": "Aucune donnée Pure Data (cumulé ou mensuel) pour cette entité.",
            }

        payload["data_source"] = data_source
        if code_unions:
            payload["fusion"] = {
                "id": fusion["id"],
                "label": fusion["label"],
                "codes": fusion["codes"],
            }
            payload["entity_label"] = fusion["label"]
        effective_months = _effective_platform_months(session, year_current)
        month = min(effective_months.values()) if effective_months else _safe_int(
            _get_setting_value(session, PURE_DATA_CUMULATIVE_MONTH_KEY)
        )
        reporting_year = _safe_int(_get_setting_value(session, PURE_DATA_CUMULATIVE_YEAR_KEY))
        filename = _get_setting_value(session, PURE_DATA_CUMULATIVE_FILENAME_KEY)
        updated_at = _get_setting_value(session, PURE_DATA_CUMULATIVE_UPDATED_AT_KEY)

        payload["reporting_period"] = {
            "month": month,
            "year": reporting_year,
            "filename": filename,
            "updated_at": updated_at,
        }
        return payload
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur dashboard Pure Data cumule: {str(e)}")


@router.get("/pure-data/cumulative/client-rfa")
async def pure_data_cumulative_client_rfa(
    code_union: Optional[str] = None,
    groupe_client: Optional[str] = None,
    year: int = 2026,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """
    RFA 2026 calculée depuis le Pure Data cumulé (ADDITIF — ne touche pas la RFA 2025).
    Parse le Pure Data en recap_ca (global + tri) puis réutilise le moteur RFA existant
    (contrats, paliers, overrides). Sécurisé pour les adhérents (forçage sur l'entité liée).
    """
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")

    if user.role == UserRole.ADHERENT:
        if user.linked_code_union:
            code_union = user.linked_code_union.strip().upper()
            groupe_client = None
        elif user.linked_groupe:
            groupe_client = user.linked_groupe.strip().upper()
            code_union = None
        else:
            raise HTTPException(status_code=403, detail="Aucun client lié à ce compte.")
    elif not code_union and not groupe_client:
        raise HTTPException(status_code=400, detail="Fournir code_union ou groupe_client.")

    from app.services.commercial_scope import enforce_commercial_entity_access
    enforce_commercial_entity_access(
        user, code_union=code_union, groupe_client=groupe_client
    )

    try:
        from app.services.pure_data_cumulative_service import _norm_text
        from app.services.pure_data_rfa_parser import compute_recap_ca_from_rows
        from app.services.rfa_calculator import calculate_rfa
        from app.services.contract_resolver import resolve_contract, apply_year_contract_policy
        from app.services.entity_directory import load_pure_data_rows_for_entity
        from app.services.rfa_fusion import fusion_for_code, load_rows_for_codes

        fusion = fusion_for_code(session, code_union) if code_union else None
        if fusion and len(fusion.get("codes") or []) < 2:
            fusion = None

        if fusion:
            rows, data_source = load_rows_for_codes(fusion["codes"], year)
            label = fusion["label"]
            entity_kind = "client"
        else:
            rows, data_source = load_pure_data_rows_for_entity(
                code_union=code_union,
                groupe_client=groupe_client,
                year=year,
            )
            if code_union:
                label = next(
                    (f"{(r.get('code_union') or '').strip()} — {(r.get('raison_sociale') or '').strip()}".strip(" —")
                     for r in rows if (r.get("raison_sociale") or "").strip()),
                    code_union,
                )
                entity_kind = "client"
                resolve_key = {"code_union": code_union.strip().upper()}
            else:
                label = groupe_client
                entity_kind = "group"
                resolve_key = {"groupe_client": _norm_text(groupe_client)}

        fusion_payload = None
        if fusion:
            fusion_payload = {
                "id": fusion["id"],
                "label": fusion["label"],
                "codes": fusion["codes"],
                "contract_id": fusion["contract_id"],
                "contract_name": fusion.get("contract_name"),
            }

        if not rows:
            return {
                "available": False,
                "label": label,
                "entity_kind": entity_kind,
                "fusion": fusion_payload,
                "message": f"Aucune donnée Pure Data (cumulé ou mensuel) pour {year}.",
            }

        recap_ca = compute_recap_ca_from_rows(rows)

        # Fusion Kbis : le contrat est celui de la fusion, pas l'affectation d'un seul code.
        # Pas d'override d'un magasin sur la somme.
        rfa_code = None if fusion else (code_union.strip().upper() if code_union else None)
        rfa_groupe = None if fusion else (_norm_text(groupe_client) if groupe_client else None)
        if fusion:
            contract = session.get(Contract, fusion["contract_id"])
            contract = apply_year_contract_policy(contract, year, session)
        else:
            contract = resolve_contract(**resolve_key, year=year)
        rfa_result = calculate_rfa(
            recap_ca,
            contract=contract,
            code_union=rfa_code,
            groupe_client=rfa_groupe,
            year=year,
        )

        # Attacher les paliers (pour la jauge de progression côté client) — contrat + overrides
        from app.services.rfa_calculator import (
            load_contract_rules,
            load_entity_overrides,
            parse_level_baremes,
            select_contract_level,
            compute_total_global_ca,
            should_apply_entity_overrides,
        )
        _rules = load_contract_rules(contract) if contract else {}
        if fusion or not should_apply_entity_overrides(contract, year):
            _ovr = {}
        elif code_union:
            _ovr = load_entity_overrides("CODE_UNION", code_union.strip().upper())
        elif groupe_client:
            _ovr = load_entity_overrides("GROUPE_CLIENT", _norm_text(groupe_client))
        else:
            _ovr = {}

        # Mode niveaux (Adhérents 2026) : paliers globaux issus du niveau Classique/Silver/Gold
        _level_baremes = parse_level_baremes(contract)
        _selected_level = None
        if _level_baremes:
            _selected_level = select_contract_level(
                compute_total_global_ca(recap_ca),
                _level_baremes,
            )

        def _tiers_for(k, tier_type):
            o = _ovr.get(k, {})
            if o.get(tier_type):
                return o[tier_type]
            # Globaux en mode niveaux : même barème pour toutes les plateformes
            if _selected_level and tier_type in ("rfa", "bonus") and k.startswith("GLOBAL_"):
                key = "tiersRfa" if tier_type == "rfa" else "tiersBonus"
                return list(_selected_level.get(key) or [])
            # Sous le seuil global : exposer quand même le 1er niveau pour la jauge
            if _level_baremes and not _selected_level and tier_type in ("rfa", "bonus") and k.startswith("GLOBAL_"):
                first = min(_level_baremes, key=lambda lvl: float(lvl.get("minGlobal") or 0))
                key = "tiersRfa" if tier_type == "rfa" else "tiersBonus"
                return list(first.get(key) or [])
            rule = _rules.get(k)
            if not rule:
                return []
            attr = {"rfa": "tiers_rfa", "bonus": "tiers_bonus", "tri": "tiers"}[tier_type]
            raw = getattr(rule, attr, None)
            try:
                return json.loads(raw) if raw else []
            except Exception:
                return []

        for k, it in rfa_result.get("global", {}).items():
            it["tiers_rfa"] = _tiers_for(k, "rfa")
            it["tiers_bonus"] = _tiers_for(k, "bonus")
        for k, it in rfa_result.get("tri", {}).items():
            it["tiers"] = _tiers_for(k, "tri")

        contract_level = rfa_result.get("contract_level")
        # ── Projection fin d'année : par plateforme (decalage EXADIS/DCA OK) ──
        platform_months = _effective_platform_months(session, year)
        reporting_month = min(platform_months.values()) if platform_months else _safe_int(
            _get_setting_value(session, PURE_DATA_CUMULATIVE_MONTH_KEY)
        )
        from app.services.pure_data_network_rfa import scale_recap_by_platform_months

        projected_recap, projection_factor, display_month = scale_recap_by_platform_months(
            recap_ca,
            platform_months=platform_months,
            fallback_month=reporting_month,
        )
        if display_month is not None:
            reporting_month = display_month

        rfa_projected = None
        if projected_recap is not None and projection_factor and projection_factor != 1.0:
            # calculate_rfa recalcule le niveau (Silver→Gold si CA projeté franchit le seuil)
            rfa_projected = calculate_rfa(
                projected_recap,
                contract=contract,
                code_union=rfa_code,
                groupe_client=rfa_groupe,
                year=year,
            )
            # Attacher les paliers du NIVEAU PROJETÉ (ex: GOLD) pour la jauge UI
            _proj_level = None
            if _level_baremes and rfa_projected:
                _proj_level = select_contract_level(
                    compute_total_global_ca(projected_recap),
                    _level_baremes,
                )
            if rfa_projected and _proj_level:
                for k, it in rfa_projected.get("global", {}).items():
                    it["tiers_rfa"] = list(_proj_level.get("tiersRfa") or [])
                    it["tiers_bonus"] = list(_proj_level.get("tiersBonus") or [])
                    it["level_id"] = _proj_level.get("id")
                for k, it in rfa_projected.get("tri", {}).items():
                    it["tiers"] = _tiers_for(k, "tri")
        elif projection_factor == 1.0:
            rfa_projected = rfa_result

        global_total = round(sum(recap_ca["global"].values()), 2)
        tri_total = round(sum(recap_ca["tri"].values()), 2)

        # ── Comparaison CA complet N-1 vs projection fin d'année ──
        year_previous = year - 1
        if fusion:
            rows_n1, _ = load_rows_for_codes(fusion["codes"], year_previous)
        else:
            rows_n1, _ = load_pure_data_rows_for_entity(
                code_union=code_union,
                groupe_client=groupe_client,
                year=year_previous,
            )

        def _sum_rows_ca(rs):
            return round(sum(float(r.get("ca") or 0.0) for r in rs), 2)

        ca_n1_full = _sum_rows_ca(rows_n1) if rows_n1 else 0.0
        ca_n_ytd_full = _sum_rows_ca(rows)
        if projected_recap is not None and projection_factor:
            ca_projected_full = round(sum(float(v or 0) for v in projected_recap["global"].values()), 2)
        elif reporting_month == 12 and ca_n_ytd_full:
            # Année complète : la projection = réalisé N
            ca_projected_full = ca_n_ytd_full
        else:
            ca_projected_full = None
        comparison_n1 = None
        if ca_n1_full > 0 or ca_projected_full is not None:
            delta = None
            delta_pct = None
            trend = None
            if ca_projected_full is not None:
                delta = round(ca_projected_full - ca_n1_full, 2)
                delta_pct = round((delta / ca_n1_full) * 100, 1) if ca_n1_full else None
                if delta > 50:
                    trend = "up"
                elif delta < -50:
                    trend = "down"
                else:
                    trend = "flat"
            comparison_n1 = {
                "year_previous": year_previous,
                "year_current": year,
                "ca_n1_full": ca_n1_full,
                "ca_n_ytd_full": ca_n_ytd_full,
                "ca_projected_full": ca_projected_full,
                "delta": delta,
                "delta_pct": delta_pct,
                "trend": trend,
                "has_n1_data": bool(rows_n1),
            }

        # ── Cotisation Union 2026 (barème niveau / contrat spécial + Offrir/Facturer) ──
        from app.services.cotisation_2026 import (
            resolve_cotisation_2026_for_entity,
            apply_m0291_acr_cotisation,
        )
        from app.models import CotisationSetting as _Cotis

        entity_key = (
            code_union.strip().upper() if code_union
            else _norm_text(groupe_client)
        )
        # Magasin : récupérer le groupe Pure Data pour savoir si cotisation au groupe
        member_groupe = None
        if code_union:
            opened_code = _norm_text(code_union)
            for r in rows:
                if fusion and _norm_text(r.get("code_union")) != opened_code:
                    continue
                g = _norm_text(r.get("groupe_client"))
                if g:
                    member_groupe = g
                    break

        cotis_setting = session.exec(
            select(_Cotis).where(
                _Cotis.entity_key == entity_key,
                _Cotis.entity_type == ("client" if code_union else "group"),
                _Cotis.year == int(year),
            )
        ).first()
        # Fallback : parfois entity_type group stocké pour CODIFA etc.
        if not cotis_setting and not code_union:
            cotis_setting = session.exec(
                select(_Cotis).where(
                    _Cotis.entity_key == entity_key,
                    _Cotis.year == int(year),
                )
            ).first()

        level_for_cotis = None
        if rfa_projected and (rfa_projected.get("contract_level") or {}).get("id"):
            level_for_cotis = rfa_projected["contract_level"]["id"]
        elif (contract_level or {}).get("id"):
            level_for_cotis = contract_level["id"]

        cotisation = resolve_cotisation_2026_for_entity(
            entity_key=entity_key,
            level_based=bool(contract_level) or bool(parse_level_baremes(contract)),
            level_id=level_for_cotis,
            contract_name=contract.name if contract else None,
            setting=cotis_setting,
            entity_type="client" if code_union else "group",
            groupe_client=member_groupe if code_union else None,
        )
        # Si magasin d'un groupe : exposer aussi la cotisation du groupe (info)
        if cotisation.get("source") == "group_member" and member_groupe:
            group_setting = session.exec(
                select(_Cotis).where(
                    _Cotis.entity_key == member_groupe,
                    _Cotis.year == int(year),
                )
            ).first()
            group_cotis = resolve_cotisation_2026_for_entity(
                entity_key=member_groupe,
                level_based=False,
                level_id=None,
                contract_name=None,
                setting=group_setting,
                entity_type="group",
            )
            cotisation["group_cotisation"] = group_cotis

        acr_ytd = float((recap_ca.get("global") or {}).get("GLOBAL_ACR") or 0)
        cotisation = apply_m0291_acr_cotisation(
            cotisation,
            code_union=code_union,
            acr_ca=acr_ytd,
            year=int(year),
        )

        rfa_gross = float((rfa_result.get("totals") or {}).get("grand_total") or 0)
        # La fiche ne liste que les offres encore au contrat. Une plateforme
        # avec du chiffre mais sans palier (ancien barème retiré) ne reste pas affichée.
        def _has_scale(item: dict, *fields: str) -> bool:
            for field in fields:
                value = item.get(field)
                if isinstance(value, list) and value:
                    return True
            return False

        kept_global = {
            key
            for key, item in (rfa_result.get("global") or {}).items()
            if _has_scale(item, "tiers_rfa", "tiers_bonus")
        }
        kept_tri = {
            key
            for key, item in (rfa_result.get("tri") or {}).items()
            if _has_scale(item, "tiers")
        }
        rfa_result["global"] = {
            key: item for key, item in (rfa_result.get("global") or {}).items() if key in kept_global
        }
        rfa_result["tri"] = {
            key: item for key, item in (rfa_result.get("tri") or {}).items() if key in kept_tri
        }
        if rfa_projected:
            rfa_projected["global"] = {
                key: item
                for key, item in (rfa_projected.get("global") or {}).items()
                if key in kept_global
            }
            rfa_projected["tri"] = {
                key: item
                for key, item in (rfa_projected.get("tri") or {}).items()
                if key in kept_tri
            }

        proj_gross = float(((rfa_projected or {}).get("totals") or {}).get("grand_total") or 0) if rfa_projected else None
        deducted = float(cotisation.get("deducted") or 0)
        proj_offered = bool(((rfa_projected or {}).get("acr_challenge") or {}).get("triggered"))
        deducted_proj = 0.0 if proj_offered else deducted

        return {
            "available": True,
            "entity_kind": entity_kind,
            "label": label,
            "year": year,
            "data_source": data_source,
            "ca": {
                "global": recap_ca["global"],
                "tri": recap_ca["tri"],
                "totals": {"global_total": global_total, "tri_total": tri_total, "grand_total": round(global_total + tri_total, 2)},
            },
            "rfa": rfa_result,
            "rfa_projected": rfa_projected,
            "reporting_month": reporting_month,
            "platform_months": platform_months,
            "projection_factor": projection_factor,
            "comparison_n1": comparison_n1,
            "cotisation": cotisation,
            "rfa_net": round(max(rfa_gross - deducted, 0), 2),
            "rfa_projected_net": round(max(proj_gross - deducted_proj, 0), 2) if proj_gross is not None else None,
            "contract_applied": {
                "id": contract.id,
                "name": contract.name,
                "level": (contract_level or {}).get("id"),
                "level_based": bool(contract_level),
                "tripartites_enabled": (contract_level or {}).get("tripartites_enabled"),
                "total_ca_for_level": (contract_level or {}).get("total_ca"),
            } if contract else {"id": None, "name": "Aucun contrat"},
            "contract_level": contract_level,
            "projected_level": (rfa_projected or {}).get("contract_level") if rfa_projected else None,
            "level_based": bool(contract_level),
            "fusion": fusion_payload,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur RFA 2026 Pure Data: {str(e)}")


def _build_network_rfa_2026_payload(
    session: Session,
    *,
    year: int = 2026,
    dissolved_groups: Optional[str] = None,
    compare_import_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Agrège RFA sortante réseau 2026 + comparaison Excel 2025."""
    import json as _json
    from app.services.pure_data_cumulative_supabase import read_cumulative_rows_scoped
    from app.services.pure_data_monthly_supabase import read_monthly_rows_scoped
    from app.services.pure_data_network_rfa import compute_network_rfa_2026, attach_compare_2025
    from app.services.entity_directory import merge_network_payloads
    from app.models import ContractRule, ContractOverride

    dissolved_set = set()
    if dissolved_groups:
        dissolved_set = {g.strip().upper() for g in dissolved_groups.split(",") if g.strip()}

    platform_months = _effective_platform_months(session, year)
    reporting_month = min(platform_months.values()) if platform_months else _safe_int(
        _get_setting_value(session, PURE_DATA_CUMULATIVE_MONTH_KEY)
    )

    cumulative_rows_year, _, _ = read_cumulative_rows_scoped(years=[year])
    monthly_rows_year, _, _ = read_monthly_rows_scoped(years=[year])
    if not reporting_month and monthly_rows_year:
        months = [int(r.get("month") or 0) for r in monthly_rows_year if r.get("month")]
        if months:
            reporting_month = max(months)

    if not cumulative_rows_year and not monthly_rows_year:
        return {
            "available": False,
            "message": f"Aucune donnée Pure Data (cumulé ou mensuel) pour {year}.",
            "year": year,
        }

    _all_rules = session.exec(select(ContractRule)).all()
    _all_overrides = session.exec(select(ContractOverride).where(ContractOverride.is_active == True)).all()
    _rules_cache: Dict[Any, Any] = {}
    for _r in _all_rules:
        _rules_cache.setdefault(_r.contract_id, {})[_r.key] = _r
    _ov_cache: Dict[Any, Any] = {}
    for _ov in _all_overrides:
        _tt = _ov.target_type.value if hasattr(_ov.target_type, "value") else str(_ov.target_type)
        _k = (_tt, (_ov.target_value or "").strip().upper())
        _ov_cache.setdefault(_k, {}).setdefault(_ov.field_key, {})
        try:
            _ov_cache[_k][_ov.field_key][
                _ov.tier_type.value if hasattr(_ov.tier_type, "value") else str(_ov.tier_type)
            ] = _json.loads(_ov.custom_tiers)
        except Exception:
            pass

    from app.services.rfa_calculator import use_preloaded_rfa_lookups

    def _rules_loader(contract):
        return _rules_cache.get(getattr(contract, "id", None), {})

    def _overrides_loader(target_type, target_value):
        tt = target_type.value if hasattr(target_type, "value") else str(target_type)
        return _ov_cache.get((tt, (target_value or "").strip().upper()), {})

    try:
        network: Optional[Dict[str, Any]] = None
        _lookup_ctx = use_preloaded_rfa_lookups(_rules_loader, _overrides_loader)
        _lookup_ctx.__enter__()
        if cumulative_rows_year:
            network = compute_network_rfa_2026(
                cumulative_rows_year,
                year=year,
                reporting_month=reporting_month,
                platform_months=platform_months,
                dissolved_groups=dissolved_set,
            )
            network["data_source"] = "cumulative"
            network["platform_months"] = platform_months

        # Compléter avec les entités présentes uniquement en mensuel
        if monthly_rows_year:
            if network and network.get("available"):
                known_codes = {
                    (e.get("code") or "").strip().upper()
                    for e in (network.get("independents") or [])
                }
                known_groups = {
                    (e.get("code") or "").strip().upper()
                    for e in (network.get("groups") or [])
                }
                from app.services.pure_data_cumulative_service import _norm_text as _nt
                missing_rows = []
                for r in monthly_rows_year:
                    code = _nt(r.get("code_union"))
                    groupe = _nt(r.get("groupe_client"))
                    if not code:
                        continue
                    # Déjà couvert comme indépendant ou membre d'un groupe consolidé
                    if code in known_codes:
                        continue
                    if groupe and groupe in known_groups:
                        continue
                    missing_rows.append(r)
                if missing_rows:
                    extra = compute_network_rfa_2026(
                        missing_rows,
                        year=year,
                        reporting_month=reporting_month,
                        platform_months=platform_months,
                        dissolved_groups=dissolved_set,
                    )
                    extra["data_source"] = "monthly"
                    network = merge_network_payloads(network, extra)
            else:
                network = compute_network_rfa_2026(
                    monthly_rows_year,
                    year=year,
                    reporting_month=reporting_month,
                    platform_months=platform_months,
                    dissolved_groups=dissolved_set,
                )
                network["data_source"] = "monthly"
    finally:
        _lookup_ctx.__exit__(None, None, None)

    if not network or not network.get("available"):
        return {
            "available": False,
            "message": f"Aucune donnée Pure Data exploitable pour {year}.",
            "year": year,
        }

    # Comparaison 2025 (Excel Vue RFA) — total réseau + détail par entité
    grand_2025 = None
    used_import_id = compare_import_id
    rows_2025 = None
    try:
        import_data = None
        if compare_import_id:
            import_data = _resolve_import_data(compare_import_id, session)
        if import_data is None:
            import_data = get_live_import()
            used_import_id = LIVE_IMPORT_ID if import_data else None
        if import_data is not None:
            recap_2025 = get_global_recap_rfa(import_data, dissolved_groups=dissolved_set)
            grand_2025 = float(recap_2025.grand_total)
            rows_2025 = build_client_rfa_export_rows(import_data, dissolved_groups=dissolved_set)
    except Exception as e:
        print(f"[network-rfa-2026] compare 2025 indisponible: {e}")
        grand_2025 = None
        rows_2025 = None

    return attach_compare_2025(
        network,
        grand_total_2025=grand_2025,
        import_id=used_import_id,
        rows_2025=rows_2025,
    )


@router.get("/pure-data/cumulative/network-rfa")
async def pure_data_network_rfa(
    year: int = 2026,
    dissolved_groups: Optional[str] = Query(None),
    compare_import_id: Optional[str] = Query(None, description="Import Excel 2025 pour comparaison"),
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """
    Coût RFA sortante réseau 2026 (Pure Data) : à date + projection + vs 2025.
    Sans double comptage (indépendants + groupes consolidés).
    """
    try:
        return _build_network_rfa_2026_payload(
            session,
            year=year,
            dissolved_groups=dissolved_groups,
            compare_import_id=compare_import_id,
        )
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur RFA sortante réseau 2026: {str(e)}")


@router.get("/pure-data/cumulative/network-rfa/export-html")
async def pure_data_network_rfa_export_html(
    year: int = 2026,
    dissolved_groups: Optional[str] = Query(None),
    compare_import_id: Optional[str] = Query(None, description="Import Excel 2025 pour comparaison"),
    session: Session = Depends(get_session),
    user: User = Depends(require_staff),
):
    """Dashboard HTML interactif RFA sortante 2026 (à date / projection / vs 2025)."""
    from app.services.recap_html_export_2026 import build_recap_sortante_2026_html

    try:
        payload = _build_network_rfa_2026_payload(
            session,
            year=year,
            dissolved_groups=dissolved_groups,
            compare_import_id=compare_import_id,
        )
        if not payload.get("available", True) and payload.get("message"):
            raise HTTPException(status_code=404, detail=payload["message"])
        html = build_recap_sortante_2026_html(payload)
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur export HTML RFA 2026: {str(e)}")

    return Response(
        content=html.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="RFA_Sortante_{year}.html"'},
    )


@router.get("/pure-data/monthly/periods")
async def pure_data_monthly_periods(user: User = Depends(require_staff)):
    """
    Liste les périodes actuellement en base (année/mois/fournisseur).
    Sert à vérifier ce qui est chargé et à préparer des suppressions ciblées.
    """
    try:
        from app.services.pure_data_monthly_supabase import list_monthly_periods
        return {"items": list_monthly_periods()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur lecture périodes Pure Data mensuel: {str(e)}")


@router.post("/pure-data/monthly/import-excel")
async def import_pure_data_monthly_excel(
    file: UploadFile = File(...),
    mode: str = Form("append"),  # append | replace_scope
    user: User = Depends(require_staff),
):
    """
    Importe un fichier Excel Pure Data:
    - append: ajoute sans toucher l'existant
    - replace_scope: supprime d'abord le scope détecté (année/mois/fournisseur), puis réinsère
    """
    if not file.filename or not file.filename.lower().endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Fichier .xlsx ou .xls requis")
    if mode not in ("append", "replace_scope"):
        raise HTTPException(status_code=400, detail="Mode invalide. Utiliser 'append' ou 'replace_scope'.")

    tmp_path = None
    try:
        from app.services.pure_data_import import load_pure_data
        from app.services.pure_data_monthly_supabase import (
            append_monthly_rows,
            delete_monthly_rows,
            get_monthly_scope,
        )

        with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
            tmp.write(await file.read())
            tmp_path = tmp.name

        rows, _, _ = load_pure_data(tmp_path)
        if not rows:
            raise HTTPException(status_code=400, detail="Aucune donnée exploitable trouvée dans le fichier.")

        scope = get_monthly_scope(rows)
        # Evite les imports "silencieux" non exploitables pour Nicolas:
        # sans annee/mois, les lignes sont stockees mais n'entrent dans aucun delta mensuel.
        if not scope["years"] or not scope["months"]:
            raise HTTPException(
                status_code=400,
                detail="Impossible de détecter l'année/mois dans le fichier mensuel. "
                       "Vérifiez les colonnes Mois/Année.",
            )
        deleted = 0
        if mode == "replace_scope":
            deleted = delete_monthly_rows(
                years=scope["years"],
                months=scope["months"],
                fournisseurs=scope["fournisseurs"] or None,
            )

        inserted = append_monthly_rows(rows)

        # Invalider le cache mémoire
        from app.storage import _pure_data_imports
        _pure_data_imports.pop("monthly_live", None)

        return {
            "success": True,
            "mode": mode,
            "filename": file.filename,
            "rows_inserted": inserted,
            "rows_deleted": deleted,
            "scope": scope,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur import Excel Pure Data mensuel: {str(e)}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


@router.delete("/pure-data/monthly/rows")
async def delete_pure_data_monthly_scope(
    years: Optional[str] = Query(None, description="Liste années, ex: 2025,2026"),
    months: Optional[str] = Query(None, description="Liste mois 1-12, ex: 1,2,3"),
    fournisseurs: Optional[str] = Query(None, description="Liste fournisseurs, ex: ALLIANCE,EXADIS"),
    user: User = Depends(require_staff),
):
    """
    Supprime des données Pure Data mensuel par scope.
    Sans filtres => suppression complète.
    """
    try:
        from app.services.pure_data_monthly_supabase import delete_monthly_rows

        year_list = [int(x.strip()) for x in years.split(",")] if years else None
        month_list = [int(x.strip()) for x in months.split(",")] if months else None
        fournisseur_list = [x.strip() for x in fournisseurs.split(",") if x.strip()] if fournisseurs else None

        deleted = delete_monthly_rows(
            years=year_list,
            months=month_list,
            fournisseurs=fournisseur_list,
        )

        # Invalider le cache mémoire
        from app.storage import _pure_data_imports
        _pure_data_imports.pop("monthly_live", None)

        return {
            "success": True,
            "deleted_rows": deleted,
            "filters": {
                "years": year_list,
                "months": month_list,
                "fournisseurs": fournisseur_list,
            },
        }
    except ValueError:
        raise HTTPException(status_code=400, detail="Paramètres years/months invalides.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur suppression Pure Data mensuel: {str(e)}")


@router.get("/pure-data/monthly/load")
async def load_pure_data_monthly(
    year_current: Optional[int] = 2026,
    year_previous: Optional[int] = 2025,
    month: Optional[int] = None,
):
    """
    Charge la comparaison Pure Data en mode mensuel.
    Source : cumulatif detaille (nouvel import) en priorite, sinon table mensuelle.
    """
    try:
        from app.services.pure_data_import import filter_rows, aggregate_rows, build_comparison
        from app.services.pure_data_sales_source import load_evolution_sales_rows
        from app.storage import create_pure_data_import, _pure_data_imports

        rows, data_source = load_evolution_sales_rows()
        if not rows:
            raise HTTPException(
                status_code=404,
                detail="Aucune donnée mensuelle disponible. Importez un fichier plateforme (cumulé détaillé).",
            )

        columns = list(rows[0].keys()) if rows else []
        mapping = {c: c for c in columns}
        current_filtered = filter_rows(rows, year_current, month)
        previous_filtered = filter_rows(rows, year_previous, month)
        current_agg = aggregate_rows(current_filtered)
        previous_agg = aggregate_rows(previous_filtered)
        comparison = build_comparison(current_agg, previous_agg)

        # cache en mémoire pour réutiliser les endpoints de détail existants
        pure_data_id = create_pure_data_import(columns, mapping, rows)
        _pure_data_imports["monthly_live"] = _pure_data_imports[pure_data_id]

        return {
            "pure_data_id": pure_data_id,
            "source": data_source or "monthly",
            "current": {"year": year_current, "month": month, "total_ca": current_agg["total_ca"], "row_count": len(current_filtered)},
            "previous": {"year": year_previous, "month": month, "total_ca": previous_agg["total_ca"], "row_count": len(previous_filtered)},
            "comparison": comparison,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur chargement Pure Data mensuel: {str(e)}")


@router.get("/pure-data/monthly/evolution")
async def pure_data_monthly_evolution(
    year_current: Optional[int] = 2026,
    year_previous: Optional[int] = 2025,
    fournisseur: Optional[str] = None,
    top_clients: int = 0,
    user: User = Depends(require_staff),
):
    """
    Retourne une vraie lecture mensuelle:
    - évolution globale par mois (N vs N-1)
    - top clients avec détail delta mois par mois
    """
    try:
        from app.services.pure_data_sales_source import load_evolution_sales_rows
        from app.services.pure_data_import import filter_rows_by_fournisseur

        rows, data_source = load_evolution_sales_rows()
        if not rows:
            raise HTTPException(status_code=404, detail="Aucune donnée mensuelle disponible.")

        rows = filter_rows_by_fournisseur(rows, fournisseur)

        months = sorted({int(r.get("month")) for r in rows if r.get("month") is not None})

        def _pct(delta: float, base: float):
            return (delta / base) * 100 if base else None

        monthly_totals = []
        for m in months:
            current = sum(
                float(r.get("ca") or 0.0)
                for r in rows
                if r.get("year") == year_current and r.get("month") == m
            )
            previous = sum(
                float(r.get("ca") or 0.0)
                for r in rows
                if r.get("year") == year_previous and r.get("month") == m
            )
            delta = current - previous
            monthly_totals.append({
                "month": m,
                "current": current,
                "previous": previous,
                "delta": delta,
                "delta_pct": _pct(delta, previous),
            })

        client_map: Dict[str, Dict] = {}
        for r in rows:
            y = r.get("year")
            m = r.get("month")
            if y not in (year_current, year_previous) or m is None:
                continue
            code = (r.get("code_union") or "").strip() or "Inconnu"
            if code not in client_map:
                client_map[code] = {
                    "code_union": code,
                    "raison_sociale": (r.get("raison_sociale") or "").strip(),
                    "commercial": (r.get("commercial") or "").strip(),
                    "total_current": 0.0,
                    "total_previous": 0.0,
                    "by_month": {mm: {"current": 0.0, "previous": 0.0} for mm in months},
                }
            ca = float(r.get("ca") or 0.0)
            if y == year_current:
                client_map[code]["total_current"] += ca
                client_map[code]["by_month"][m]["current"] += ca
            else:
                client_map[code]["total_previous"] += ca
                client_map[code]["by_month"][m]["previous"] += ca

        clients = []
        for _, c in client_map.items():
            delta = c["total_current"] - c["total_previous"]
            clients.append({
                "code_union": c["code_union"],
                "raison_sociale": c["raison_sociale"],
                "commercial": c["commercial"],
                "total_current": c["total_current"],
                "total_previous": c["total_previous"],
                "delta": delta,
                "delta_pct": _pct(delta, c["total_previous"]),
                "months": [
                    {
                        "month": mm,
                        "current": c["by_month"][mm]["current"],
                        "previous": c["by_month"][mm]["previous"],
                        "delta": c["by_month"][mm]["current"] - c["by_month"][mm]["previous"],
                        "delta_pct": _pct(
                            c["by_month"][mm]["current"] - c["by_month"][mm]["previous"],
                            c["by_month"][mm]["previous"],
                        ),
                    }
                    for mm in months
                ],
            })

        clients.sort(key=lambda x: abs(x["delta"]), reverse=True)
        if top_clients and top_clients > 0:
            clients = clients[:top_clients]

        # Agrégation par groupe client
        group_map: Dict[str, Dict] = {}
        for r in rows:
            y = r.get("year")
            m = r.get("month")
            if y not in (year_current, year_previous) or m is None:
                continue
            gc = (r.get("groupe_client") or "Sans groupe").strip() or "Sans groupe"
            ca = float(r.get("ca") or 0.0)
            if gc not in group_map:
                group_map[gc] = {
                    "groupe_client": gc,
                    "total_current": 0.0,
                    "total_previous": 0.0,
                    "by_month": {mm: {"current": 0.0, "previous": 0.0} for mm in months},
                }
            if y == year_current:
                group_map[gc]["total_current"] += ca
                if m in group_map[gc]["by_month"]:
                    group_map[gc]["by_month"][m]["current"] += ca
            else:
                group_map[gc]["total_previous"] += ca
                if m in group_map[gc]["by_month"]:
                    group_map[gc]["by_month"][m]["previous"] += ca

        groups = []
        for gc, g in group_map.items():
            delta = g["total_current"] - g["total_previous"]
            groups.append({
                "groupe_client": gc,
                "total_current": g["total_current"],
                "total_previous": g["total_previous"],
                "delta": delta,
                "delta_pct": _pct(delta, g["total_previous"]),
                "months": [
                    {
                        "month": mm,
                        "current": g["by_month"][mm]["current"],
                        "previous": g["by_month"][mm]["previous"],
                        "delta": g["by_month"][mm]["current"] - g["by_month"][mm]["previous"],
                        "delta_pct": _pct(
                            g["by_month"][mm]["current"] - g["by_month"][mm]["previous"],
                            g["by_month"][mm]["previous"],
                        ),
                    }
                    for mm in months
                ],
            })
        groups.sort(key=lambda x: abs(x["delta"]), reverse=True)

        return {
            "year_current": year_current,
            "year_previous": year_previous,
            "fournisseur": fournisseur,
            "data_source": data_source,
            "months": monthly_totals,
            "clients": clients,
            "groups": groups,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur évolution mensuelle: {str(e)}")


@router.get("/pure-data/monthly/evolution/entity-detail")
async def pure_data_monthly_entity_detail(
    code_union: Optional[str] = None,
    commercial: Optional[str] = None,
    groupe_client: Optional[str] = None,
    year_current: int = 2026,
    year_previous: int = 2025,
    fournisseur: Optional[str] = None,
    user: User = Depends(require_staff),
):
    """
    Détail mensuel d'un client (code_union), commercial, ou groupe client:
    Pour chaque plateforme, retourne le CA N, N-1, delta par mois.
    Si fournisseur est fourni, seules les lignes de cette plateforme sont agrégées.
    """
    if not code_union and not commercial and not groupe_client:
        raise HTTPException(status_code=400, detail="Fournir code_union, commercial ou groupe_client.")

    try:
        from app.services.pure_data_sales_source import load_evolution_sales_rows
        from app.services.pure_data_import import filter_rows_by_fournisseur

        rows, data_source = load_evolution_sales_rows()
        if not rows:
            raise HTTPException(status_code=404, detail="Aucune donnée mensuelle disponible.")

        def _norm(s):
            import unicodedata, re
            s = (s or "").strip()
            s = unicodedata.normalize("NFD", s)
            s = "".join(c for c in s if unicodedata.category(c) != "Mn")
            return re.sub(r"\s+", " ", s).strip().upper()

        # Filtre client, commercial ou groupe
        if code_union:
            target = code_union.strip().upper()
            rows = [r for r in rows if (r.get("code_union") or "").strip().upper() == target]
            label = code_union
            raison = next((r.get("raison_sociale") or "" for r in rows), "")
            display_label = f"{code_union} — {raison}".strip(" —")
        elif groupe_client:
            target = groupe_client.strip().upper()
            rows = [r for r in rows if (r.get("groupe_client") or "").strip().upper() == target]
            label = groupe_client
            display_label = groupe_client
        else:
            target = _norm(commercial)
            rows = [r for r in rows if _norm(r.get("commercial") or "") == target]
            label = commercial
            display_label = commercial

        rows = filter_rows_by_fournisseur(rows, fournisseur)

        months_set = sorted({int(r["month"]) for r in rows if r.get("month") is not None})
        platforms_set = sorted({(r.get("fournisseur") or "Non renseigné").strip().upper() for r in rows if (r.get("fournisseur") or "").strip()})

        def _pct(delta, base):
            return (delta / base) * 100 if base else None

        # Agrégation platform × year × month
        agg: Dict[str, Dict] = {}
        for r in rows:
            plat = (r.get("fournisseur") or "Non renseigné").strip().upper()
            y = r.get("year")
            m = r.get("month")
            if y not in (year_current, year_previous) or m is None:
                continue
            ca = float(r.get("ca") or 0.0)
            if plat not in agg:
                agg[plat] = {
                    "platform": plat,
                    "total_current": 0.0,
                    "total_previous": 0.0,
                    "by_month": {mm: {"current": 0.0, "previous": 0.0} for mm in months_set},
                }
            if y == year_current:
                agg[plat]["total_current"] += ca
                if m in agg[plat]["by_month"]:
                    agg[plat]["by_month"][m]["current"] += ca
            else:
                agg[plat]["total_previous"] += ca
                if m in agg[plat]["by_month"]:
                    agg[plat]["by_month"][m]["previous"] += ca

        platforms_out = []
        for plat, d in sorted(agg.items(), key=lambda x: -abs(x[1]["total_current"] - x[1]["total_previous"])):
            delta = d["total_current"] - d["total_previous"]
            platforms_out.append({
                "platform": plat,
                "total_current": d["total_current"],
                "total_previous": d["total_previous"],
                "delta": delta,
                "delta_pct": _pct(delta, d["total_previous"]),
                "months": [
                    {
                        "month": mm,
                        "current": d["by_month"][mm]["current"],
                        "previous": d["by_month"][mm]["previous"],
                        "delta": d["by_month"][mm]["current"] - d["by_month"][mm]["previous"],
                        "delta_pct": _pct(
                            d["by_month"][mm]["current"] - d["by_month"][mm]["previous"],
                            d["by_month"][mm]["previous"],
                        ),
                    }
                    for mm in months_set
                ],
            })

        # Totaux globaux par mois
        totals_by_month = []
        for mm in months_set:
            curr = sum(p["by_month"][mm]["current"] for p in agg.values() if mm in p["by_month"])
            prev = sum(p["by_month"][mm]["previous"] for p in agg.values() if mm in p["by_month"])
            delta = curr - prev
            totals_by_month.append({
                "month": mm,
                "current": curr,
                "previous": prev,
                "delta": delta,
                "delta_pct": _pct(delta, prev),
            })

        grand_current = sum(p["total_current"] for p in agg.values())
        grand_previous = sum(p["total_previous"] for p in agg.values())
        grand_delta = grand_current - grand_previous

        # Clients du commercial ou du groupe
        clients_out = []
        if (commercial and not code_union) or groupe_client:
            client_agg: Dict[str, Dict] = {}
            for r in rows:
                y = r.get("year")
                if y not in (year_current, year_previous):
                    continue
                cu = (r.get("code_union") or "").strip() or "Inconnu"
                ca = float(r.get("ca") or 0.0)
                if cu not in client_agg:
                    client_agg[cu] = {
                        "code_union": cu,
                        "raison_sociale": (r.get("raison_sociale") or "").strip(),
                        "total_current": 0.0,
                        "total_previous": 0.0,
                    }
                if y == year_current:
                    client_agg[cu]["total_current"] += ca
                else:
                    client_agg[cu]["total_previous"] += ca
            for cu, c in client_agg.items():
                delta = c["total_current"] - c["total_previous"]
                clients_out.append({
                    "code_union": cu,
                    "raison_sociale": c["raison_sociale"],
                    "total_current": c["total_current"],
                    "total_previous": c["total_previous"],
                    "delta": delta,
                    "delta_pct": _pct(delta, c["total_previous"]),
                })
            clients_out.sort(key=lambda x: abs(x["delta"]), reverse=True)

        return {
            "label": display_label,
            "code_union": code_union,
            "commercial": commercial,
            "groupe_client": groupe_client,
            "year_current": year_current,
            "year_previous": year_previous,
            "data_source": data_source,
            "months": months_set,
            "totals": {
                "current": grand_current,
                "previous": grand_previous,
                "delta": grand_delta,
                "delta_pct": _pct(grand_delta, grand_previous),
            },
            "totals_by_month": totals_by_month,
            "platforms": platforms_out,
            "clients": clients_out,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur détail mensuel entité: {str(e)}")


@router.get("/pure-data/monthly/evolution/month-detail")
async def pure_data_monthly_month_detail(
    month: int,
    year_current: int = 2026,
    year_previous: int = 2025,
    fournisseur: Optional[str] = None,
    user: User = Depends(require_staff),
):
    """
    Pour un mois donné, retourne le CA N vs N-1 par plateforme (fournisseur).
    Si fournisseur est fourni, seules les lignes de cette plateforme sont incluses.
    """
    try:
        from app.services.pure_data_sales_source import load_evolution_sales_rows
        from app.services.pure_data_import import filter_rows_by_fournisseur

        rows, data_source = load_evolution_sales_rows()
        if not rows:
            raise HTTPException(status_code=404, detail="Aucune donnée mensuelle disponible.")

        rows = [r for r in rows if r.get("month") == month]
        rows = filter_rows_by_fournisseur(rows, fournisseur)

        def _pct(delta, base):
            return (delta / base) * 100 if base else None

        plat_map: Dict[str, Dict] = {}
        for r in rows:
            y = r.get("year")
            if y not in (year_current, year_previous):
                continue
            plat = (r.get("fournisseur") or "Non renseigné").strip().upper()
            ca = float(r.get("ca") or 0.0)
            if plat not in plat_map:
                plat_map[plat] = {"platform": plat, "current": 0.0, "previous": 0.0}
            if y == year_current:
                plat_map[plat]["current"] += ca
            else:
                plat_map[plat]["previous"] += ca

        platforms = []
        for plat, d in sorted(plat_map.items(), key=lambda x: -abs(x[1]["current"] - x[1]["previous"])):
            delta = d["current"] - d["previous"]
            platforms.append({
                "platform": plat,
                "current": d["current"],
                "previous": d["previous"],
                "delta": delta,
                "delta_pct": _pct(delta, d["previous"]),
            })

        grand_current = sum(p["current"] for p in platforms)
        grand_previous = sum(p["previous"] for p in platforms)
        grand_delta = grand_current - grand_previous

        return {
            "month": month,
            "year_current": year_current,
            "year_previous": year_previous,
            "data_source": data_source,
            "totals": {
                "current": grand_current,
                "previous": grand_previous,
                "delta": grand_delta,
                "delta_pct": _pct(grand_delta, grand_previous),
            },
            "platforms": platforms,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur détail mois: {str(e)}")


@router.get("/pure-data/monthly/client-evolution")
async def pure_data_monthly_client_evolution(
    code_union: Optional[str] = None,
    groupe_client: Optional[str] = None,
    year_current: int = 2026,
    year_previous: int = 2025,
    fournisseur: Optional[str] = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """
    Évolution mensuelle pour un client ou groupe spécifique.

    SÉCURITÉ :
    - ADHERENT → forcé sur son linked_code_union / linked_groupe (paramètres ignorés)
    - ADMIN / COMMERCIAL → utilise les paramètres fournis
    Optionnel : fournisseur limite l'agrégation à une plateforme (vue confidentielle).
    """
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")

    # Forçage sécurisé pour les adhérents
    if user.role == UserRole.ADHERENT:
        if user.linked_code_union:
            code_union = user.linked_code_union.strip().upper()
            groupe_client = None
        elif user.linked_groupe:
            groupe_client = user.linked_groupe.strip().upper()
            code_union = None
        else:
            raise HTTPException(status_code=403, detail="Aucun client lié à ce compte.")
    else:
        if not code_union and not groupe_client:
            raise HTTPException(status_code=400, detail="Fournir code_union ou groupe_client.")

    from app.services.commercial_scope import enforce_commercial_entity_access
    enforce_commercial_entity_access(
        user, code_union=code_union, groupe_client=groupe_client
    )

    try:
        from app.services.pure_data_import import filter_rows_by_fournisseur
        from app.services.rfa_fusion import filter_rows_for_codes, fusion_for_code

        def _norm_text(v: Optional[str]) -> str:
            return (v or "").strip().upper()

        def _code_union_candidates(raw: Optional[str]) -> set[str]:
            """
            Construit des variantes sûres d'un code union saisi/stocké.
            Exemples gérés:
            - "MMPA"
            - "MMPA - MON GARAGE"
            - "MMPA — MON GARAGE"
            """
            s = _norm_text(raw)
            if not s:
                return set()
            candidates = {s}

            # Séparateurs fréquents quand un libellé complet est stocké par erreur
            for sep in [" — ", " - ", ";", ","]:
                if sep in s:
                    head = _norm_text(s.split(sep, 1)[0])
                    if head:
                        candidates.add(head)
            return candidates

        def _pct(delta, base):
            return (delta / base) * 100 if base else None

        # Filtrage strict : client, fusion de comptes, ou groupe.
        # La source (cumulé / mensuel) reste décidée globalement par plateforme.
        fusion = fusion_for_code(session, code_union) if code_union else None
        fusion_codes = fusion["codes"] if fusion and len(fusion.get("codes") or []) >= 2 else None
        from app.services.pure_data_sales_source import load_evolution_rows_for_entity
        all_rows, data_source = load_evolution_rows_for_entity(
            code_union=None if fusion_codes else code_union,
            groupe_client=None if (fusion_codes or code_union) else groupe_client,
            code_unions=fusion_codes,
        )
        if not all_rows:
            return {"available": False, "code_union": code_union, "groupe_client": groupe_client}
        if fusion_codes:
            rows = filter_rows_for_codes(all_rows, fusion_codes)
            label = fusion["label"]
        elif code_union:
            targets = _code_union_candidates(code_union)
            rows = [r for r in all_rows if _norm_text(r.get("code_union")) in targets]
            label = next(
                (f"{r.get('code_union', '')} — {r.get('raison_sociale', '')}".strip(" —")
                 for r in rows if r.get("raison_sociale")),
                code_union,
            )
        else:
            target = _norm_text(groupe_client)
            rows = [r for r in all_rows if _norm_text(r.get("groupe_client")) == target]
            label = groupe_client

        if not rows:
            return {"available": False, "label": label}

        rows = filter_rows_by_fournisseur(rows, fournisseur)

        if not rows:
            return {"available": False, "label": label}

        months = sorted({int(r["month"]) for r in rows if r.get("month") is not None})

        # Totaux par mois
        monthly = []
        for m in months:
            curr = sum(float(r.get("ca") or 0) for r in rows if r.get("year") == year_current and r.get("month") == m)
            prev = sum(float(r.get("ca") or 0) for r in rows if r.get("year") == year_previous and r.get("month") == m)
            delta = curr - prev
            monthly.append({"month": m, "current": curr, "previous": prev, "delta": delta, "delta_pct": _pct(delta, prev)})

        # Par plateforme × mois
        plat_map: Dict[str, Dict] = {}
        for r in rows:
            y = r.get("year")
            m = r.get("month")
            if y not in (year_current, year_previous) or m is None:
                continue
            plat = (r.get("fournisseur") or "Non renseigné").strip().upper()
            ca = float(r.get("ca") or 0)
            if plat not in plat_map:
                plat_map[plat] = {"platform": plat, "total_current": 0.0, "total_previous": 0.0,
                                   "by_month": {mm: {"current": 0.0, "previous": 0.0} for mm in months}}
            if y == year_current:
                plat_map[plat]["total_current"] += ca
                if m in plat_map[plat]["by_month"]:
                    plat_map[plat]["by_month"][m]["current"] += ca
            else:
                plat_map[plat]["total_previous"] += ca
                if m in plat_map[plat]["by_month"]:
                    plat_map[plat]["by_month"][m]["previous"] += ca

        platforms = []
        for plat, d in sorted(plat_map.items(), key=lambda x: -x[1]["total_current"]):
            delta = d["total_current"] - d["total_previous"]
            platforms.append({
                "platform": plat,
                "total_current": d["total_current"],
                "total_previous": d["total_previous"],
                "delta": delta,
                "delta_pct": _pct(delta, d["total_previous"]),
                "months": [
                    {"month": mm,
                     "current": d["by_month"][mm]["current"],
                     "previous": d["by_month"][mm]["previous"],
                     "delta": d["by_month"][mm]["current"] - d["by_month"][mm]["previous"],
                     "delta_pct": _pct(d["by_month"][mm]["current"] - d["by_month"][mm]["previous"],
                                       d["by_month"][mm]["previous"])}
                    for mm in months
                ],
            })

        # Si mode groupe : détail par magasin (code_union) × mois
        stores = []
        if groupe_client or fusion_codes:
            store_map: Dict[str, Dict] = {}
            for r in rows:
                y = r.get("year")
                m = r.get("month")
                if y not in (year_current, year_previous) or m is None:
                    continue

                code = (r.get("code_union") or "").strip().upper()
                if not code:
                    continue
                name = (r.get("raison_sociale") or "").strip()
                platform = (r.get("fournisseur") or "NON RENSEIGNE").strip().upper()
                ca = float(r.get("ca") or 0)

                if code not in store_map:
                    store_map[code] = {
                        "code_union": code,
                        "nom_client": name,
                        "total_current": 0.0,
                        "total_previous": 0.0,
                        "by_month": {mm: {"current": 0.0, "previous": 0.0} for mm in months},
                        "platforms": {},
                    }
                elif not store_map[code]["nom_client"] and name:
                    store_map[code]["nom_client"] = name

                if platform not in store_map[code]["platforms"]:
                    store_map[code]["platforms"][platform] = {
                        "platform": platform,
                        "total_current": 0.0,
                        "total_previous": 0.0,
                        "by_month": {mm: {"current": 0.0, "previous": 0.0} for mm in months},
                    }

                if y == year_current:
                    store_map[code]["total_current"] += ca
                    if m in store_map[code]["by_month"]:
                        store_map[code]["by_month"][m]["current"] += ca
                    if m in store_map[code]["platforms"][platform]["by_month"]:
                        store_map[code]["platforms"][platform]["by_month"][m]["current"] += ca
                    store_map[code]["platforms"][platform]["total_current"] += ca
                else:
                    store_map[code]["total_previous"] += ca
                    if m in store_map[code]["by_month"]:
                        store_map[code]["by_month"][m]["previous"] += ca
                    if m in store_map[code]["platforms"][platform]["by_month"]:
                        store_map[code]["platforms"][platform]["by_month"][m]["previous"] += ca
                    store_map[code]["platforms"][platform]["total_previous"] += ca

            for code, d in sorted(store_map.items(), key=lambda x: -x[1]["total_current"]):
                delta = d["total_current"] - d["total_previous"]
                store_platforms = []
                for plat, pdata in sorted(d["platforms"].items(), key=lambda x: -x[1]["total_current"]):
                    p_delta = pdata["total_current"] - pdata["total_previous"]
                    store_platforms.append({
                        "platform": plat,
                        "total_current": pdata["total_current"],
                        "total_previous": pdata["total_previous"],
                        "delta": p_delta,
                        "delta_pct": _pct(p_delta, pdata["total_previous"]),
                        "months": [
                            {
                                "month": mm,
                                "current": pdata["by_month"][mm]["current"],
                                "previous": pdata["by_month"][mm]["previous"],
                                "delta": pdata["by_month"][mm]["current"] - pdata["by_month"][mm]["previous"],
                                "delta_pct": _pct(
                                    pdata["by_month"][mm]["current"] - pdata["by_month"][mm]["previous"],
                                    pdata["by_month"][mm]["previous"],
                                ),
                            }
                            for mm in months
                        ],
                    })
                stores.append({
                    "code_union": code,
                    "nom_client": d["nom_client"],
                    "total_current": d["total_current"],
                    "total_previous": d["total_previous"],
                    "delta": delta,
                    "delta_pct": _pct(delta, d["total_previous"]),
                    "platforms": store_platforms,
                    "months": [
                        {
                            "month": mm,
                            "current": d["by_month"][mm]["current"],
                            "previous": d["by_month"][mm]["previous"],
                            "delta": d["by_month"][mm]["current"] - d["by_month"][mm]["previous"],
                            "delta_pct": _pct(
                                d["by_month"][mm]["current"] - d["by_month"][mm]["previous"],
                                d["by_month"][mm]["previous"],
                            ),
                        }
                        for mm in months
                    ],
                })

        grand_curr = sum(p["total_current"] for p in platforms)
        grand_prev = sum(p["total_previous"] for p in platforms)
        grand_delta = grand_curr - grand_prev

        try:
            platform_months = _effective_platform_months(session, year_current)
        except Exception:
            platform_months = {}
        from app.services.month_platform_coverage import annotate_platform_months
        annotate_platform_months(platforms, platform_months)

        return {
            "available": True,
            "label": label,
            "code_union": code_union,
            "groupe_client": groupe_client,
            "year_current": year_current,
            "year_previous": year_previous,
            "data_source": data_source,
            "totals": {"current": grand_curr, "previous": grand_prev,
                       "delta": grand_delta, "delta_pct": _pct(grand_delta, grand_prev)},
            "months": monthly,
            "platforms": platforms,
            "platform_months": platform_months,
            "stores": stores,
            "fusion": {
                "id": fusion["id"],
                "label": fusion["label"],
                "codes": fusion_codes,
            } if fusion_codes else None,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur évolution client: {str(e)}")


def _resolve_pure_data(pure_data_id: str):
    """
    Résout un import Pure Data : depuis la mémoire d'abord, puis Supabase si sheets_live.
    """
    from app.storage import get_pure_data_import, create_pure_data_import, _pure_data_imports
    # 1. Mémoire (cache)
    pd_import = get_pure_data_import(pure_data_id)
    if pd_import:
        return pd_import
    # 2. Supabase (pour sheets_live ou après redémarrage)
    if pure_data_id == "sheets_live":
        try:
            from app.services.pure_data_supabase import read_pure_data_from_supabase
            # Charger TOUTES les données (le filtrage se fait ensuite en Python)
            # sys.setrecursionlimit est géré dans l'endpoint appelant
            rows, columns, mapping = read_pure_data_from_supabase()
            if rows:
                _id = create_pure_data_import(columns, mapping, rows)
                _pure_data_imports["sheets_live"] = _pure_data_imports[_id]
                return _pure_data_imports["sheets_live"]
        except Exception as e:
            print(f"[PURE DATA] Erreur lecture Supabase: {e}")
    return None


@router.post("/pure-data/compare")
async def compare_pure_data(
    file: UploadFile = File(...),
    year_current: Optional[int] = Form(None),
    year_previous: Optional[int] = Form(None),
    month: Optional[int] = Form(None)
):
    """
    Compare des données "pure data" (N vs N-1) à partir de 2 fichiers Excel.
    Filtre optionnel sur l'année et le mois.
    """
    from app.services.pure_data_import import load_pure_data, filter_rows, aggregate_rows, build_comparison

    tmp_current = None
    try:
        if not file.filename.endswith(('.xlsx', '.xls')):
            raise HTTPException(status_code=400, detail="Fichier .xlsx ou .xls requis")
        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as tmp:
            tmp.write(await file.read())
            tmp_current = tmp.name
        current_rows, current_cols, current_mapping = load_pure_data(tmp_current)
        pure_data_id = create_pure_data_import(current_cols, current_mapping, current_rows)

        current_filtered  = filter_rows(current_rows, year_current, month)
        previous_filtered = filter_rows(current_rows, year_previous, month)
        current_agg  = aggregate_rows(current_filtered)
        previous_agg = aggregate_rows(previous_filtered)
        comparison   = build_comparison(current_agg, previous_agg)

        return {
            "pure_data_id": pure_data_id,
            "current": {
                "year": year_current, "month": month,
                "total_ca": current_agg["total_ca"],
                "row_count": len(current_filtered),
                "columns": current_cols, "mapping": current_mapping,
            },
            "previous": {
                "year": year_previous, "month": month,
                "total_ca": previous_agg["total_ca"],
                "row_count": len(previous_filtered),
                "columns": current_cols, "mapping": current_mapping,
            },
            "comparison": comparison,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur analyse pure data: {str(e)}")
    finally:
        if tmp_current and os.path.exists(tmp_current):
            try:
                os.unlink(tmp_current)
            except Exception:
                pass


@router.get("/pure-data/comparison")
async def get_pure_data_comparison(
    pure_data_id: str,
    year_current: Optional[int] = None,
    year_previous: Optional[int] = None,
    month: Optional[int] = None,
    fournisseur: Optional[str] = None,
):
    """
    Recalcule la comparaison N vs N-1 à partir des lignes stockées, avec filtre fournisseur optionnel.
    Utilisé pour afficher Pure Data filtré par plateforme (ACR, DCA, etc.).
    """
    pure_data = _resolve_pure_data(pure_data_id)
    if not pure_data:
        raise HTTPException(status_code=404, detail="Import pure data introuvable. Relance l'analyse.")
    from app.services.pure_data_import import (
        filter_rows,
        filter_rows_by_fournisseur,
        aggregate_rows,
        build_comparison,
    )
    rows = pure_data.rows
    current_filtered = filter_rows(rows, year_current, month)
    current_filtered = filter_rows_by_fournisseur(current_filtered, fournisseur)
    previous_filtered = filter_rows(rows, year_previous, month)
    previous_filtered = filter_rows_by_fournisseur(previous_filtered, fournisseur)
    current_agg = aggregate_rows(current_filtered)
    previous_agg = aggregate_rows(previous_filtered)
    comparison = build_comparison(current_agg, previous_agg)
    return {"comparison": comparison}


@router.get("/pure-data/client-detail")
async def pure_data_client_detail(
    pure_data_id: str,
    code_union: str,
    year_current: Optional[int] = None,
    year_previous: Optional[int] = None,
    month: Optional[int] = None,
    fournisseur: Optional[str] = None,
):
    """
    Détail N vs N-1 pour un client (fournisseur -> marque -> famille -> sous-famille).
    Si fournisseur est fourni, seul ce fournisseur est inclus.
    """
    pure_data = _resolve_pure_data(pure_data_id)
    if not pure_data:
        raise HTTPException(status_code=404, detail="Import pure data introuvable. Relance l'analyse.")

    from app.services.pure_data_import import build_client_detail
    try:
        detail = build_client_detail(
            pure_data.rows,
            code_union=code_union,
            year_current=year_current,
            year_previous=year_previous,
            month=month,
            fournisseur=fournisseur,
        )
        return detail
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Erreur détail client: {str(e)}")


@router.get("/pure-data/platform-detail")
async def pure_data_platform_detail(
    pure_data_id: str,
    platform: str,
    year_current: Optional[int] = None,
    year_previous: Optional[int] = None,
    month: Optional[int] = None
):
    """
    Détail N vs N-1 pour une plateforme (liste clients).
    """
    pure_data = _resolve_pure_data(pure_data_id)
    if not pure_data:
        raise HTTPException(status_code=404, detail="Import pure data introuvable. Relance l'analyse.")

    from app.services.pure_data_import import build_platform_detail
    try:
        detail = build_platform_detail(
            pure_data.rows,
            fournisseur=platform,
            year_current=year_current,
            year_previous=year_previous,
            month=month
        )
        return detail
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur détail plateforme: {str(e)}")


@router.get("/pure-data/marque-detail")
async def pure_data_marque_detail(
    pure_data_id: str,
    platform: str,
    marque: str,
    year_current: Optional[int] = None,
    year_previous: Optional[int] = None,
    month: Optional[int] = None,
):
    """
    Pour une plateforme et une marque, retourne les magasins (clients) qui contribuent à cette marque.
    """
    pure_data = _resolve_pure_data(pure_data_id)
    if not pure_data:
        raise HTTPException(status_code=404, detail="Import pure data introuvable. Relance l'analyse.")

    from app.services.pure_data_import import build_marque_detail
    try:
        detail = build_marque_detail(
            pure_data.rows,
            fournisseur=platform,
            marque=marque,
            year_current=year_current,
            year_previous=year_previous,
            month=month,
        )
        return detail
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur détail marque: {str(e)}")


@router.get("/pure-data/commercial-detail")
async def pure_data_commercial_detail(
    pure_data_id: str,
    commercial: str,
    year_current: Optional[int] = None,
    year_previous: Optional[int] = None,
    month: Optional[int] = None,
    fournisseur: Optional[str] = None,
):
    """
    Détail N vs N-1 pour un commercial (global + plateformes + clients).
    """
    pure_data = _resolve_pure_data(pure_data_id)
    if not pure_data:
        raise HTTPException(status_code=404, detail="Import pure data introuvable. Relance l'analyse.")

    from app.services.pure_data_import import build_commercial_detail
    try:
        detail = build_commercial_detail(
            pure_data.rows,
            commercial=commercial,
            year_current=year_current,
            year_previous=year_previous,
            month=month,
            fournisseur=fournisseur,
        )
        return detail
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Erreur détail commercial: {str(e)}")


# ==================== GENIE RFA (Assistant commercial IA) ====================

@router.get("/genie/query")
async def genie_query_endpoint(
    import_id: str,
    query_type: str,
    key: Optional[str] = None,
    search: Optional[str] = None,
    limit: Optional[int] = 10,
    session: Session = Depends(get_session),
):
    """
    Chatbot Génie RFA : requêtes prédéfinies.
    query_type: dashboard, top_gains, near_by_objective, union_opportunities, search_adherent, entity_profile, smart_plan, cascade, double_lever, balance
    search: pour search_adherent, entity_profile, smart_plan (nom ou code Union).
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        raise HTTPException(status_code=404, detail="Import non trouvé")

    # Remonter les nouveaux clients/groupes Pure Data pour search / entity_profile
    from app.services.entity_directory import merge_entities_into_import
    merge_entities_into_import(import_data)

    from app.services.genie_engine import genie_query, genie_query_fast
    params = {}
    if key:
        params["key"] = key
    if search:
        params["search"] = search
    if limit:
        params["limit"] = limit

    is_vercel = os.environ.get("VERCEL") == "1"

    try:
        if is_vercel:
            result = genie_query_fast(import_data, query_type, params)
            result["_limited_mode"] = True
            result["_note"] = "Analyse CA (cloud). Ouvrez l'application locale pour l'analyse complète."
            return result
        else:
            from app.services.genie_engine import genie_query, genie_full_analysis, invalidate_genie_cache
            from app.services.genie_engine import _full_analysis_cache, _apply_query_to_analysis
            import asyncio
            from concurrent.futures import ThreadPoolExecutor

            cache_key = getattr(import_data, "import_id", None)

            # 1. Cache mémoire (Railway persistant — instantané)
            if cache_key and cache_key in _full_analysis_cache:
                return _apply_query_to_analysis(_full_analysis_cache[cache_key], query_type, params, import_data)

            # 2. Cache Supabase (survit aux redémarrages — <200ms)
            supabase_cache_key = f"genie_cache_{cache_key}"
            try:
                cached_setting = session.exec(
                    select(AppSettings).where(AppSettings.key == supabase_cache_key)
                ).first()
                if cached_setting and cached_setting.value:
                    analysis = json.loads(cached_setting.value)
                    if cache_key:
                        _full_analysis_cache[cache_key] = analysis
                    return _apply_query_to_analysis(analysis, query_type, params, import_data)
            except Exception:
                pass

            # 3. Calcul complet dans un thread (ne bloque PAS l'event loop FastAPI)
            loop = asyncio.get_event_loop()
            with ThreadPoolExecutor(max_workers=1) as executor:
                analysis = await loop.run_in_executor(executor, genie_full_analysis, import_data)

            # Sauvegarder en cache Supabase (non bloquant)
            try:
                analysis_json = json.dumps(analysis, ensure_ascii=False, default=str)
                # Limiter la taille (max ~1MB pour AppSettings)
                if len(analysis_json) < 1_000_000:
                    existing = session.exec(
                        select(AppSettings).where(AppSettings.key == supabase_cache_key)
                    ).first()
                    if existing:
                        existing.value = analysis_json
                        existing.updated_at = datetime.now()
                        session.add(existing)
                    else:
                        session.add(AppSettings(key=supabase_cache_key, value=analysis_json))
                    session.commit()
            except Exception as e:
                print(f"[GENIE] Erreur sauvegarde cache Supabase: {e}")

            return _apply_query_to_analysis(analysis, query_type, params, import_data)

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Erreur Génie: {str(e)}")


@router.get("/genie/smart-plans")
async def genie_smart_plans(import_id: str, entity_id: Optional[str] = None, session: Session = Depends(get_session)):
    """
    Retourne les plans d'achat optimisés.
    Si entity_id fourni : plans de ce client uniquement.
    Sinon : tous les plans.
    """
    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        raise HTTPException(status_code=404, detail="Import non trouvé")
    from app.services.genie_engine import genie_full_analysis
    try:
        analysis = genie_full_analysis(import_data)
        plans = analysis.get("smart_plans", [])
        if entity_id:
            search = entity_id.upper()
            plans = [p for p in plans if search in p["entity_id"].upper() or search in p["entity_label"].upper()]
        return plans
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Erreur plans: {str(e)}")


@router.get("/genie/smart-plans/export-excel")
async def genie_export_excel(import_id: str, session: Session = Depends(get_session)):
    """Export Excel structuré de tous les plans d'achat optimisés."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from io import BytesIO

    import_data = _resolve_import_data(import_id, session)
    if not import_data:
        raise HTTPException(status_code=404, detail="Import non trouvé")
    from app.services.genie_engine import genie_full_analysis
    try:
        analysis = genie_full_analysis(import_data)
        plans = analysis.get("smart_plans", [])
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur analyse: {str(e)}")

    wb = openpyxl.Workbook()

    # --- Feuille 1 : Synthèse Plans ---
    ws = wb.active
    ws.title = "Plans d'achat"
    hdr_font = Font(bold=True, color="FFFFFF", size=11)
    hdr_fill = PatternFill(start_color="4F46E5", end_color="4F46E5", fill_type="solid")
    bonus_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    green_font = Font(bold=True, color="047857")
    thin = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )

    headers = [
        "Code Union", "Nom Client", "Fournisseur", "CA Global actuel",
        "Palier Global visé", "Manque Global",
        "Paliers débloqués", "Paliers avec bonus", "CA à investir",
        "CA avec bonus", "Gain RFA Option A", "Gain RFA Option B",
        "Bonus effort", "Tri-partites à pousser"
    ]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.alignment = Alignment(horizontal='center', wrap_text=True)
        cell.border = thin

    row_num = 2
    for plan in plans:
        tri_detail = " | ".join(
            f"{it['label']}: +{it['ca_to_push']:,.0f}€ → +{it['projected_gain']:,.0f}€ RFA"
            for it in plan["plan_items"]
        )
        vals = [
            plan["entity_id"],
            plan["entity_label"].split(" - ", 1)[1] if " - " in plan["entity_label"] else plan["entity_label"],
            plan["global_label"],
            plan["global_ca"],
            plan["global_ca"] + plan["global_missing"],
            plan["global_missing"],
            plan["tiers_unlocked"],
            plan.get("tiers_with_bonus", plan["tiers_unlocked"]),
            plan["total_ca_needed"],
            plan.get("total_with_bonus", plan["total_ca_needed"]),
            plan.get("gain_option_a", 0),
            plan.get("gain_option_b", 0),
            plan.get("bonus_effort", 0),
            tri_detail,
        ]
        for col, v in enumerate(vals, 1):
            cell = ws.cell(row=row_num, column=col, value=v)
            cell.border = thin
            if col in (4, 5, 6, 9, 10, 11, 12, 13):
                cell.number_format = '#,##0'
            if col == 11:
                cell.font = green_font
            if col == 12:
                cell.font = Font(bold=True, color="0E7490")
        row_num += 1

    # Ajuster largeur
    col_widths = [12, 30, 20, 15, 15, 12, 10, 10, 14, 14, 14, 14, 12, 60]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    # --- Feuille 2 : Détail tri-partites ---
    ws2 = wb.create_sheet("Détail tri-partites")
    headers2 = [
        "Code Union", "Nom Client", "Fournisseur",
        "Tri-partite", "CA actuel tri", "Progression %",
        "CA à pousser", "Gain RFA tri",
        "Contribue au global", "Global débloqué?"
    ]
    for col, h in enumerate(headers2, 1):
        cell = ws2.cell(row=1, column=col, value=h)
        cell.font = hdr_font
        cell.fill = PatternFill(start_color="7C3AED", end_color="7C3AED", fill_type="solid")
        cell.alignment = Alignment(horizontal='center', wrap_text=True)
        cell.border = thin

    row_num = 2
    for plan in plans:
        nom = plan["entity_label"].split(" - ", 1)[1] if " - " in plan["entity_label"] else plan["entity_label"]
        for item in plan["plan_items"]:
            vals2 = [
                plan["entity_id"],
                nom,
                plan["global_label"],
                item["label"],
                item["ca"],
                round(item["progress"], 1),
                item["ca_to_push"],
                item["projected_gain"],
                "Oui",
                "Oui" if plan["global_unlocked"] else ("Avec bonus" if plan.get("bonus_reasonable") else "Non"),
            ]
            for col, v in enumerate(vals2, 1):
                cell = ws2.cell(row=row_num, column=col, value=v)
                cell.border = thin
                if col in (5, 7, 8):
                    cell.number_format = '#,##0'
            row_num += 1

    col_widths2 = [12, 30, 20, 25, 14, 10, 14, 14, 15, 15]
    for i, w in enumerate(col_widths2, 1):
        ws2.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="Plans_Achat_RFA.xlsx"'}
    )


@router.post("/admin/notes-clients/sheet-copy")
async def copy_notes_clients_to_sheet(admin: User = Depends(require_admin)):
    """Recopie public.notes_clients dans l'onglet dédié du Google Sheet.

    Réservé aux administrateurs. Même travail que le passage de 02:00.
    Une erreur de copie répond en 502 sans arrêter l'API.
    """
    from app.services.notes_clients_sheet_copy import public_error, run_notes_sheet_copy

    try:
        result = run_notes_sheet_copy()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=public_error(exc))
    if result.get("status") == "error":
        raise HTTPException(status_code=502, detail=result.get("error") or "Copie impossible")
    return result


# ═══════════════════════════════════════════════════════════════════
#  NATHALIE — Ouverture de comptes
# ═══════════════════════════════════════════════════════════════════

@router.get("/enterprise-watch/alerts")
async def enterprise_watch_alerts(
    acknowledged: Optional[bool] = None,
    code_union: Optional[str] = None,
    limit: int = Query(200, ge=1, le=500),
    user: User = Depends(require_staff),
):
    """Alertes légales détectées pour les adhérents Union."""
    from app.services import enterprise_watch

    try:
        return enterprise_watch.list_alerts(
            acknowledged=acknowledged,
            code_union=code_union,
            limit=limit,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lecture des alertes légales impossible : {e}")


@router.post("/enterprise-watch/alerts/{alert_id}/acknowledge")
async def enterprise_watch_acknowledge(
    alert_id: str,
    user: User = Depends(require_staff),
):
    """Marque une alerte légale comme traitée."""
    from app.services import enterprise_watch

    actor = (user.display_name or user.username or "utilisateur").strip()
    try:
        return enterprise_watch.acknowledge(alert_id, actor)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Acquittement impossible : {e}")


@router.post("/enterprise-watch/run")
async def enterprise_watch_run(
    force: bool = False,
    user: User = Depends(require_staff),
):
    """Lance immédiatement la veille (le job automatique l'exécute chaque jour)."""
    from app.services import enterprise_watch

    try:
        return enterprise_watch.sync_all(force=force)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Veille légale indisponible : {e}")


@router.get("/nathalie/entreprise/search")
async def nathalie_entreprise_search(q: str = Query("", min_length=0)):
    """Recherche Annuaire des entreprises (SIRET, SIREN ou nom)."""
    from app.services.nathalie_entreprise import search_entreprises

    try:
        return search_entreprises(q)
    except ValueError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/nathalie/kbis-extract")
async def nathalie_kbis_extract(kbis: UploadFile = File(...)):
    """Lit un Kbis (PDF ou photo), extrait le SIRET, préremplit via l'annuaire."""
    from app.services.nathalie_entreprise import extract_from_kbis

    filename = kbis.filename or "kbis.pdf"
    lower = filename.lower()
    if not lower.endswith((".pdf", ".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")):
        raise HTTPException(status_code=400, detail="Le Kbis doit être un PDF ou une image.")
    data = await kbis.read()
    try:
        return extract_from_kbis(data, filename)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lecture du Kbis impossible : {e}")

@router.get("/nathalie/agents")
def nathalie_agents(session: Session = Depends(get_session)):
    """Agents Union = comptes commercial ou admin actifs, plus les noms déjà posés sur une fiche."""
    from app.services.commercial_scope import list_union_agents
    agents = list_union_agents(session)
    known = {a["label"].upper() for a in agents}
    try:
        for client in nathalie_service.get_clients():
            raw = (client.get("agent_union") or "").strip()
            if not raw or raw.upper() in known:
                continue
            known.add(raw.upper())
            agents.append({"label": raw, "username": None, "role": "HISTORIQUE"})
    except Exception:
        pass
    agents.sort(key=lambda item: item["label"].casefold())
    return {"agents": agents}


@router.post("/nathalie/groupe/agent")
def nathalie_assign_groupe_agent(payload: dict = Body(...)):
    """Affecte un seul agent à tous les magasins d'un groupe réel."""
    from app.services import nathalie_adherents
    try:
        return nathalie_adherents.assign_groupe_agent(
            payload.get("groupe") or "",
            payload.get("agent_union") or "",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Affectation du groupe impossible : {e}")


@router.get("/nathalie/clients")
async def nathalie_clients(ouverture_only: bool = False):
    """
    Liste des adhérents Union (table nathalie_adherents).
    ouverture_only=true : uniquement ceux avec OUVERTURE CHEZ renseigné.
    """
    try:
        clients = nathalie_service.get_clients(with_ouverture_only=ouverture_only)
        return {"clients": clients, "total": len(clients)}
    except ValueError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur lecture adhérents : {str(e)}")


@router.get("/nathalie/suppliers")
async def nathalie_suppliers():
    """Liste des contacts fournisseurs depuis CONTACT FOURNISSEURS."""
    try:
        suppliers = nathalie_service.get_suppliers()
        return {"suppliers": suppliers, "total": len(suppliers)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur lecture Sheet : {str(e)}")


@router.get("/nathalie/tasks")
async def nathalie_tasks(code_union: Optional[str] = None):
    """Tâches depuis TACHE CLIENTS, optionnellement filtrées par code union."""
    try:
        tasks = nathalie_service.get_tasks(code_union=code_union)
        return {"tasks": tasks, "total": len(tasks)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur lecture Sheet : {str(e)}")


@router.post("/nathalie/generate-emails")
async def nathalie_generate_emails(body: Dict[str, Any] = Body(...)):
    """
    Génère un email par fournisseur (confidentialité : chaque fournisseur ne voit que son propre mail).
    Body: { "code_union": "M0024", "supplier_names": ["ACR", "DCA"] }
    Destinataire = contact du fournisseur (feuille CONTACT FOURNISSEURS).
    """
    code_union: str = body.get("code_union", "")
    supplier_names: List[str] = body.get("supplier_names", [])

    if not code_union:
        raise HTTPException(status_code=400, detail="code_union requis")

    try:
        client = nathalie_service.get_client_by_code(code_union)
        if not client:
            raise HTTPException(status_code=404, detail=f"Client {code_union} introuvable")

        all_suppliers = nathalie_service.get_suppliers()
        sup_map: Dict[str, Any] = {
            s["entreprise"].upper(): s for s in all_suppliers if s.get("entreprise")
        }

        emails = []
        for name in supplier_names:
            supplier = sup_map.get(name.upper())
            if not supplier:
                # Fournisseur sans contact connu — email générique vide
                supplier = {"entreprise": name, "nom": "", "prenom": "", "mail": "", "telephone": "", "poste": ""}
            email = nathalie_service.generate_email(client, supplier)
            emails.append(email)

        return {"emails": emails, "client": client}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur génération email : {str(e)}")


@router.post("/nathalie/send-emails")
async def nathalie_send_emails(body: Dict[str, Any] = Body(...)):
    """
    Envoie réellement les emails aux fournisseurs via l'API Gmail (un mail par fournisseur).
    Pièces jointes : RIB, Kbis, pièce d'identité (téléchargées depuis Drive).
    Body: { "code_union": "M0024", "supplier_names": ["ACR", "DCA"], "cc_emails": ["a@groupementunion.pro"] }
    cc_emails optionnel ; sinon pris depuis la variable d'environnement NATHALIE_CC_EMAILS.
    """
    code_union: str = body.get("code_union", "")
    supplier_names: List[str] = body.get("supplier_names", [])
    cc_emails: Optional[List[str]] = body.get("cc_emails")

    if not code_union:
        raise HTTPException(status_code=400, detail="code_union requis")
    if not supplier_names:
        raise HTTPException(status_code=400, detail="supplier_names requis")

    try:
        results = nathalie_service.send_emails_to_suppliers(
            code_union=code_union,
            supplier_names=supplier_names,
            cc_emails=cc_emails,
        )
        sent = sum(1 for r in results if r.get("success"))
        return {
            "results": results,
            "sent": sent,
            "total": len(results),
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur envoi email : {str(e)}")


@router.get("/notes/client/{code_union}")
def list_client_notes(code_union: str, _user: User = Depends(require_staff)):
    """Journal de visites / notes terrain d'un adhérent."""
    from app.services.client_notes import list_notes
    try:
        notes = list_notes(code_union)
        return {"notes": notes, "total": len(notes)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lecture des notes impossible : {e}")


@router.get("/map/adherents")
def map_adherents(user: User = Depends(require_staff)):
    """Points de la carte. Coordonnées déjà stockées, sans adresse postale.

    Réservé à l'équipe (ADMIN / COMMERCIAL). Un commercial ne voit que son
    portefeuille, comme sur la liste des adhérents.
    """
    from app.services.adherent_map import list_map_adherents
    from app.services.commercial_scope import resolve_commercial_scope
    try:
        return list_map_adherents(resolve_commercial_scope(user))
    except Exception:
        raise HTTPException(status_code=500, detail="Carte indisponible.")


@router.get("/map/region-assignments")
def get_map_region_assignments(
    _user: User = Depends(require_staff),
    session: Session = Depends(get_session),
):
    """Couleurs visuelles des régions et des départements. Ne modifie aucun adhérent."""
    from app.services.map_region_assignments import read_department_assignments, read_region_assignments
    try:
        from app.services.commercial_scope import list_union_agents
        return {
            "assignments": read_region_assignments(session),
            "departments": read_department_assignments(session),
            "commercials": [agent["label"] for agent in list_union_agents(session)],
            "visual_only": True,
        }
    except Exception:
        raise HTTPException(status_code=503, detail="Couleurs de régions indisponibles.")


@router.put("/map/region-assignments")
def put_map_region_assignments(
    payload: dict = Body(...),
    _user: User = Depends(require_staff),
    session: Session = Depends(get_session),
):
    """Enregistre une couleur de région ou de département. N'écrit pas le commercial des adhérents.

    ``departments`` absent : la carte déjà enregistrée des départements est gardée.
    """
    from app.services.map_region_assignments import RegionAssignmentError, apply_map_colors
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="assignments requis")
    try:
        return apply_map_colors(session, payload)
    except RegionAssignmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise HTTPException(status_code=503, detail="Enregistrement des couleurs impossible.")


@router.post("/notes/client/{code_union}")
def create_client_note(
    code_union: str,
    payload: dict = Body(...),
    user: User = Depends(require_staff),
):
    """Ajoute une note. Visible ensuite sur le site et la PWA."""
    from app.services.client_notes import add_note, note_author
    try:
        note = add_note(
            code_union,
            payload.get("note_simple") or payload.get("note") or "",
            note_author(user),
            payload.get("type_note") or "NOTE SIMPLE",
            payload.get("note_ia"),
        )
        return note
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Enregistrement de la note impossible : {e}")


@router.post("/notes/polish")
def polish_client_note(payload: dict = Body(...), _user: User = Depends(require_staff)):
    """Réécrit une note de visite avec Claude, sans l'enregistrer."""
    from app.services.note_polish import polish_note
    try:
        return {"note_ia": polish_note(payload.get("note") or payload.get("note_simple") or "")}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        raise HTTPException(status_code=502, detail="Claude n'a pas pu réécrire la note. Réessayez.")


@router.post("/nathalie/client/{code_union}/document")
async def nathalie_upload_document(
    code_union: str,
    kind: str = Form(...),
    file: UploadFile = File(...),
    _user: User = Depends(require_staff),
):
    """Dépose un RIB, un Kbis ou une pièce d'identité sur la fiche."""
    try:
        return nathalie_service.upload_client_document(code_union, kind, file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Dépôt du document impossible : {e}")


@router.get("/nathalie/client/{code_union}")
async def nathalie_client_detail(code_union: str, user: Optional[User] = Depends(get_current_user)):
    """Détail complet d'un adhérent + tâches associées (Sheets, best-effort)."""
    try:
        client = nathalie_service.get_client_by_code(code_union)
        if not client:
            raise HTTPException(status_code=404, detail=f"Client {code_union} introuvable")
        if user and user.role in (UserRole.ADMIN, UserRole.COMMERCIAL):
            client = nathalie_service.refresh_client_drive_docs(client) or client
        try:
            tasks = nathalie_service.get_tasks(code_union=code_union)
        except Exception:
            tasks = []
        return {"client": client, "tasks": tasks}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/nathalie/drive-sync")
async def nathalie_drive_sync():
    """Scan Drive : rattache les dossiers existants et alimente la file des incomplets."""
    try:
        return nathalie_service.sync_drive_dossiers()
    except Exception as e:
        msg = str(e)
        if "invalid_grant" in msg.lower():
            raise HTTPException(
                status_code=503,
                detail="Connexion Google Drive expirée. Il faut renouveler le jeton Drive.",
            )
        raise HTTPException(status_code=500, detail=f"Erreur scan Drive : {msg}")


@router.get("/nathalie/client/{code_union}/drive")
async def nathalie_client_drive(code_union: str, persist: bool = True):
    """Retrouve le dossier Drive existant et vérifie RIB / Kbis."""
    try:
        return nathalie_service.inspect_client_drive(code_union, persist=persist)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur Drive : {str(e)}")


@router.post("/nathalie/create-client")
async def nathalie_create_client(
    nom_client: str = Form(...),
    groupe: str = Form(...),
    adresse: str = Form(""),
    code_postal: str = Form(""),
    ville: str = Form(""),
    telephone: str = Form(""),
    mail: str = Form(""),
    siret: str = Form(""),
    tva: str = Form(""),
    contact_magasin: str = Form(""),
    contact_responsable_pdv: str = Form(""),
    telephone_responsable: str = Form(""),
    agent_union: str = Form(""),
    region_commerciale: str = Form(""),
    perimetre: str = Form(""),
    contrat_type: str = Form(""),
    notes: str = Form(""),
    rib: UploadFile = File(None),
    kbis: UploadFile = File(None),
    piece_identite: UploadFile = File(None),
    photo_devanture: UploadFile = File(None),
    photo_comptoir: UploadFile = File(None),
    photo_stock: UploadFile = File(None),
    photo_autre_1: UploadFile = File(None),
    photo_autre_2: UploadFile = File(None),
):
    """
    Crée un adhérent :
    1. Génère Code Union
    2. Crée dossier Drive (best-effort)
    3. Enregistre dans la table nathalie_adherents
    """
    data = {
        "nom_client": nom_client,
        "groupe": groupe,
        "adresse": adresse,
        "code_postal": code_postal,
        "ville": ville,
        "telephone": telephone,
        "mail": mail,
        "siret": siret,
        "tva": tva,
        "contact_magasin": contact_magasin,
        "contact_responsable_pdv": contact_responsable_pdv,
        "telephone_responsable": telephone_responsable,
        "agent_union": agent_union,
        "region_commerciale": region_commerciale,
        "perimetre": perimetre,
        "contrat_type": contrat_type,
        "notes": notes,
    }
    files = {
        "rib": rib,
        "kbis": kbis,
        "piece_identite": piece_identite,
        "photo_devanture": photo_devanture,
        "photo_comptoir": photo_comptoir,
        "photo_stock": photo_stock,
        "photo_autre_1": photo_autre_1,
        "photo_autre_2": photo_autre_2,
    }

    try:
        result = await nathalie_service.create_client_full(data, files)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur création client : {str(e)}")


@router.patch("/nathalie/client/{code_union}")
async def nathalie_update_client(
    code_union: str,
    nom_client: str = Form(""),
    groupe: str = Form(""),
    adresse: str = Form(""),
    code_postal: str = Form(""),
    ville: str = Form(""),
    telephone: str = Form(""),
    mail: str = Form(""),
    siret: str = Form(""),
    tva: str = Form(""),
    contact_magasin: str = Form(""),
    contact_responsable_pdv: str = Form(""),
    telephone_responsable: str = Form(""),
    agent_union: str = Form(""),
    region_commerciale: str = Form(""),
    perimetre: str = Form(""),
    contrat_type: str = Form(""),
    notes: str = Form(""),
    is_closed: str = Form(""),
    rib: UploadFile = File(None),
    kbis: UploadFile = File(None),
    piece_identite: UploadFile = File(None),
    photo_devanture: UploadFile = File(None),
    photo_comptoir: UploadFile = File(None),
    photo_stock: UploadFile = File(None),
    photo_autre_1: UploadFile = File(None),
    photo_autre_2: UploadFile = File(None),
):
    """Met à jour la fiche. Un changement d'agent Union réaffecte le CA Pure Data."""
    data = {
        "nom_client": nom_client,
        "groupe": groupe,
        "adresse": adresse,
        "code_postal": code_postal,
        "ville": ville,
        "telephone": telephone,
        "mail": mail,
        "siret": siret,
        "tva": tva,
        "contact_magasin": contact_magasin,
        "contact_responsable_pdv": contact_responsable_pdv,
        "telephone_responsable": telephone_responsable,
        "agent_union": agent_union,
        "region_commerciale": region_commerciale,
        "perimetre": perimetre,
        "contrat_type": contrat_type,
        "notes": notes,
    }
    if is_closed != "":
        data["is_closed"] = is_closed
    files = {
        "rib": rib,
        "kbis": kbis,
        "piece_identite": piece_identite,
        "photo_devanture": photo_devanture,
        "photo_comptoir": photo_comptoir,
        "photo_stock": photo_stock,
        "photo_autre_1": photo_autre_1,
        "photo_autre_2": photo_autre_2,
    }
    try:
        return await nathalie_service.update_client_full(code_union, data, files)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erreur mise à jour : {str(e)}")


@router.delete("/nathalie/client/{code_union}")
async def nathalie_delete_client(code_union: str, trash_drive: bool = True):
    """Supprime la fiche annuaire et met le dossier Drive à la corbeille."""
    try:
        return nathalie_service.delete_client_full(code_union, trash_drive=trash_drive)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur suppression : {str(e)}")


# ==================== IMPAYÉS ADHÉRENTS ====================

def _impayes_actor(user: User) -> str:
    return (user.display_name or user.username or "utilisateur").strip()


def _assert_impaye_adherent_scope(user: User, code_union: Optional[str]) -> None:
    if user.role != UserRole.ADHERENT:
        return
    linked = (user.linked_code_union or "").strip().upper()
    if not linked or not code_union or code_union.strip().upper() != linked:
        raise HTTPException(status_code=403, detail="Accès limité à votre dossier")


@router.get("/impayes/summary")
async def impayes_summary(
    code_union: Optional[str] = None,
    user: User = Depends(require_staff_or_adherent),
):
    """Tableau de bord impayés (totaux, par statut, par plateforme)."""
    _assert_impaye_adherent_scope(user, code_union)
    if user.role == UserRole.ADHERENT and not code_union:
        code_union = user.linked_code_union
    try:
        return impayes_service.summary(code_union=code_union)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Impossible de charger le résumé impayés : {e}")


@router.get("/impayes/flags")
async def impayes_flags(
    codes: Optional[str] = Query(None, description="Codes Union séparés par virgule"),
    user: User = Depends(require_staff_or_adherent),
):
    """Indicateurs par adhérent (présence d'impayé actif)."""
    code_list = None
    if user.role == UserRole.ADHERENT:
        if not user.linked_code_union:
            return {"flags": {}}
        code_list = [user.linked_code_union]
    elif codes:
        code_list = [c.strip() for c in codes.split(",") if c.strip()]
    try:
        flags = impayes_service.flags_by_codes(code_list)
        return {"flags": flags}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Impossible de charger les indicateurs : {e}")


@router.get("/impayes")
async def list_impayes(
    code_union: Optional[str] = None,
    statut: Optional[str] = None,
    plateforme: Optional[str] = None,
    commercial: Optional[str] = None,
    q: Optional[str] = None,
    actifs_only: bool = False,
    user: User = Depends(require_staff_or_adherent),
):
    """Liste filtrable des dossiers d'impayés."""
    if user.role == UserRole.ADHERENT:
        code_union = user.linked_code_union
        if not code_union:
            return {"items": []}
    try:
        items = impayes_service.list_impayes(
            code_union=code_union,
            statut=statut,
            plateforme=plateforme,
            commercial=commercial,
            q=q,
            actifs_only=actifs_only,
        )
        return {"items": items, "count": len(items)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Impossible de lister les impayés : {e}")


@router.get("/impayes/by-adherent/{code_union}")
async def impayes_by_adherent(
    code_union: str,
    user: User = Depends(require_staff_or_adherent),
):
    """Impayés d'un adhérent (bandeau fiche)."""
    _assert_impaye_adherent_scope(user, code_union)
    try:
        items = impayes_service.list_impayes(code_union=code_union)
        recap = impayes_service.summary(code_union=code_union)
        return {"code_union": code_union.upper(), "items": items, "summary": recap}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/impayes/{impaye_id}")
async def get_impaye(impaye_id: str, user: User = Depends(require_staff_or_adherent)):
    item = impayes_service.get_impaye(impaye_id)
    if not item:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    _assert_impaye_adherent_scope(user, item.get("code_union"))
    events = impayes_service.list_events(impaye_id)
    return {**item, "events": events}


@router.post("/impayes")
async def create_impaye(body: Dict[str, Any] = Body(...), user: User = Depends(require_staff)):
    try:
        item = impayes_service.create_impaye(body, actor=_impayes_actor(user))
        return item
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Création impossible : {e}")


@router.patch("/impayes/{impaye_id}")
async def update_impaye(
    impaye_id: str,
    body: Dict[str, Any] = Body(...),
    user: User = Depends(require_staff),
):
    try:
        return impayes_service.update_impaye(impaye_id, body, actor=_impayes_actor(user))
    except KeyError:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Mise à jour impossible : {e}")


@router.post("/impayes/{impaye_id}/statut")
async def change_impaye_statut(
    impaye_id: str,
    body: Dict[str, Any] = Body(...),
    user: User = Depends(require_staff),
):
    statut = (body.get("statut") or "").strip()
    commentaire = body.get("commentaire") or body.get("note")
    try:
        return impayes_service.change_statut(
            impaye_id,
            statut,
            commentaire=commentaire,
            actor=_impayes_actor(user),
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Changement de statut impossible : {e}")


@router.post("/impayes/{impaye_id}/notes")
async def add_impaye_note(
    impaye_id: str,
    body: Dict[str, Any] = Body(...),
    user: User = Depends(require_staff),
):
    commentaire = (body.get("commentaire") or body.get("note") or "").strip()
    if not commentaire:
        raise HTTPException(status_code=400, detail="Commentaire requis")
    try:
        return impayes_service.add_note(impaye_id, commentaire, actor=_impayes_actor(user))
    except KeyError:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/push/vapid-public")
def push_vapid_public(_user: User = Depends(require_staff)):
    """Clé publique VAPID. Jamais la clé privée."""
    import os
    public = os.environ.get("VAPID_PUBLIC_KEY") or ""
    return {"publicKey": public or None, "configured": bool(public)}


@router.post("/push/subscribe")
def push_subscribe(
    payload: Dict[str, Any] = Body(...),
    user: User = Depends(require_staff),
):
    from app.services.push_store import upsert_subscription
    try:
        upsert_subscription(int(user.id), payload.get("subscription") or payload)
    except RuntimeError:
        raise HTTPException(
            status_code=503,
            detail="La table pwa_push_subscriptions n'existe pas encore. La migration n'a pas été appliquée.",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}


@router.delete("/push/subscribe")
def push_unsubscribe(
    payload: Dict[str, Any] = Body(default={}),
    user: User = Depends(require_staff),
):
    from app.services.push_store import delete_subscription
    delete_subscription(int(user.id), str((payload or {}).get("endpoint") or ""))
    return {"ok": True}


@router.post("/push/palier-mois")
def push_palier_mois(
    payload: Dict[str, Any] = Body(default=None),
    _admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    """Essai par défaut. Un envoi réel exige dry_run false et PUSH_SEND_ENABLED=1."""
    from app.services.push_notifications import compose_palier_preview, deliver_planned, sending_allowed, vapid_sender

    body = payload or {}
    dry_run = body.get("dry_run") is not False
    preview = compose_palier_preview(session)
    if dry_run or not sending_allowed():
        if not dry_run:
            raise HTTPException(
                status_code=409,
                detail="Envoi réel refusé : PUSH_SEND_ENABLED n'est pas à 1. Relancez avec dry_run true.",
            )
        preview["dry_run"] = True
        preview["sent"] = False
        return preview
    try:
        sender = vapid_sender()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    from app.services.push_store import subscriptions_for

    ids = [
        int(row["user_id"])
        for row in preview["recipients"]
        if row.get("would_push") and row.get("user_id") is not None
    ]
    deliveries = deliver_planned(preview["recipients"], subscriptions_for(ids), sender)
    preview["dry_run"] = False
    preview["sent"] = any(item["sent"] for item in deliveries)
    preview["deliveries"] = deliveries
    return preview


# ==================== PUB D'OUVERTURE ====================

def _opening_call(fn, *args, **kwargs):
    from app.services.opening_announcement import AnnouncementError
    try:
        return fn(*args, **kwargs)
    except AnnouncementError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)


def _opening_body(payload: Optional[dict]) -> dict:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Corps de requête invalide.")
    return payload


@router.get("/opening-announcements/today")
def opening_announcement_today(
    user: Optional[User] = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Faut-il afficher la pub aujourd'hui pour la personne connectée ?"""
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")
    from app.services import opening_announcement as encart
    return _opening_call(encart.today_for_user, session, user)


@router.post("/opening-announcements/today/dismiss")
def opening_announcement_dismiss(
    payload: Dict[str, Any] = Body(default=None),
    user: Optional[User] = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Enregistre la fermeture par la croix. Une fois par jour et par personne."""
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")
    body = _opening_body(payload)
    from app.services import opening_announcement as encart
    return _opening_call(
        encart.dismiss,
        session,
        user,
        body.get("announcement_id"),
        body.get("channel"),
    )


@router.post("/opening-announcements/today/seen")
def opening_announcement_seen(
    payload: Dict[str, Any] = Body(default=None),
    user: Optional[User] = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Enregistre qu'une pub du carrousel a réellement été affichée."""
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")
    body = _opening_body(payload)
    from app.services import opening_announcement as encart
    return _opening_call(
        encart.seen,
        session,
        user,
        body.get("announcement_id"),
        body.get("channel"),
    )


@router.post("/opening-announcements/today/cta")
def opening_announcement_cta(
    payload: Dict[str, Any] = Body(default=None),
    user: Optional[User] = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Enregistre le clic sur le bouton. La pub reste affichée."""
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié")
    body = _opening_body(payload)
    from app.services import opening_announcement as encart
    return _opening_call(
        encart.click_cta,
        session,
        user,
        body.get("announcement_id"),
        body.get("channel"),
    )


@router.get("/opening-announcements")
def opening_announcements_list(
    _admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.services import opening_announcement as encart
    return _opening_call(encart.list_announcements, session)


@router.post("/opening-announcements")
def opening_announcements_create(
    payload: Dict[str, Any] = Body(default=None),
    _admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.services import opening_announcement as encart
    return _opening_call(encart.create_announcement, session, _opening_body(payload))


@router.put("/opening-announcements/{announcement_id}")
def opening_announcements_update(
    announcement_id: int,
    payload: Dict[str, Any] = Body(default=None),
    _admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.services import opening_announcement as encart
    return _opening_call(
        encart.update_announcement,
        session,
        announcement_id,
        _opening_body(payload),
    )


@router.post("/opening-announcements/{announcement_id}/move")
def opening_announcements_move(
    announcement_id: int,
    payload: Dict[str, Any] = Body(default=None),
    _admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    """Monte (up) ou descend (down) une pub dans l'ordre du carrousel."""
    body = _opening_body(payload)
    from app.services import opening_announcement as encart
    return _opening_call(encart.move_announcement, session, announcement_id, body.get("direction"))


@router.delete("/opening-announcements/{announcement_id}")
def opening_announcements_delete(
    announcement_id: int,
    _admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.services import opening_announcement as encart
    return _opening_call(encart.delete_announcement, session, announcement_id)


@router.get("/opening-announcements/{announcement_id}/stats")
def opening_announcements_stats(
    announcement_id: int,
    _admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.services import opening_announcement as encart
    return _opening_call(encart.stats_for, session, announcement_id)


@router.post("/uploads/opening")
async def upload_opening_image(
    file: UploadFile = File(...),
    admin: User = Depends(require_admin),
):
    """Upload du visuel de la pub d'ouverture (admin). Même stockage que les autres images."""
    allowed_types = ["image/jpeg", "image/jpg", "image/png", "image/gif", "image/webp", "image/svg+xml", "image/pjpeg"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail=f"Type non supporté: {file.content_type}")
    ext = os.path.splitext(file.filename)[1] if file.filename else ".png"
    filename = f"{uuid.uuid4().hex}{ext}"
    try:
        from app.services.supabase_storage import upload_image
        content = await file.read()
        url = upload_image(content, filename, "opening", file.content_type or "image/jpeg")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur upload: {str(exc)}")
    return {"filename": filename, "url": url}


@router.get("/uploads/opening/{filename}")
async def get_opening_image(filename: str):
    filepath = os.path.join(OPENING_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Image non trouvée")
    return FileResponse(filepath)


