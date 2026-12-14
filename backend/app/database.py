"""
Configuration de la base de données SQLite.
"""
from sqlmodel import SQLModel, create_engine, Session, select
from app.models import Contract, ContractRule, ContractAssignment, ContractOverride, Ad, User, UserRole, AppSettings, SupplierLogo, CotisationSetting
from fastapi import Depends, HTTPException
import os
import sqlite3
import hashlib

# Si DATABASE_URL est défini (Vercel + Supabase), on l'utilise.
# Sinon on reste sur SQLite en local.
_SUPABASE_URL = os.environ.get("DATABASE_URL", "")
if _SUPABASE_URL:
    import re as _re
    _m = _re.match(
        r"(?:postgresql|postgres)://([^:]+):([^@]+)@([^:/]+):(\d+)/(.+)",
        _SUPABASE_URL
    )
    if _m:
        _PG = {
            "host":    _m.group(3),
            "port":    int(_m.group(4)),
            "dbname":  _m.group(5),
            "user":    _m.group(1),
            "password":_m.group(2),
            "sslmode": "require",
        }
    else:
        _PG = None
    DATABASE_URL  = "sqlite:///./rfa_contracts.db"   # fallback si parse échoue
    DATABASE_PATH = None
else:
    _PG = None
    DATABASE_URL  = "sqlite:///./rfa_contracts.db"
    DATABASE_PATH = "./rfa_contracts.db"

# Dossiers pour les uploads
_IS_VERCEL = os.environ.get("VERCEL") == "1"
_UPLOAD_BASE = "/tmp/uploads" if _IS_VERCEL else os.path.join(os.path.dirname(__file__), "..", "uploads")
UPLOADS_DIR        = os.path.join(_UPLOAD_BASE, "ads")
AVATARS_DIR        = os.path.join(_UPLOAD_BASE, "avatars")
LOGOS_DIR          = os.path.join(_UPLOAD_BASE, "logos")
SUPPLIER_LOGOS_DIR = os.path.join(_UPLOAD_BASE, "supplier_logos")
OPENING_DIR        = os.path.join(_UPLOAD_BASE, "opening")
PARTNER_NOTES_DIR  = os.path.join(_UPLOAD_BASE, "partner_notes")

# Plafond volontaire, très en dessous du max_connections Supabase (60).
# 4 + 3 = 7 connexions pour le process unique lancé par Railway.
# Le Dockerfile ne lance pas de second worker. L'en activer un ferait 14 :
# ce n'est pas le réglage proposé ici.
# DB_POOL_SIZE / DB_MAX_OVERFLOW restent prioritaires s'ils sont définis.
DEFAULT_DB_POOL_SIZE = 4
DEFAULT_DB_MAX_OVERFLOW = 3
APP_DB_CONNECTION_BUDGET = 7
RECOMMENDED_MAX_WORKERS = 1


def postgres_pool_settings() -> dict:
    """Réglages QueuePool. DB_POOL_SIZE / DB_MAX_OVERFLOW / DB_POOL_TIMEOUT."""
    try:
        pool_size = int(os.environ.get("DB_POOL_SIZE", str(DEFAULT_DB_POOL_SIZE)))
    except ValueError:
        pool_size = DEFAULT_DB_POOL_SIZE
    try:
        max_overflow = int(os.environ.get("DB_MAX_OVERFLOW", str(DEFAULT_DB_MAX_OVERFLOW)))
    except ValueError:
        max_overflow = DEFAULT_DB_MAX_OVERFLOW
    try:
        pool_timeout = float(os.environ.get("DB_POOL_TIMEOUT", "20"))
    except ValueError:
        pool_timeout = 20.0
    if pool_size < 1:
        pool_size = 1
    if max_overflow < 0:
        max_overflow = 0
    if pool_timeout < 0:
        pool_timeout = 0.0
    return {
        "pool_size": pool_size,
        "max_overflow": max_overflow,
        "pool_timeout": pool_timeout,
        "pool_pre_ping": True,
    }


