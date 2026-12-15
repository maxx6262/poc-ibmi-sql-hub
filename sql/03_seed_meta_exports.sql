/* ============================================================================
   03_seed_meta_exports.sql
   Paramétrage déclaratif des exports SAS OUT (CSV, XML, Colonné / Largeur fixe)
   ============================================================================ */

USE IBMiHub;
GO

DELETE FROM meta.Export_Colonnes;
DELETE FROM meta.Export_Config;
GO

INSERT INTO meta.Export_Config
    (ExportCode, AppCible, Description, FormatCible, RequeteSQL, Separateur, Encodage, MasqueNomFichier, BaliseRacineXML, BaliseLigneXML, Actif)
VALUES
    ('EXP_BI_FACTURES', 'BI', 'Export CSV complet des factures pour Power BI / Data Warehouse',
     'CSV', 'SELECT * FROM erp.v_Export_Factures_BI ORDER BY DateFacture, NumFacture',
     ';', 'utf-8', 'BI_FACTURES_{YYYYMMDD}_{HHMMSS}.csv', NULL, NULL, 1),

    ('EXP_CRM_VENTES', 'CRM', 'Export XML des factures clients pour synchronisation CRM',
     'XML', 'SELECT * FROM erp.v_Export_Factures_CRM ORDER BY DateFacture, NumFacture',
     NULL, 'utf-8', 'CRM_VENTES_{YYYYMMDD}_{HHMMSS}.xml', 'ExportFacturesCRM', 'Facture', 1),

    ('EXP_COMPTA_FIXE', 'COMPTA', 'Export colonné largeur fixe pour interface comptable (type Anaël/SAP)',
     'FIXED', 'SELECT * FROM erp.v_Export_Compta_Fixe ORDER BY DateFacture, NumFacture',
     NULL, 'iso-8859-1', 'COMPTA_ECR_{YYYYMMDD}_{HHMMSS}.txt', NULL, NULL, 1),

    ('EXP_TMS_TRESO', 'TRESORERIE', 'Export CSV des encaissements lettrés pour outil TMS',
     'CSV', 'SELECT * FROM erp.v_Export_Encaissements_TMS ORDER BY DateReglement, RefEncaissement',
     ';', 'utf-8', 'TMS_ENCAISSEMENTS_{YYYYMMDD}_{HHMMSS}.csv', NULL, NULL, 1);
GO

-- Colonnes pour EXP_BI_FACTURES (CSV)
INSERT INTO meta.Export_Colonnes (ExportCode, Ordre, NomColonneSource, NomColonneCible, LongueurFixe, Alignement, CaractereRemplissage, FormatDateOuNombre)
VALUES
    ('EXP_BI_FACTURES', 1, 'NumFacture',     'NUM_FACTURE',    NULL, NULL, NULL, NULL),
    ('EXP_BI_FACTURES', 2, 'Sens',           'SENS',           NULL, NULL, NULL, NULL),
    ('EXP_BI_FACTURES', 3, 'CodeTiers',      'CODE_TIERS',     NULL, NULL, NULL, NULL),
    ('EXP_BI_FACTURES', 4, 'RaisonSociale',  'RAISON_SOCIALE', NULL, NULL, NULL, NULL),
    ('EXP_BI_FACTURES', 5, 'DateFacture',    'DATE_FACTURE',   NULL, NULL, NULL, 'YYYY-MM-DD'),
    ('EXP_BI_FACTURES', 6, 'MontantHT',      'MONTANT_HT',     NULL, NULL, NULL, 'DEC2'),
    ('EXP_BI_FACTURES', 7, 'MontantTTC',     'MONTANT_TTC',    NULL, NULL, NULL, 'DEC2'),
    ('EXP_BI_FACTURES', 8, 'StatutLettrage', 'STATUT',         NULL, NULL, NULL, NULL);

-- Colonnes pour EXP_CRM_VENTES (XML)
INSERT INTO meta.Export_Colonnes (ExportCode, Ordre, NomColonneSource, NomColonneCible, LongueurFixe, Alignement, CaractereRemplissage, FormatDateOuNombre)
VALUES
    ('EXP_CRM_VENTES', 1, 'NumFacture',     'Numero',       NULL, NULL, NULL, NULL),
    ('EXP_CRM_VENTES', 2, 'CodeClient',     'CodeClient',   NULL, NULL, NULL, NULL),
    ('EXP_CRM_VENTES', 3, 'NomClient',      'RaisonSociale',NULL, NULL, NULL, NULL),
    ('EXP_CRM_VENTES', 4, 'DateFacture',    'DateEmission', NULL, NULL, NULL, 'YYYY-MM-DD'),
    ('EXP_CRM_VENTES', 5, 'MontantTTC',     'TotalTTC',     NULL, NULL, NULL, 'DEC2'),
    ('EXP_CRM_VENTES', 6, 'StatutLettrage', 'Statut',       NULL, NULL, NULL, NULL);

-- Colonnes pour EXP_COMPTA_FIXE (Colonné largeur fixe : 59 caractères par ligne)
INSERT INTO meta.Export_Colonnes (ExportCode, Ordre, NomColonneSource, NomColonneCible, LongueurFixe, Alignement, CaractereRemplissage, FormatDateOuNombre)
VALUES
    ('EXP_COMPTA_FIXE', 1, 'NumFacture',  'NUM_PIECE',   15, 'L', ' ', NULL),
    ('EXP_COMPTA_FIXE', 2, 'Sens',        'JOURNAL',      3, 'L', ' ', NULL),
    ('EXP_COMPTA_FIXE', 3, 'CodeTiers',   'COMPTE_TIERS',10, 'L', ' ', NULL),
    ('EXP_COMPTA_FIXE', 4, 'DateFacture', 'DATE_PIECE',   8, 'L', ' ', 'YYYYMMDD'),
    ('EXP_COMPTA_FIXE', 5, 'MontantHT',   'MT_HT_CTS',   10, 'R', '0', 'CENTIMES'),
    ('EXP_COMPTA_FIXE', 6, 'MontantTTC',  'MT_TTC_CTS',  10, 'R', '0', 'CENTIMES'),
    ('EXP_COMPTA_FIXE', 7, 'Devise',      'DEVISE',       3, 'L', ' ', NULL);

-- Colonnes pour EXP_TMS_TRESO (CSV)
INSERT INTO meta.Export_Colonnes (ExportCode, Ordre, NomColonneSource, NomColonneCible, LongueurFixe, Alignement, CaractereRemplissage, FormatDateOuNombre)
VALUES
    ('EXP_TMS_TRESO', 1, 'RefEncaissement', 'REF_REGLEMENT', NULL, NULL, NULL, NULL),
    ('EXP_TMS_TRESO', 2, 'NumFacture',      'NUM_FACTURE',   NULL, NULL, NULL, NULL),
    ('EXP_TMS_TRESO', 3, 'CodeTiers',       'CODE_TIERS',    NULL, NULL, NULL, NULL),
    ('EXP_TMS_TRESO', 4, 'DateReglement',   'DATE_VALEUR',   NULL, NULL, NULL, 'YYYY-MM-DD'),
    ('EXP_TMS_TRESO', 5, 'MontantRegle',    'MONTANT',       NULL, NULL, NULL, 'DEC2'),
    ('EXP_TMS_TRESO', 6, 'ModeReglement',   'MODE',          NULL, NULL, NULL, NULL),
    ('EXP_TMS_TRESO', 7, 'RefBancaire',     'REF_BANQUE',    NULL, NULL, NULL, NULL);
GO
