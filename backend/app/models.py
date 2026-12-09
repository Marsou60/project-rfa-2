"""
Modèles SQLModel pour la base de données.
"""
from sqlmodel import SQLModel, Field, Relationship
from typing import Optional, List, Dict
from datetime import date, datetime, timezone
from enum import Enum
from sqlalchemy import CheckConstraint, Column, DateTime, Index, JSON, UniqueConstraint


class RuleScope(str, Enum):
    """Portée d'une règle."""
    GLOBAL = "GLOBAL"
    TRI = "TRI"


class ContractScope(str, Enum):
    """Type de contrat."""
    ADHERENT = "ADHERENT"
    UNION = "UNION"


class TargetType(str, Enum):
    """Type de cible pour une affectation."""
    CODE_UNION = "CODE_UNION"
    GROUPE_CLIENT = "GROUPE_CLIENT"


class Contract(SQLModel, table=True):
    """Contrat parametrable."""
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    description: Optional[str] = None
    scope: ContractScope = Field(default=ContractScope.ADHERENT, index=True)
    is_default: bool = Field(default=False, index=True)
    is_active: bool = Field(default=True, index=True)
    # Option: utiliser le CA total combine (ACR+DCA+ALLIANCE+EXADIS) pour calculer le taux
    # puis appliquer ce taux a chaque fournisseur individuellement
    use_combined_global_rate: bool = Field(default=False)

    # Barèmes par niveau de contrat (Classique / Silver / Gold).
    # JSON: [{"id":"CLASSIQUE","minGlobal":25000,"maxGlobal":100000,"tiersRfa":[...],"tiersBonus":[...],"tripartitesEnabled":false}, ...]
    # Si renseigné, le CA global choisit le niveau puis chaque plateforme applique les paliers de ce niveau.
    level_baremes: Optional[str] = None
    
    # Règles marketing (format JSON: {"GLOBAL_ACR": {"type": "rate", "rate": 0.007}, ...})
    marketing_rules: Optional[str] = None
    
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    
    # Relations
    rules: List["ContractRule"] = Relationship(back_populates="contract")
    assignments: List["ContractAssignment"] = Relationship(back_populates="contract")


class ContractRule(SQLModel, table=True):
    """Règle d'un contrat (paliers pour une clé)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    contract_id: int = Field(foreign_key="contract.id")
    key: str = Field(index=True)  # ex: GLOBAL_ACR, TRI_DCA_SBS
    scope: RuleScope = Field(index=True)  # GLOBAL ou TRI
    label: str  # Label affiché (repris du field_catalog)
    
    # JSON pour les paliers
    tiers_rfa: Optional[str] = None  # JSON string pour scope=GLOBAL
    tiers_bonus: Optional[str] = None  # JSON string pour scope=GLOBAL
    tiers: Optional[str] = None  # JSON string pour scope=TRI
    bonus_groups: Optional[str] = None  # JSON: [{"groupe_client":"...","bonus_rate":0.03,"label":"..."}]
    
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    
    # Relations
    contract: Contract = Relationship(back_populates="rules")


class ContractAssignment(SQLModel, table=True):
    """Affectation d'un contrat à un Code Union ou Groupe Client."""
    id: Optional[int] = Field(default=None, primary_key=True)
    contract_id: int = Field(foreign_key="contract.id")
    target_type: TargetType = Field(index=True)
    target_value: str = Field(index=True)  # ex: "M0022" ou "GROUPE APA MARSEILLE"
    priority: int = Field(default=50)  # CODE_UNION=100, GROUPE=50
    created_at: datetime = Field(default_factory=datetime.now)
    
    # Relations
    contract: Contract = Relationship(back_populates="assignments")
    
    class Config:
        # Contrainte unique sur (target_type, target_value)
        pass


class OverrideTierType(str, Enum):
    """Type de palier pour un override."""
    RFA = "rfa"
    BONUS = "bonus"
    TRI = "tri"


class ContractOverride(SQLModel, table=True):
    """Override de taux personnalise pour un client ou groupe specifique."""
    id: Optional[int] = Field(default=None, primary_key=True)
    target_type: TargetType = Field(index=True)  # CODE_UNION ou GROUPE_CLIENT
    target_value: str = Field(index=True)        # Le client (code_union) ou groupe concerne
    field_key: str = Field(index=True)           # Ex: "GLOBAL_ACR", "TRI_DCA_SBS"
    tier_type: OverrideTierType                  # "rfa", "bonus", ou "tri"
    custom_tiers: str                            # JSON des paliers personnalises [{min: X, rate: Y}, ...]
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    
    class Config:
        # Contrainte unique sur (target_type, target_value, field_key, tier_type)
        pass