# Tables du Contrat Groupe Élite : créées uniquement par le script SQL
# versionné (backend/sql/2026-12-08_contrat_groupe_elite). Le démarrage
# ne doit pas les créer sur la base partagée.
ELITE_TABLES_EXCLUDED_FROM_CREATE_ALL = {
    "elite_groupe",
    "elite_groupe_member",
    "elite_platform",
    "elite_platform_ca",
}

# Pub d'ouverture : créée uniquement par backend/sql/2026-12-08_encart_ouverture.
ANNOUNCEMENT_TABLES_EXCLUDED_FROM_CREATE_ALL = {
    "app_announcement",
    "app_announcement_view",
}


def tables_excluded_from_create_all():
    return ELITE_TABLES_EXCLUDED_FROM_CREATE_ALL | ANNOUNCEMENT_TABLES_EXCLUDED_FROM_CREATE_ALL


def metadata_tables_for_create_all():
    excluded = tables_excluded_from_create_all()
    return [
        table
        for table in SQLModel.metadata.sorted_tables
        if table.name not in excluded
    ]


# Créer le moteur
if _PG:
    # Connexion directe psycopg2 — contourne tout parsing d'URL
    try:
        import psycopg2 as _psycopg2
        def _pg_creator():
            return _psycopg2.connect(**_PG)
        engine = create_engine(
            "postgresql+psycopg2://",
            creator=_pg_creator,
            echo=False,
            **postgres_pool_settings(),
        )
    except ImportError:
        engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False})
else:
    engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False})


def ensure_sequence_sync(table: str, session=None):
    """Réaligne la séquence table.id sur PostgreSQL (évite UniqueViolation). Utilisable depuis l'API."""
    if engine.dialect.name != "postgresql":
        return
    if table not in ("contract", "contractrule", "contractassignment"):
        return
    try:
        from sqlalchemy import text
        stmt = text(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table}), 0))"
        )
        if session is not None:
            session.execute(stmt)
        else:
            with engine.begin() as conn:
                conn.execute(stmt)
    except Exception:
        pass


def hash_password(password: str) -> str:
    """Hash un mot de passe avec SHA-256 (simple, sans bcrypt pour éviter les dépendances)."""
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(password: str, password_hash: str) -> bool:
    """Vérifie un mot de passe."""
    return hash_password(password) == password_hash


