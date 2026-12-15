/* ============================================================================
   01_create_schemas_tables.sql
   Cible : Microsoft SQL Server 2019 / 2022
   Objet : Création de la base IBMiHub, des schémas [stg], [erp], [meta]
           et du modèle relationnel normalisé (3NF) + tables de pilotage.
   ============================================================================ */

IF DB_ID(N'IBMiHub') IS NULL
BEGIN
    CREATE DATABASE IBMiHub;
END
GO

USE IBMiHub;
GO

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = N'stg')  EXEC(N'CREATE SCHEMA stg');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = N'erp')  EXEC(N'CREATE SCHEMA erp');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = N'meta') EXEC(N'CREATE SCHEMA meta');
GO

/* ----------------------------------------------------------------------------
   SCHÉMA [meta] : Traçabilité, Audit, Anomalies & Paramétrage des Exports
   ---------------------------------------------------------------------------- */

CREATE TABLE meta.Flux_Log (
    FluxID              INT IDENTITY(1,1) PRIMARY KEY,
    Sens                CHAR(3)       NOT NULL CHECK (Sens IN ('IN', 'OUT')),
    IdFluxSource        VARCHAR(64)   NULL,
    ProgrammeSource     VARCHAR(32)   NULL,
    NomFichier          NVARCHAR(255) NOT NULL,
    HashSHA256          CHAR(64)      NULL,
    Statut              VARCHAR(20)   NOT NULL CHECK (Statut IN ('EN_COURS', 'SUCCES', 'PARTIEL', 'REJETE', 'DOUBLON')),
    NbLignesLues        INT           NOT NULL DEFAULT 0,
    NbLignesIntegrees   INT           NOT NULL DEFAULT 0,
    NbRejets            INT           NOT NULL DEFAULT 0,
    DateDebut           DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME(),
    DateFin             DATETIME2(3)  NULL,
    MessageErreur       NVARCHAR(MAX) NULL
);
CREATE UNIQUE INDEX UX_meta_Flux_Log_Hash_IN
    ON meta.Flux_Log (HashSHA256)
    WHERE Sens = 'IN' AND Statut IN ('SUCCES', 'PARTIEL') AND HashSHA256 IS NOT NULL;
GO

