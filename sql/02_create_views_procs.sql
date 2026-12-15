/* ============================================================================
   02_create_views_procs.sql
   Vues métier pour exports paramétrés + fonction de conversion CYYMMDD IBM i.
   ============================================================================ */

USE IBMiHub;
GO

CREATE OR ALTER FUNCTION erp.fn_Convert_CYYMMDD (@DateIBMi CHAR(7))
RETURNS DATE
AS
BEGIN
    IF @DateIBMi IS NULL OR LEN(@DateIBMi) <> 7 OR ISNUMERIC(@DateIBMi) = 0
        RETURN NULL;

    DECLARE @Century INT = CAST(SUBSTRING(@DateIBMi, 1, 1) AS INT);
    DECLARE @Year    INT = (1900 + @Century * 100) + CAST(SUBSTRING(@DateIBMi, 2, 2) AS INT);
    DECLARE @Month   INT = CAST(SUBSTRING(@DateIBMi, 4, 2) AS INT);
    DECLARE @Day     INT = CAST(SUBSTRING(@DateIBMi, 6, 2) AS INT);

    RETURN DATEFROMPARTS(@Year, @Month, @Day);
END;
GO

CREATE OR ALTER VIEW erp.v_Export_Factures_BI AS
SELECT
    f.NumFacture,
    f.Sens,
    t.CodeTiers_IBMi       AS CodeTiers,
    t.RaisonSociale,
    f.DateFacture,
    f.DateEcheance,
    f.Devise,
    f.MontantHT,
    f.MontantTVA,
    f.MontantTTC,
    f.StatutLettrage,
    f.UpdatedAt
FROM erp.Factures f
INNER JOIN erp.Tiers t ON t.TiersID = f.TiersID;
GO

CREATE OR ALTER VIEW erp.v_Export_Factures_CRM AS
SELECT
    f.NumFacture,
    t.CodeTiers_IBMi       AS CodeClient,
    t.RaisonSociale        AS NomClient,
    f.DateFacture,
    f.MontantTTC,
    f.StatutLettrage,
    f.UpdatedAt
FROM erp.Factures f
INNER JOIN erp.Tiers t ON t.TiersID = f.TiersID
WHERE f.Sens = 'VTE';
GO

CREATE OR ALTER VIEW erp.v_Export_Compta_Fixe AS
SELECT
    f.NumFacture,
    f.Sens,
    t.CodeTiers_IBMi       AS CodeTiers,
    f.DateFacture,
    f.MontantHT,
    f.MontantTTC,
    f.Devise,
    f.UpdatedAt
FROM erp.Factures f
INNER JOIN erp.Tiers t ON t.TiersID = f.TiersID;
GO

CREATE OR ALTER VIEW erp.v_Export_Encaissements_TMS AS
SELECT
    e.RefEncaissement,
    f.NumFacture,
    t.CodeTiers_IBMi       AS CodeTiers,
    e.DateReglement,
    l.MontantLettre        AS MontantRegle,
    e.ModeReglement,
    e.RefBancaire,
    e.UpdatedAt
FROM erp.Encaissements e
INNER JOIN erp.Lettrage l ON l.EncaissementID = e.EncaissementID
INNER JOIN erp.Factures f ON f.FactureID = l.FactureID
INNER JOIN erp.Tiers t    ON t.TiersID = f.TiersID;
GO

CREATE OR ALTER VIEW meta.v_Synthese_Flux AS
SELECT
    FluxID,
    Sens,
    IdFluxSource,
    NomFichier,
    Statut,
    NbLignesLues,
    NbLignesIntegrees,
    NbRejets,
    DATEDIFF(MILLISECOND, DateDebut, ISNULL(DateFin, SYSUTCDATETIME())) AS DureeMs,
    DateDebut,
    MessageErreur
FROM meta.Flux_Log;
GO
