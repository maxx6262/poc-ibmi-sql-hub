"""Utilitaires communs : conversions IBM i, hachage SHA-256, connexion DB, formatage."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

XML_NS = "urn:poc:ibmi:erp:v1"
NSMAP = {"erp": XML_NS}


def date_to_cyymmdd(d: date) -> str:
    """Convertit une date Python en format IBM i CYYMMDD (ex: 2026-12-14 -> '1261214')."""
    century = 1 if d.year >= 2000 else 0
    return f"{century}{d.year % 100:02d}{d.month:02d}{d.day:02d}"


def cyymmdd_to_iso(raw: str) -> str:
    """Convertit une date IBM i CYYMMDD (ex: '1261214') en ISO 'YYYY-MM-DD'."""
    raw = raw.strip()
    if len(raw) != 7 or not raw.isdigit():
        raise ValueError(f"Format CYYMMDD invalide : '{raw}'")
    century = int(raw[0])
    year = (1900 + century * 100) + int(raw[1:3])
    month = int(raw[3:5])
    day = int(raw[5:7])
    return date(year, month, day).isoformat()


def sha256_file(path: Path) -> str:
    """Calcule l'empreinte SHA-256 d'un fichier pour garantir l'idempotence."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def format_value(value: Any, fmt: str | None) -> str:
    """Formate une valeur selon la règle déclarée dans meta.Export_Colonnes."""
    if value is None:
        return ""
    if fmt == "YYYYMMDD":
        if isinstance(value, (date, datetime)):
            return value.strftime("%Y%m%d")
        return str(value).replace("-", "")[:8]
    if fmt == "YYYY-MM-DD":
        if isinstance(value, (date, datetime)):
            return value.strftime("%Y-%m-%d")
        return str(value)[:10]
    if fmt == "CENTIMES":
        dec = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return str(int(dec * 100))
    if fmt == "DEC2":
        dec = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{dec:.2f}"
    return str(value)


def format_fixed_field(
    value: Any,
    length: int,
    align: str = "L",
    pad_char: str = " ",
    fmt: str | None = None,
) -> str:
    """Formate un champ en largeur fixe (troncature contrôlée + padding gauche/droite)."""
    s = format_value(value, fmt)
    if len(s) > length:
        s = s[:length]
    pad = (pad_char or " ")[0]
    if (align or "L").upper() == "R":
        return s.rjust(length, pad)
    return s.ljust(length, pad)


def get_db_mode() -> str:
    return os.getenv("DB_MODE", "sqlite").strip().lower()