def run_migrations():
    """Execute les migrations manuelles (SQLite uniquement — Supabase a le bon schéma d'emblée)."""
    if not DATABASE_PATH or not os.path.exists(DATABASE_PATH):
        return
    
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    def table_exists(name: str) -> bool:
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,))
        return cursor.fetchone() is not None
    
    # Migration: ajouter use_combined_global_rate a la table contract
    if table_exists("contract"):
        try:
            cursor.execute("SELECT use_combined_global_rate FROM contract LIMIT 1")
        except sqlite3.OperationalError:
            print("[MIGRATION] Ajout de la colonne use_combined_global_rate a la table contract...")
            cursor.execute("ALTER TABLE contract ADD COLUMN use_combined_global_rate BOOLEAN DEFAULT 0")
            conn.commit()
            print("[MIGRATION] Colonne ajoutee avec succes!")
    
    # Migration: ajouter avatar_url a la table user
    if table_exists("user"):
        try:
            cursor.execute("SELECT avatar_url FROM user LIMIT 1")
        except sqlite3.OperationalError:
            print("[MIGRATION] Ajout de la colonne avatar_url a la table user...")
            cursor.execute("ALTER TABLE user ADD COLUMN avatar_url TEXT")
            conn.commit()
            print("[MIGRATION] Colonne avatar_url ajoutee avec succes!")
    
    # Migration: ajouter scope a la table contract
    if table_exists("contract"):
        try:
            cursor.execute("SELECT scope FROM contract LIMIT 1")
        except sqlite3.OperationalError:
            print("[MIGRATION] Ajout de la colonne scope a la table contract...")
            cursor.execute("ALTER TABLE contract ADD COLUMN scope TEXT DEFAULT 'ADHERENT'")
            conn.commit()
            print("[MIGRATION] Colonne scope ajoutee avec succes!")
        
        # Migration: ajouter marketing_rules a la table contract
        try:
            cursor.execute("SELECT marketing_rules FROM contract LIMIT 1")
        except sqlite3.OperationalError:
            print("[MIGRATION] Ajout de la colonne marketing_rules a la table contract...")
            cursor.execute("ALTER TABLE contract ADD COLUMN marketing_rules TEXT")
            conn.commit()
            print("[MIGRATION] Colonne marketing_rules ajoutee avec succes!")

        # Migration: ajouter level_baremes a la table contract
        try:
            cursor.execute("SELECT level_baremes FROM contract LIMIT 1")
        except sqlite3.OperationalError:
            print("[MIGRATION] Ajout de la colonne level_baremes a la table contract...")
            cursor.execute("ALTER TABLE contract ADD COLUMN level_baremes TEXT")
            conn.commit()
            print("[MIGRATION] Colonne level_baremes ajoutee avec succes!")
        
        # Migration: normaliser les valeurs scope en UPPERCASE
        try:
            cursor.execute("SELECT COUNT(*) FROM contract WHERE scope = 'adherent'")
            count_lowercase = cursor.fetchone()[0]
            if count_lowercase > 0:
                print(f"[MIGRATION] Normalisation de {count_lowercase} valeurs scope en UPPERCASE...")
                cursor.execute("UPDATE contract SET scope = 'ADHERENT' WHERE scope = 'adherent'")
                cursor.execute("UPDATE contract SET scope = 'UNION' WHERE scope = 'union'")
                conn.commit()
                print("[MIGRATION] Valeurs scope normalisees avec succes!")
        except Exception as e:
            print(f"[MIGRATION] Erreur lors de la normalisation scope: {e}")
    
    # Migration: ajouter bonus_groups a la table contractrule
    if table_exists("contractrule"):
        try:
            cursor.execute("SELECT bonus_groups FROM contractrule LIMIT 1")
        except sqlite3.OperationalError:
            print("[MIGRATION] Ajout de la colonne bonus_groups a la table contractrule...")
            cursor.execute("ALTER TABLE contractrule ADD COLUMN bonus_groups TEXT")
            conn.commit()
            print("[MIGRATION] Colonne bonus_groups ajoutee avec succes!")
    
    conn.close()


def seed_admin_user():
    """Crée l'utilisateur admin par défaut s'il n'existe pas."""
    with Session(engine) as session:
        statement = select(User).where(User.username == "admin")
        existing = session.exec(statement).first()
        if not existing:
            print("[SEED] Création de l'utilisateur admin par défaut...")
            admin = User(
                username="admin",
                password_hash=hash_password("admin123"),  # Mot de passe par défaut
                display_name="Administrateur",
                role=UserRole.ADMIN,
                is_active=True
            )
            session.add(admin)
            session.commit()
            print("[SEED] Utilisateur admin créé (login: admin / mdp: admin123)")


def _is_local_dev_mode() -> bool:
    """Détermine si on est en mode dev local (pas Railway/prod)."""
    if os.environ.get("RAILWAY_ENVIRONMENT"):
        return False
    if os.environ.get("RFA_ENV", "dev").lower() == "prod":
        return False
    return True