class Ad(SQLModel, table=True):
    """Annonce partenaire ou promotion."""
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(index=True)
    subtitle: Optional[str] = None
    image_url: Optional[str] = None  # URL externe OU chemin local (uploads/ads/xxx.png)
    link_url: Optional[str] = None
    kind: str = Field(default="logo", index=True)  # "logo" ou "promo"
    is_active: bool = Field(default=True, index=True)
    sort_order: int = Field(default=0, index=True)
    start_at: Optional[datetime] = None
    end_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class UserRole(str, Enum):
    """Rôle utilisateur."""
    ADMIN      = "ADMIN"       # Accès complet
    COMMERCIAL = "COMMERCIAL"  # Nicolas + Nathalie uniquement
    ADHERENT   = "ADHERENT"    # Espace client uniquement (futur)


class User(SQLModel, table=True):
    """Utilisateur de l'application."""
    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    password_hash: str  # Hash bcrypt du mot de passe
    display_name: Optional[str] = None
    role: UserRole = Field(default=UserRole.ADHERENT, index=True)
    # Pour les adhérents: leur code_union ou groupe associé
    linked_code_union: Optional[str] = None
    linked_groupe: Optional[str] = None
    # Photo de profil
    avatar_url: Optional[str] = None  # URL ou chemin local (uploads/avatars/xxx.png)
    is_active: bool = Field(default=True, index=True)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTime(timezone=True),
    )
    last_login: Optional[datetime] = Field(default=None, sa_type=DateTime(timezone=True))