def get_connection():
    """Retourne une connexion SQL Server (pyodbc) ou SQLite (mode démo local)."""
    mode = get_db_mode()
    if mode == "sqlserver":
        import pyodbc

        driver = os.getenv("MSSQL_DRIVER", "ODBC Driver 18 for SQL Server")
        host = os.getenv("MSSQL_HOST", "localhost")
        port = os.getenv("MSSQL_PORT", "1433")
        db = os.getenv("MSSQL_DB", "IBMiHub")
        user = os.getenv("MSSQL_USER", "sa")
        pwd = os.getenv("MSSQL_PASSWORD", "YourStrong!Passw0rd")
        conn_str = (
            f"DRIVER={{{driver}}};SERVER={host},{port};DATABASE={db};"
            f"UID={user};PWD={pwd};TrustServerCertificate=yes;"
        )
        return pyodbc.connect(conn_str, autocommit=False)

    sqlite_path = Path(os.getenv("SQLITE_PATH", "data/poc_ibmi_hub.db"))
    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(sqlite_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_sqlite_schema(conn: sqlite3.Connection) -> None:
    """Initialise le schéma miroir SQLite (pour exécution démo sans Docker/SQL Server)."""
    ddl = """
    CREATE TABLE IF NOT EXISTS meta_Flux_Log (
        FluxID INTEGER PRIMARY KEY AUTOINCREMENT,
        Sens TEXT NOT NULL CHECK (Sens IN ('IN', 'OUT')),
        IdFluxSource TEXT,
        ProgrammeSource TEXT,
        NomFichier TEXT NOT NULL,
        HashSHA256 TEXT,
        Statut TEXT NOT NULL CHECK (Statut IN ('EN_COURS', 'SUCCES', 'PARTIEL', 'REJETE', 'DOUBLON')),
        NbLignesLues INTEGER NOT NULL DEFAULT 0,
        NbLignesIntegrees INTEGER NOT NULL DEFAULT 0,
        NbRejets INTEGER NOT NULL DEFAULT 0,
        DateDebut TEXT NOT NULL DEFAULT (datetime('now')),
        DateFin TEXT,
        MessageErreur TEXT
    );

    CREATE TABLE IF NOT EXISTS meta_Flux_Anomalies (
        AnomalieID INTEGER PRIMARY KEY AUTOINCREMENT,
        FluxID INTEGER NOT NULL REFERENCES meta_Flux_Log(FluxID),
        Entite TEXT NOT NULL,
        CleMetier TEXT,
        CodeErreur TEXT NOT NULL,
        DetailErreur TEXT NOT NULL,
        DateDetection TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS meta_Export_Config (
        ExportCode TEXT PRIMARY KEY,
        AppCible TEXT NOT NULL,
        Description TEXT,
        FormatCible TEXT NOT NULL CHECK (FormatCible IN ('CSV', 'XML', 'FIXED')),
        RequeteSQL TEXT NOT NULL,
        Separateur TEXT DEFAULT ';',
        Encodage TEXT NOT NULL DEFAULT 'utf-8',
        MasqueNomFichier TEXT NOT NULL,
        BaliseRacineXML TEXT,
        BaliseLigneXML TEXT,
        LastWatermark TEXT,
        Actif INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS meta_Export_Colonnes (
        ExportCode TEXT NOT NULL REFERENCES meta_Export_Config(ExportCode),
        Ordre INTEGER NOT NULL,
        NomColonneSource TEXT NOT NULL,
        NomColonneCible TEXT NOT NULL,
        LongueurFixe INTEGER,
        Alignement TEXT,
        CaractereRemplissage TEXT DEFAULT ' ',
        FormatDateOuNombre TEXT,
        PRIMARY KEY (ExportCode, Ordre)
    );

    CREATE TABLE IF NOT EXISTS stg_RawPayload (
        PayloadID INTEGER PRIMARY KEY AUTOINCREMENT,
        FluxID INTEGER NOT NULL REFERENCES meta_Flux_Log(FluxID),
        XmlContenu TEXT NOT NULL,
        DateReception TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS erp_Tiers (
        TiersID INTEGER PRIMARY KEY AUTOINCREMENT,
        CodeTiers_IBMi TEXT NOT NULL UNIQUE,
        TypeTiers TEXT NOT NULL CHECK (TypeTiers IN ('CLI', 'FRN')),
        RaisonSociale TEXT NOT NULL,
        SIRET TEXT NOT NULL,
        Pays TEXT NOT NULL DEFAULT 'FR',
        Actif INTEGER NOT NULL DEFAULT 1,
        FluxID_Creation INTEGER REFERENCES meta_Flux_Log(FluxID),
        UpdatedAt TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS erp_Commandes (
        CommandeID INTEGER PRIMARY KEY AUTOINCREMENT,
        NumCommande TEXT NOT NULL UNIQUE,
        TiersID INTEGER NOT NULL REFERENCES erp_Tiers(TiersID),
        DateCommande TEXT NOT NULL,
        Devise TEXT NOT NULL DEFAULT 'EUR',
        MontantHT REAL NOT NULL CHECK (MontantHT >= 0),
        Statut TEXT NOT NULL,
        FluxID_Creation INTEGER REFERENCES meta_Flux_Log(FluxID),
        UpdatedAt TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS erp_Prestations (
        PrestationID INTEGER PRIMARY KEY AUTOINCREMENT,
        CodePrestation TEXT NOT NULL,
        CommandeID INTEGER NOT NULL REFERENCES erp_Commandes(CommandeID),
        Libelle TEXT NOT NULL,
        Quantite REAL NOT NULL CHECK (Quantite > 0),
        DateRealisation TEXT NOT NULL,
        FluxID_Creation INTEGER REFERENCES meta_Flux_Log(FluxID),
        UpdatedAt TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (CodePrestation, CommandeID)
    );

    CREATE TABLE IF NOT EXISTS erp_Factures (
        FactureID INTEGER PRIMARY KEY AUTOINCREMENT,
        NumFacture TEXT NOT NULL UNIQUE,
        Sens TEXT NOT NULL CHECK (Sens IN ('ACH', 'VTE')),
        TiersID INTEGER NOT NULL REFERENCES erp_Tiers(TiersID),
        CommandeID INTEGER REFERENCES erp_Commandes(CommandeID),
        DateFacture TEXT NOT NULL,
        DateEcheance TEXT NOT NULL,
        Devise TEXT NOT NULL DEFAULT 'EUR',
        MontantHT REAL NOT NULL CHECK (MontantHT >= 0),
        TauxTVA REAL NOT NULL CHECK (TauxTVA >= 0),
        MontantTVA REAL NOT NULL,
        MontantTTC REAL NOT NULL,
        StatutLettrage TEXT NOT NULL DEFAULT 'OUVERTE',
        FluxID_Creation INTEGER REFERENCES meta_Flux_Log(FluxID),
        UpdatedAt TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS erp_FactureLignes (
        FactureLigneID INTEGER PRIMARY KEY AUTOINCREMENT,
        FactureID INTEGER NOT NULL REFERENCES erp_Factures(FactureID),
        NumLigne INTEGER NOT NULL,
        CodePrestation TEXT NOT NULL,
        Quantite REAL NOT NULL CHECK (Quantite > 0),
        PrixUnitaireHT REAL NOT NULL CHECK (PrixUnitaireHT >= 0),
        MontantLigneHT REAL NOT NULL,
        UNIQUE (FactureID, NumLigne)
    );

    CREATE TABLE IF NOT EXISTS erp_Encaissements (
        EncaissementID INTEGER PRIMARY KEY AUTOINCREMENT,
        RefEncaissement TEXT NOT NULL UNIQUE,
        DateReglement TEXT NOT NULL,
        MontantTotal REAL NOT NULL CHECK (MontantTotal > 0),
        ModeReglement TEXT NOT NULL,
        RefBancaire TEXT NOT NULL,
        FluxID_Creation INTEGER REFERENCES meta_Flux_Log(FluxID),
        UpdatedAt TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS erp_Lettrage (
        LettrageID INTEGER PRIMARY KEY AUTOINCREMENT,
        FactureID INTEGER NOT NULL REFERENCES erp_Factures(FactureID),
        EncaissementID INTEGER NOT NULL REFERENCES erp_Encaissements(EncaissementID),
        MontantLettre REAL NOT NULL CHECK (MontantLettre > 0),
        DateLettrage TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (FactureID, EncaissementID)
    );

    CREATE VIEW IF NOT EXISTS v_Export_Factures_BI AS
    SELECT f.NumFacture, f.Sens, t.CodeTiers_IBMi AS CodeTiers, t.RaisonSociale,
           f.DateFacture, f.DateEcheance, f.Devise, f.MontantHT, f.MontantTVA,
           f.MontantTTC, f.StatutLettrage, f.UpdatedAt
    FROM erp_Factures f JOIN erp_Tiers t ON t.TiersID = f.TiersID;

    CREATE VIEW IF NOT EXISTS v_Export_Factures_CRM AS
    SELECT f.NumFacture, t.CodeTiers_IBMi AS CodeClient, t.RaisonSociale AS NomClient,
           f.DateFacture, f.MontantTTC, f.StatutLettrage, f.UpdatedAt
    FROM erp_Factures f JOIN erp_Tiers t ON t.TiersID = f.TiersID
    WHERE f.Sens = 'VTE';

    CREATE VIEW IF NOT EXISTS v_Export_Compta_Fixe AS
    SELECT f.NumFacture, f.Sens, t.CodeTiers_IBMi AS CodeTiers,
           f.DateFacture, f.MontantHT, f.MontantTTC, f.Devise, f.UpdatedAt
    FROM erp_Factures f JOIN erp_Tiers t ON t.TiersID = f.TiersID;

    CREATE VIEW IF NOT EXISTS v_Export_Encaissements_TMS AS
    SELECT e.RefEncaissement, f.NumFacture, t.CodeTiers_IBMi AS CodeTiers,
           e.DateReglement, l.MontantLettre AS MontantRegle,
           e.ModeReglement, e.RefBancaire, e.UpdatedAt
    FROM erp_Encaissements e
    JOIN erp_Lettrage l ON l.EncaissementID = e.EncaissementID
    JOIN erp_Factures f ON f.FactureID = l.FactureID
    JOIN erp_Tiers t ON t.TiersID = f.TiersID;
    """
    conn.executescript(ddl)

    # Seed export configs if empty
    cur = conn.execute("SELECT COUNT(*) FROM meta_Export_Config")
    if cur.fetchone()[0] == 0:
        conn.executemany(
            """INSERT INTO meta_Export_Config
            (ExportCode, AppCible, Description, FormatCible, RequeteSQL, Separateur, Encodage, MasqueNomFichier, BaliseRacineXML, BaliseLigneXML, Actif)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                ("EXP_BI_FACTURES", "BI", "Export CSV complet des factures pour Power BI",
                 "CSV", "SELECT * FROM v_Export_Factures_BI ORDER BY DateFacture, NumFacture",
                 ";", "utf-8", "BI_FACTURES_{YYYYMMDD}_{HHMMSS}.csv", None, None, 1),
                ("EXP_CRM_VENTES", "CRM", "Export XML des factures clients pour CRM",
                 "XML", "SELECT * FROM v_Export_Factures_CRM ORDER BY DateFacture, NumFacture",
                 None, "utf-8", "CRM_VENTES_{YYYYMMDD}_{HHMMSS}.xml", "ExportFacturesCRM", "Facture", 1),
                ("EXP_COMPTA_FIXE", "COMPTA", "Export colonné largeur fixe pour interface comptable",
                 "FIXED", "SELECT * FROM v_Export_Compta_Fixe ORDER BY DateFacture, NumFacture",
                 None, "iso-8859-1", "COMPTA_ECR_{YYYYMMDD}_{HHMMSS}.txt", None, None, 1),
                ("EXP_TMS_TRESO", "TRESORERIE", "Export CSV des encaissements lettrés pour TMS",
                 "CSV", "SELECT * FROM v_Export_Encaissements_TMS ORDER BY DateReglement, RefEncaissement",
                 ";", "utf-8", "TMS_ENCAISSEMENTS_{YYYYMMDD}_{HHMMSS}.csv", None, None, 1),
            ],
        )
        conn.executemany(
            """INSERT INTO meta_Export_Colonnes
            (ExportCode, Ordre, NomColonneSource, NomColonneCible, LongueurFixe, Alignement, CaractereRemplissage, FormatDateOuNombre)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                ("EXP_BI_FACTURES", 1, "NumFacture", "NUM_FACTURE", None, None, None, None),
                ("EXP_BI_FACTURES", 2, "Sens", "SENS", None, None, None, None),
                ("EXP_BI_FACTURES", 3, "CodeTiers", "CODE_TIERS", None, None, None, None),
                ("EXP_BI_FACTURES", 4, "RaisonSociale", "RAISON_SOCIALE", None, None, None, None),
                ("EXP_BI_FACTURES", 5, "DateFacture", "DATE_FACTURE", None, None, None, "YYYY-MM-DD"),
                ("EXP_BI_FACTURES", 6, "MontantHT", "MONTANT_HT", None, None, None, "DEC2"),
                ("EXP_BI_FACTURES", 7, "MontantTTC", "MONTANT_TTC", None, None, None, "DEC2"),
                ("EXP_BI_FACTURES", 8, "StatutLettrage", "STATUT", None, None, None, None),

                ("EXP_CRM_VENTES", 1, "NumFacture", "Numero", None, None, None, None),
                ("EXP_CRM_VENTES", 2, "CodeClient", "CodeClient", None, None, None, None),
                ("EXP_CRM_VENTES", 3, "NomClient", "RaisonSociale", None, None, None, None),
                ("EXP_CRM_VENTES", 4, "DateFacture", "DateEmission", None, None, None, "YYYY-MM-DD"),
                ("EXP_CRM_VENTES", 5, "MontantTTC", "TotalTTC", None, None, None, "DEC2"),
                ("EXP_CRM_VENTES", 6, "StatutLettrage", "Statut", None, None, None, None),

                ("EXP_COMPTA_FIXE", 1, "NumFacture", "NUM_PIECE", 15, "L", " ", None),
                ("EXP_COMPTA_FIXE", 2, "Sens", "JOURNAL", 3, "L", " ", None),
                ("EXP_COMPTA_FIXE", 3, "CodeTiers", "COMPTE_TIERS", 10, "L", " ", None),
                ("EXP_COMPTA_FIXE", 4, "DateFacture", "DATE_PIECE", 8, "L", " ", "YYYYMMDD"),
                ("EXP_COMPTA_FIXE", 5, "MontantHT", "MT_HT_CTS", 10, "R", "0", "CENTIMES"),
                ("EXP_COMPTA_FIXE", 6, "MontantTTC", "MT_TTC_CTS", 10, "R", "0", "CENTIMES"),
                ("EXP_COMPTA_FIXE", 7, "Devise", "DEVISE", 3, "L", " ", None),

                ("EXP_TMS_TRESO", 1, "RefEncaissement", "REF_REGLEMENT", None, None, None, None),
                ("EXP_TMS_TRESO", 2, "NumFacture", "NUM_FACTURE", None, None, None, None),
                ("EXP_TMS_TRESO", 3, "CodeTiers", "CODE_TIERS", None, None, None, None),
                ("EXP_TMS_TRESO", 4, "DateReglement", "DATE_VALEUR", None, None, None, "YYYY-MM-DD"),
                ("EXP_TMS_TRESO", 5, "MontantRegle", "MONTANT", None, None, None, "DEC2"),
                ("EXP_TMS_TRESO", 6, "ModeReglement", "MODE", None, None, None, None),
                ("EXP_TMS_TRESO", 7, "RefBancaire", "REF_BANQUE", None, None, None, None),
            ],
        )
    conn.commit()