def seed_dev_test_user():
    """
    Crée un utilisateur de test local en environnement dev.
    N'est jamais exécuté sur Railway/prod.
    """
    if not _is_local_dev_mode():
        return

    username = os.environ.get("DEV_TEST_USERNAME", "test")
    password = os.environ.get("DEV_TEST_PASSWORD", "test123")
    role_name = os.environ.get("DEV_TEST_ROLE", "COMMERCIAL").upper()
    display_name = os.environ.get("DEV_TEST_DISPLAY_NAME", "Compte test local")

    try:
        role = UserRole(role_name)
    except ValueError:
        role = UserRole.COMMERCIAL

    with Session(engine) as session:
        statement = select(User).where(User.username == username)
        existing = session.exec(statement).first()
        if existing:
            return

        user = User(
            username=username,
            password_hash=hash_password(password),
            display_name=display_name,
            role=role,
            is_active=True,
        )
        session.add(user)
        session.commit()
        print(f"[SEED DEV] Utilisateur test créé (login: {username} / mdp: {password})")


def init_db():
    """Crée les tables si elles n'existent pas et execute les migrations."""
    # Créer les dossiers uploads si nécessaire
    for d in [UPLOADS_DIR, AVATARS_DIR, LOGOS_DIR, SUPPLIER_LOGOS_DIR, OPENING_DIR, PARTNER_NOTES_DIR]:
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass

    # Migrations SQLite uniquement
    run_migrations()

    # Crée les tables manquantes (sans supprimer l'existant).
    # Les tables Élite et la pub d'ouverture sont exclues : seul leur script SQL les crée.
    # Sur PostgreSQL/Supabase, checkfirst=True évite les conflits de type enum
    try:
        SQLModel.metadata.create_all(engine, tables=metadata_tables_for_create_all(), checkfirst=True)
    except Exception as e:
        print(f"[INIT_DB] create_all warning (tables existent peut-être déjà): {e}")

    run_migrations()
    _ensure_pg_level_baremes_column()
    _ensure_cotisation_year_column()
    _ensure_impayes_tables()
    _ensure_nathalie_adherents_table()
    _ensure_enterprise_watch_tables()
    seed_admin_user()
    seed_dev_test_user()


def _ensure_pg_level_baremes_column():
    """Ajoute level_baremes sur PostgreSQL si la colonne manque (create_all ne l'ajoute pas)."""
    if engine.dialect.name != "postgresql":
        return
    try:
        from sqlalchemy import text
        with engine.begin() as conn:
            conn.execute(text(
                "ALTER TABLE contract ADD COLUMN IF NOT EXISTS level_baremes TEXT"
            ))
    except Exception as e:
        print(f"[INIT_DB] level_baremes PG migration warning: {e}")


def _ensure_cotisation_year_column():
    """Ajoute cotisationsetting.year pour séparer RFA 2025 / 2026."""
    try:
        from sqlalchemy import text
        if engine.dialect.name == "postgresql":
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE cotisationsetting ADD COLUMN IF NOT EXISTS year INTEGER"
                ))
        else:
            # SQLite
            with engine.begin() as conn:
                cols = conn.execute(text("PRAGMA table_info(cotisationsetting)")).fetchall()
                names = {c[1] for c in cols}
                if "year" not in names:
                    conn.execute(text(
                        "ALTER TABLE cotisationsetting ADD COLUMN year INTEGER"
                    ))
                    print("[MIGRATION] Colonne cotisationsetting.year ajoutée")
    except Exception as e:
        print(f"[INIT_DB] cotisation year migration warning: {e}")


def _ensure_impayes_tables():
    """Crée les tables impayés (Supabase / SQLite) si absentes."""
    try:
        from app.services.impayes_service import ensure_tables
        ensure_tables()
    except Exception as e:
        print(f"[INIT_DB] impayes tables warning: {e}")


def _ensure_nathalie_adherents_table():
    """Crée la table annuaire Nathalie (Supabase / SQLite) si absente."""
    try:
        from app.services.nathalie_adherents import ensure_tables
        ensure_tables()
    except Exception as e:
        print(f"[INIT_DB] nathalie_adherents table warning: {e}")


def _ensure_enterprise_watch_tables():
    """Crée les snapshots et alertes de veille légale."""
    try:
        from app.services.enterprise_watch import ensure_tables
        ensure_tables()
    except Exception as e:
        print(f"[INIT_DB] enterprise watch tables warning: {e}")


