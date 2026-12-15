# POC IBM i -> SQL Hub : Intégration & Exports Paramétrés par Métadonnées

![IBM i](https://img.shields.io/badge/Source-IBM%20i%20(IFS%20XML)-054ADA)
![SQL Server](https://img.shields.io/badge/Hub-SQL%20Server%202022-CC2927)
![Python](https://img.shields.io/badge/Orchestrateur-Python%203.11+-3776AB)
![License](https://img.shields.io/badge/License-MIT-green)

Ce projet est un **Proof of Concept (POC) d'architecture d'intégration EAI/ETL** simulant les échanges quotidiens entre un **ERP IBM i (AS/400)** (type Anaël / ERP financier) et un **Hub de données SQL Server** alimentant plusieurs applications tierces (**BI**, **CRM**, **Comptabilité**, **Trésorerie / TMS**).

Il illustre les bonnes pratiques d'industrialisation des flux financiers :
- **Contrats d'interface stricts** : validation XML via schéma **XSD** (`urn:poc:ibmi:erp:v1`) et gestion des spécificités IBM i (dates au format `CYYMMDD`, zones numériques sans séparateur).
- **Idempotence & Auditabilité** : empreinte **SHA-256** empêchant toute double intégration, archivage brut des payloads XML (`stg.RawPayload`), journalisation complète (`meta.Flux_Log`) et suivi granulaire des anomalies (`meta.Flux_Anomalies`).
- **Exports multi-formats pilotés par les métadonnées** : génération de fichiers **CSV**, **XML** et **Colonné / Largeur fixe** sur le `SAS OUT` par simple paramétrage SQL (`meta.Export_Config` & `meta.Export_Colonnes`), sans modification de code.

---

## Architecture globale

```mermaid
flowchart LR
    A["Simulateur ERP IBM i<br/>(dates CYYMMDD, XML IN)"] -->|Dépôt IFS| B[("📁 data/sas_in")]
    B --> C["Moteur d'Ingestion<br/>(SHA-256 + XSD + Normalisation)"]
    C -->|Invalide / Doublon| R[("📁 data/rejets")]
    C -->|Archivage brut| AR[("📁 data/archive_in/YYYY/MM")]
    C -->|Upsert 3NF + Audit| DB[("SQL Server / SQLite<br/>[stg] · [erp] · [meta]")]
    DB --> E["Moteur d'Export Paramétré<br/>(meta.Export_Config & Colonnes)"]
    E -->|CSV| O1[("📁 sas_out/bi")]
    E -->|XML| O2[("📁 sas_out/crm")]
    E -->|Colonné Fixe| O3[("📁 sas_out/compta")]
    E -->|CSV| O4[("📁 sas_out/tresorerie")]
```

Pour le détail complet du modèle relationnel (3NF), du schéma `meta` et des règles de gestion, consulter [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Structure du dépôt

```text
poc-ibmi-sql-hub/
├── docker-compose.yml              # Déploie SQL Server 2022 Developer prêt à l'emploi
├── requirements.txt                # Dépendances Python (lxml, Faker, pyodbc, python-dotenv)
├── .env.example                    # Configuration SQL Server / mode démo SQLite
├── run_demo.py                     # Script de démonstration bout-en-bout en 1 commande
├── docs/
│   └── ARCHITECTURE.md             # Spécifications techniques, MCD/MLD et conventions IBM i
├── schemas_xsd/
│   └── flux_ibmi_v1.xsd            # Contrat XSD de validation des flux XML IN
├── sql/
│   ├── 01_create_schemas_tables.sql # Création base IBMiHub, schémas [stg], [erp], [meta]
│   ├── 02_create_views_procs.sql    # Fonction CYYMMDD + vues d'export & de supervision
│   └── 03_seed_meta_exports.sql     # Paramétrage déclaratif des 4 flux SAS OUT
├── src/
│   ├── utils.py                    # Conversions IBM i, SHA-256, formatage colonné, DB
│   ├── ibmi_simulator.py           # Générateur de lots XML réalistes (+ anomalies)
│   ├── ingest_engine.py            # Validation XSD, idempotence, upsert, quarantaine
│   └── export_engine.py            # Exécution SQL + génération CSV / XML / Colonné
└── data/
    ├── sas_in/                     # IFS simulé (entrée XML)
    ├── archive_in/                 # Archives horodatées (YYYY/MM)
    ├── rejets/                     # Quarantaine (XSD invalide, doublons)
    └── sas_out/                    # Fichiers générés par application cible
```

---

## Démarrage rapide (2 minutes)

### Option A — Mode Démo autonome (sans Docker)

Permet de tester l'intégralité du pipeline (simulation IBM i, validation XSD, gestion des anomalies, exports CSV/XML/Colonné) immédiatement avec une base SQLite miroir :

```bash
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python run_demo.py
```

### Option B — Mode Production avec SQL Server (Docker)

1. Copier `.env.example` en `.env` et passer `DB_MODE=sqlserver`.
2. Lancer SQL Server 2022 :
   ```bash
   docker compose up -d
   ```
3. Initialiser la base `IBMiHub` (schémas, vues, paramétrage exports) :
   ```bash
   docker exec -i poc-ibmi-sqlserver /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -P "YourStrong!Passw0rd" -C -i /scripts/01_create_schemas_tables.sql
   docker exec -i poc-ibmi-sqlserver /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -P "YourStrong!Passw0rd" -C -i /scripts/02_create_views_procs.sql
   docker exec -i poc-ibmi-sqlserver /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -P "YourStrong!Passw0rd" -C -i /scripts/03_seed_meta_exports.sql
   ```
4. Exécuter les briques du pipeline :
   ```bash
   python -m src.ibmi_simulator --tiers 20 --factures 50
   python -m src.ingest_engine
   python -m src.export_engine
   ```

---

## Aperçu des sorties générées (`SAS OUT`)

À partir des mêmes données normalisées en base, le moteur d'export produit 4 flux distincts pilotés uniquement par `meta.Export_Config` et `meta.Export_Colonnes` :

- **BI (`CSV`, UTF-8, séparateur `;`)** :
  ```csv
  NUM_FACTURE;SENS;CODE_TIERS;RAISON_SOCIALE;DATE_FACTURE;MONTANT_HT;MONTANT_TTC;STATUT
  FA2026-00001;VTE;CLI0001;Dupont SA;2026-11-18;1450.00;1740.00;SOLDEE
  ```
- **CRM (`XML`, UTF-8)** :
  ```xml
  <ExportFacturesCRM exportCode="EXP_CRM_VENTES" count="6">
    <Facture>
      <Numero>FA2026-00001</Numero>
      <CodeClient>CLI0001</CodeClient>
      <TotalTTC>1740.00</TotalTTC>
      <Statut>SOLDEE</Statut>
    </Facture>
  </ExportFacturesCRM>
  ```
- **Comptabilité (`FIXED` / Colonné largeur fixe, ISO-8859-1, montants en centimes)** :
  ```text
  FA2026-00001   VTECLI0001   2026111800001450000000174000EUR
  ```
- **Trésorerie / TMS (`CSV`, UTF-8)** : export des encaissements lettrés avec référence bancaire et mode de règlement.

---

## Gestion des anomalies démontrée

Par défaut, `ibmi_simulator.py` injecte volontairement deux cas d'erreur réalistes :
1. **Erreur structurelle (XSD)** : un fichier XML contenant une date IBM i invalide (`9999999`) → rejeté globalement, déplacé dans `data/rejets/` et tracé en statut `REJETE` dans `meta.Flux_Log`.
2. **Erreur métier (intégrité référentielle)** : une facture rattachée à un `CodeTiers` inexistant (`CLI_INCONNU`) → la facture est écartée et consignée dans `meta.Flux_Anomalies` sans bloquer le reste du lot (statut `PARTIEL`).

---

## Auteur

**Maxime Lecoustre** — Expert IBM i & Architecture de Flux Financiers.