class LoginEvent(SQLModel, table=True):
    """Connexion réussie (mot de passe saisi), canal web ou mobile."""
    __tablename__ = "login_events"
    __table_args__ = (
        CheckConstraint(
            "channel IN ('web', 'mobile')",
            name="login_events_channel_check",
        ),
        Index("login_events_user_id_logged_at_idx", "user_id", "logged_at"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int
    logged_at: datetime = Field(sa_type=DateTime(timezone=True))
    channel: str
    user_agent: Optional[str] = None


class SupplierLogo(SQLModel, table=True):
    """Logo d'un fournisseur."""
    id: Optional[int] = Field(default=None, primary_key=True)
    supplier_key: str = Field(index=True, unique=True)  # ex: ACR, DCA, EXADIS, ALLIANCE
    supplier_name: str  # Nom affiche (ex: "ACR", "DCA Distribution")
    image_url: Optional[str] = None  # Chemin local (uploads/supplier_logos/xxx.png)
    is_active: bool = Field(default=True, index=True)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class AppSettings(SQLModel, table=True):
    """Paramètres de l'application."""
    id: Optional[int] = Field(default=None, primary_key=True)
    key: str = Field(index=True, unique=True)
    value: Optional[str] = None
    updated_at: datetime = Field(default_factory=datetime.now)


class CotisationSetting(SQLModel, table=True):
    """Cotisation Union par adhérent/groupe — stockée en DB (partagée browser / Tauri / prod)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    entity_key: str = Field(index=True)   # code_union ou groupe_client — MAJUSCULES
    entity_type: str = Field(index=True)  # 'client' ou 'group'
    amount: float = Field(default=0.0)
    facturee: bool = Field(default=True)
    deduite: bool = Field(default=True)
    # Année RFA : None = legacy 2025 (ClientsPage Excel) ; 2026 = cotisations RFA 2026
    year: Optional[int] = Field(default=None, index=True)
    updated_at: datetime = Field(default_factory=datetime.now)


class BonusSetting(SQLModel, table=True):
    """Bonus exceptionnel par adhérent/groupe — s'ajoute au total RFA (accord direction)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    entity_key: str = Field(index=True)   # code_union ou groupe_client — MAJUSCULES
    entity_type: str = Field(index=True)  # 'client' ou 'group'
    amount: float = Field(default=0.0)
    designation: Optional[str] = Field(default="Bonus exceptionnel — accord direction")
    updated_at: datetime = Field(default_factory=datetime.now)


class RfaFusion(SQLModel, table=True):
    """Plusieurs codes Union dont le CA est additionné pour une seule RFA."""
    __tablename__ = "rfa_fusion"
    id: Optional[int] = Field(default=None, primary_key=True)
    label: str
    contract_id: int = Field(foreign_key="contract.id", index=True)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTime(timezone=True),
    )


class RfaFusionMember(SQLModel, table=True):
    """Un code Union appartient à au plus une fusion."""
    __tablename__ = "rfa_fusion_member"
    id: Optional[int] = Field(default=None, primary_key=True)
    fusion_id: int = Field(foreign_key="rfa_fusion.id", index=True)
    code_union: str = Field(index=True, unique=True)


class EliteGroupe(SQLModel, table=True):
    """Groupe du Contrat Élite 2026. Créé par le script SQL, pas au démarrage."""
    __tablename__ = "elite_groupe"
    __table_args__ = (
        UniqueConstraint("name", "year", name="elite_groupe_name_year_unique"),
        CheckConstraint("year >= 2026 AND year <= 2100", name="elite_groupe_year_check"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    year: int = Field(index=True)
    head_code_union: Optional[str] = None
    head_raison_sociale: Optional[str] = None
    contract_name: str = "Contrat Groupe Élite 2026 (Groupement)"
    period_start: date
    period_end: date
    settlement_due: date
    replaces_individual_rfa: bool = Field(default=True)
    activated: bool = Field(default=False)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTime(timezone=True),
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTime(timezone=True),
    )


class EliteGroupeMember(SQLModel, table=True):
    """Magasin membre d'un groupe Élite. Aucune ligne tant qu'aucun groupe n'est rattaché."""
    __tablename__ = "elite_groupe_member"
    __table_args__ = (
        CheckConstraint("year >= 2026 AND year <= 2100", name="elite_groupe_member_year_check"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    groupe_id: int = Field(foreign_key="elite_groupe.id", index=True)
    year: int = Field(index=True)
    code_union: Optional[str] = Field(default=None, index=True)
    raison_sociale: Optional[str] = None
    ville: Optional[str] = None
    siret: Optional[str] = None
    is_head: bool = Field(default=False)
    sort_order: int = Field(default=0)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTime(timezone=True),
    )


class ElitePlatform(SQLModel, table=True):
    """Les 6 plateformes du contrat. Le CA n'est pas branché."""
    __tablename__ = "elite_platform"
    __table_args__ = (
        CheckConstraint(
            "code IN ('DASIR', 'ALLIANCE', 'DCA', 'EXADIS', 'ACR', 'OTTOGO')",
            name="elite_platform_code_check",
        ),
    )

    code: str = Field(primary_key=True)
    label: str
    sort_order: int = Field(index=True)
    ca_connected: bool = Field(default=False)


class ElitePlatformCa(SQLModel, table=True):
    """CA externe par magasin et plateforme. Table vide pour l'instant."""
    __tablename__ = "elite_platform_ca"
    __table_args__ = (
        UniqueConstraint(
            "member_id",
            "platform",
            "year",
            name="elite_platform_ca_member_platform_year",
        ),
        CheckConstraint(
            "platform IN ('DASIR', 'ALLIANCE', 'DCA', 'EXADIS', 'ACR', 'OTTOGO')",
            name="elite_platform_ca_platform_check",
        ),
        CheckConstraint("ca_ht >= 0", name="elite_platform_ca_nonneg"),
        CheckConstraint("year >= 2026 AND year <= 2100", name="elite_platform_ca_year_check"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="elite_groupe_member.id", index=True)
    platform: str
    year: int
    ca_ht: float = Field(default=0)
    source: str = Field(default="external")


class AppAnnouncement(SQLModel, table=True):
    """Pub d'ouverture. Créée par le script SQL, pas au démarrage."""
    __tablename__ = "app_announcement"
    __table_args__ = (
        CheckConstraint(
            "countdown_seconds >= 1 AND countdown_seconds <= 60",
            name="app_announcement_countdown_check",
        ),
        CheckConstraint(
            "audience IN ('union', 'adherents', 'all')",
            name="app_announcement_audience_check",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    body: str = ""
    benefits: Optional[list] = Field(default=None, sa_column=Column(JSON, nullable=True))
    image_url: Optional[str] = None
    cta_label: Optional[str] = None
    cta_url: Optional[str] = None
    countdown_seconds: int = 5
    audience: str = "adherents"
    is_active: bool = False
    position: int = 0
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTime(timezone=True),
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTime(timezone=True),
    )


class AppAnnouncementView(SQLModel, table=True):
    """Fermeture journalière (Europe/Paris) ou clic sur le bouton de la pub."""
    __tablename__ = "app_announcement_view"
    __table_args__ = (
        UniqueConstraint(
            "announcement_id",
            "user_id",
            "viewed_on",
            name="app_announcement_view_once_per_day",
        ),
        CheckConstraint(
            "channel IN ('web', 'mobile')",
            name="app_announcement_view_channel_check",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    announcement_id: int = Field(foreign_key="app_announcement.id", index=True)
    user_id: int = Field(index=True)
    username: str
    display_name: Optional[str] = None
    viewed_on: date
    viewed_at: Optional[datetime] = Field(default=None, sa_type=DateTime(timezone=True))
    channel: str
    dismissed: bool = False
    cta_clicked: bool = False
    cta_clicked_at: Optional[datetime] = Field(default=None, sa_type=DateTime(timezone=True))