import contextvars
import threading
from contextlib import contextmanager

# FastAPI entre dans get_session dans un thread et exécute l'endpoint dans un autre.
# Le dict est partagé via une contextvar copiée dans le thread de travail :
# une requête ne tient qu'une connexion, les lectures imbriquées la réutilisent.
_lease_holder = contextvars.ContextVar("db_lease_holder", default=None)
_lease_local = threading.local()


def leased_session():
    # Le thread de l'endpoint prime : son bind est la session de CETTE requête.
    local = getattr(_lease_local, "session", None)
    if local is not None:
        return local
    holder = _lease_holder.get()
    if holder is not None and holder.get("session") is not None:
        return holder["session"]
    return None


def rollback_leased() -> None:
    """Après une erreur SQL avalée : sinon Postgres refuse le reste de la requête."""
    session = leased_session()
    if session is not None:
        session.rollback()


def bind_lease(session):
    """Pose la session sur le thread qui exécute vraiment l'endpoint."""
    previous = getattr(_lease_local, "session", None)
    _lease_local.session = session
    return previous


def unbind_lease(previous):
    if previous is None:
        _lease_local.session = None
    else:
        _lease_local.session = previous


def release_request_connection(session) -> None:
    """Rend la connexion de lecture avant une attente cache.

    Rollback seulement : aucune écriture de cette requête n'est commise.
    Les objets ORM de la session sont périmés ensuite. Le droit a déjà été
    copié en valeurs simples par l'appelant. Le thread ne réutilise plus
    cette session, donc le calcul lourd ouvre la sienne et la referme.
    """
    try:
        if session is not None:
            session.rollback()
    finally:
        unbind_lease(None)


@contextmanager
def lease_session(bind=None):
    """Session propriétaire, ou la session déjà ouverte sur ce thread."""
    current = leased_session()
    if current is not None:
        yield current
        return
    eng = bind if bind is not None else engine
    with Session(eng) as session:
        _lease_local.session = session
        try:
            yield session
        finally:
            _lease_local.session = None


class _SessionExecutor:
    """Exécute sur la session déjà ouverte, sans second checkout ni connection() réentrant."""

    def __init__(self, session: Session):
        self._session = session

    def execute(self, statement, params=None, **kw):
        if params is None:
            return self._session.execute(statement, **kw)
        return self._session.execute(statement, params, **kw)


@contextmanager
def lease_connection(bind=None):
    """SELECT. Si une session de requête est ouverte, pas de second checkout."""
    current = leased_session()
    if current is not None:
        yield _SessionExecutor(current)
        return
    eng = bind if bind is not None else engine
    with eng.connect() as conn:
        yield conn


@contextmanager
def lease_begin(bind=None):
    """
    Écriture courte. Pendant une requête, savepoint puis commit de la session :
    get_session ne commit pas à la fermeture.
    Hors requête, transaction autonome (commit immédiat), comme engine.begin().
    """
    current = leased_session()
    if current is not None:
        with current.begin_nested():
            yield _SessionExecutor(current)
        # get_session ferme la session sans commit : le savepoint seul
        # était annulé, et les impayés / notes / fiches Nathalie disparaissaient.
        current.commit()
        return
    eng = bind if bind is not None else engine
    with eng.begin() as conn:
        yield conn


async def _request_lease_holder():
    holder: dict = {}
    token = _lease_holder.set(holder)
    try:
        yield holder
    finally:
        _lease_holder.reset(token)


def get_session(holder: dict = Depends(_request_lease_holder)):
    """Une connexion pour toute la requête. Les lectures imbriquées la réutilisent."""
    try:
        with Session(engine) as session:
            if holder is not None:
                holder["session"] = session
            try:
                yield session
            finally:
                if holder is not None:
                    holder["session"] = None
    except HTTPException:
        raise
    except Exception as e:
        raise RuntimeError(f"Impossible de se connecter à la base de données: {e}")