CREATE TABLE meta.Flux_Anomalies (
    AnomalieID          INT IDENTITY(1,1) PRIMARY KEY,
    FluxID              INT           NOT NULL REFERENCES meta.Flux_Log(FluxID),
    Entite              VARCHAR(32)   NOT NULL,
    CleMetier           VARCHAR(64)   NULL,
    CodeErreur          VARCHAR(32)   NOT NULL,
    DetailErreur        NVARCHAR(500) NOT NULL,
    DateDetection       DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

CREATE TABLE meta.Export_Config (
    ExportCode          VARCHAR(40)   PRIMARY KEY,
    AppCible            VARCHAR(40)   NOT NULL,
    Description         NVARCHAR(255) NULL,
    FormatCible         VARCHAR(10)   NOT NULL CHECK (FormatCible IN ('CSV', 'XML', 'FIXED')),
    RequeteSQL          NVARCHAR(MAX) NOT NULL,
    Separateur          VARCHAR(5)    NULL DEFAULT ';',
    Encodage            VARCHAR(20)   NOT NULL DEFAULT 'utf-8',
    MasqueNomFichier    VARCHAR(100)  NOT NULL,
    BaliseRacineXML     VARCHAR(50)   NULL,
    BaliseLigneXML      VARCHAR(50)   NULL,
    LastWatermark       DATETIME2(3)  NULL,
    Actif               BIT           NOT NULL DEFAULT 1
);
GO

CREATE TABLE meta.Export_Colonnes (
    ExportCode          VARCHAR(40)   NOT NULL REFERENCES meta.Export_Config(ExportCode),
    Ordre               INT           NOT NULL,
    NomColonneSource    VARCHAR(64)   NOT NULL,
    NomColonneCible     VARCHAR(64)   NOT NULL,
    LongueurFixe        INT           NULL,
    Alignement          CHAR(1)       NULL CHECK (Alignement IN ('L', 'R')),
    CaractereRemplissage CHAR(1)      NULL DEFAULT ' ',
    FormatDateOuNombre  VARCHAR(32)   NULL, -- ex: YYYYMMDD, CENTIMES, DEC2
    PRIMARY KEY (ExportCode, Ordre)
);
GO

/* ----------------------------------------------------------------------------
   SCHÉMA [stg] : Archivage brut des payloads XML reçus de l'IFS IBM i
   ---------------------------------------------------------------------------- */

CREATE TABLE stg.RawPayload (
    PayloadID           INT IDENTITY(1,1) PRIMARY KEY,
    FluxID              INT           NOT NULL REFERENCES meta.Flux_Log(FluxID),
    XmlContenu          XML           NOT NULL,
    DateReception       DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

/* ----------------------------------------------------------------------------
   SCHÉMA [erp] : Modèle métier normalisé (3NF) issu de l'ERP IBM i
   ---------------------------------------------------------------------------- */

CREATE TABLE erp.Tiers (
    TiersID             INT IDENTITY(1,1) PRIMARY KEY,
    CodeTiers_IBMi      VARCHAR(20)   NOT NULL UNIQUE,
    TypeTiers           CHAR(3)       NOT NULL CHECK (TypeTiers IN ('CLI', 'FRN')),
    RaisonSociale       NVARCHAR(150) NOT NULL,
    SIRET               VARCHAR(14)   NOT NULL,
    Pays                CHAR(2)       NOT NULL DEFAULT 'FR',
    Actif               BIT           NOT NULL DEFAULT 1,
    FluxID_Creation     INT           NULL REFERENCES meta.Flux_Log(FluxID),
    UpdatedAt           DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

CREATE TABLE erp.Commandes (
    CommandeID          INT IDENTITY(1,1) PRIMARY KEY,
    NumCommande         VARCHAR(30)   NOT NULL UNIQUE,
    TiersID             INT           NOT NULL REFERENCES erp.Tiers(TiersID),
    DateCommande        DATE          NOT NULL,
    Devise              CHAR(3)       NOT NULL DEFAULT 'EUR',
    MontantHT           DECIMAL(14,2) NOT NULL CHECK (MontantHT >= 0),
    Statut              VARCHAR(20)   NOT NULL,
    FluxID_Creation     INT           NULL REFERENCES meta.Flux_Log(FluxID),
    UpdatedAt           DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

CREATE TABLE erp.Prestations (
    PrestationID        INT IDENTITY(1,1) PRIMARY KEY,
    CodePrestation      VARCHAR(30)   NOT NULL,
    CommandeID          INT           NOT NULL REFERENCES erp.Commandes(CommandeID),
    Libelle             NVARCHAR(150) NOT NULL,
    Quantite            DECIMAL(10,2) NOT NULL CHECK (Quantite > 0),
    DateRealisation     DATE          NOT NULL,
    FluxID_Creation     INT           NULL REFERENCES meta.Flux_Log(FluxID),
    UpdatedAt           DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_erp_Prestations UNIQUE (CodePrestation, CommandeID)
);
GO

CREATE TABLE erp.Factures (
    FactureID           INT IDENTITY(1,1) PRIMARY KEY,
    NumFacture          VARCHAR(30)   NOT NULL UNIQUE,
    Sens                CHAR(3)       NOT NULL CHECK (Sens IN ('ACH', 'VTE')),
    TiersID             INT           NOT NULL REFERENCES erp.Tiers(TiersID),
    CommandeID          INT           NULL REFERENCES erp.Commandes(CommandeID),
    DateFacture         DATE          NOT NULL,
    DateEcheance        DATE          NOT NULL,
    Devise              CHAR(3)       NOT NULL DEFAULT 'EUR',
    MontantHT           DECIMAL(14,2) NOT NULL CHECK (MontantHT >= 0),
    TauxTVA             DECIMAL(5,2)  NOT NULL CHECK (TauxTVA >= 0),
    MontantTVA          AS CAST(ROUND(MontantHT * TauxTVA / 100.0, 2) AS DECIMAL(14,2)) PERSISTED,
    MontantTTC          AS CAST(ROUND(MontantHT * (1 + TauxTVA / 100.0), 2) AS DECIMAL(14,2)) PERSISTED,
    StatutLettrage      VARCHAR(15)   NOT NULL DEFAULT 'OUVERTE' CHECK (StatutLettrage IN ('OUVERTE', 'PARTIELLE', 'SOLDEE')),
    FluxID_Creation     INT           NULL REFERENCES meta.Flux_Log(FluxID),
    UpdatedAt           DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

CREATE TABLE erp.FactureLignes (
    FactureLigneID      INT IDENTITY(1,1) PRIMARY KEY,
    FactureID           INT           NOT NULL REFERENCES erp.Factures(FactureID),
    NumLigne            INT           NOT NULL,
    CodePrestation      VARCHAR(30)   NOT NULL,
    Quantite            DECIMAL(10,2) NOT NULL CHECK (Quantite > 0),
    PrixUnitaireHT      DECIMAL(14,2) NOT NULL CHECK (PrixUnitaireHT >= 0),
    MontantLigneHT      AS CAST(ROUND(Quantite * PrixUnitaireHT, 2) AS DECIMAL(14,2)) PERSISTED,
    CONSTRAINT UQ_erp_FactureLignes UNIQUE (FactureID, NumLigne)
);
GO

CREATE TABLE erp.Encaissements (
    EncaissementID      INT IDENTITY(1,1) PRIMARY KEY,
    RefEncaissement     VARCHAR(40)   NOT NULL UNIQUE,
    DateReglement       DATE          NOT NULL,
    MontantTotal        DECIMAL(14,2) NOT NULL CHECK (MontantTotal > 0),
    ModeReglement       VARCHAR(20)   NOT NULL,
    RefBancaire         VARCHAR(64)   NOT NULL,
    FluxID_Creation     INT           NULL REFERENCES meta.Flux_Log(FluxID),
    UpdatedAt           DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

CREATE TABLE erp.Lettrage (
    LettrageID          INT IDENTITY(1,1) PRIMARY KEY,
    FactureID           INT           NOT NULL REFERENCES erp.Factures(FactureID),
    EncaissementID      INT           NOT NULL REFERENCES erp.Encaissements(EncaissementID),
    MontantLettre       DECIMAL(14,2) NOT NULL CHECK (MontantLettre > 0),
    DateLettrage        DATETIME2(3)  NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_erp_Lettrage UNIQUE (FactureID, EncaissementID)
);
GO
