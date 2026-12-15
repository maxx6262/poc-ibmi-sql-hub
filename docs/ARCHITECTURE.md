# Architecture Technique — POC IBM i -> SQL Hub

## 1. Principes directeurs

1. **Séparation des responsabilités par schémas SQL** :
   - `[stg]` (*Staging*) : conservation brute des fichiers XML reçus (`stg.RawPayload`) pour rejeu ou audit réglementaire (contrôles ITAC / CAC).
   - `[erp]` (*Cœur métier 3NF*) : données normalisées, typées, contraintes d'intégrité référentielle et colonnes calculées persistées (`MontantTVA`, `MontantTTC`).
   - `[meta]` (*Pilotage & Métadonnées*) : journalisation des flux entrants/sortants (`meta.Flux_Log`), anomalies métier (`meta.Flux_Anomalies`), et dictionnaire déclaratif des exports (`meta.Export_Config`, `meta.Export_Colonnes`).
2. **Idempotence garantie** : chaque fichier XML entrant est haché en **SHA-256**. Tout dépôt identique déjà intégré en statut `SUCCES` ou `PARTIEL` est détecté, tracé en statut `DOUBLON` et déplacé en quarantaine (`data/rejets/`).
3. **Zéro code pour ajouter un export** : ajouter un nouvel export (nouvelle application cible, renommage de colonnes, changement d'encodage ou de largeur fixe) consiste uniquement à insérer des lignes dans `meta.Export_Config` et `meta.Export_Colonnes`.

---

## 2. Spécificités IBM i gérées

| Spécificité IBM i | Traitement dans le Hub |
| :--- | :--- |
| **Dates `CYYMMDD`** (7 chiffres, `0` = 19xx, `1` = 20xx) | Validées par expression régulière dans le XSD, puis converties en `DATE` ISO (`YYYY-MM-DD`) via `cyymmdd_to_iso()` (Python) et `erp.fn_Convert_CYYMMDD` (T-SQL). |
| **Encodages hétérogènes** (UTF-8 / ISO-8859-1) | Paramétrables par flux sortant dans `meta.Export_Config.Encodage`. |
| **Fichiers plats colonnés** (interfaces comptables/bancaires) | Formatage déclaratif colonne par colonne (`LongueurFixe`, `Alignement` L/R, `CaractereRemplissage`, format `CENTIMES` sans séparateur décimal). |
| **Lettrage multi-règlements** | Table d'association `erp.Lettrage` (N-N entre `Factures` et `Encaissements`) mettant automatiquement à jour `StatutLettrage` (`OUVERTE`, `PARTIELLE`, `SOLDEE`). |

---

## 3. Modèle relationnel (`[erp]` & `[meta]`)

```text
erp.Tiers (1) ──────────< (N) erp.Commandes (1) ──────< (N) erp.Prestations
   │                             │
   │ (1)                         │ (0..1)
   ▼ (N)                         ▼
erp.Factures (1) ───────< (N) erp.FactureLignes
   │
   │ (1)
   ▼ (N)
erp.Lettrage (N) >────── (1) erp.Encaissements
```

---

## 4. Cycle de vie d'un fichier entrant (`SAS IN`)

1. **Détection** dans `data/sas_in/*.xml`.
2. **Empreinte SHA-256** → si déjà présent dans `meta.Flux_Log`, marquage `DOUBLON` et déplacement vers `data/rejets/`.
3. **Validation XSD** (`schemas_xsd/flux_ibmi_v1.xsd`) → si invalide, marquage `REJETE` avec trace complète et déplacement vers `data/rejets/`.
4. **Archivage brut** dans `stg.RawPayload`.
5. **Intégration tolérante aux anomalies métier** : chaque entité invalide (ex. `CodeTiers` absent) est enregistrée dans `meta.Flux_Anomalies` sans bloquer les enregistrements valides (`Statut = 'PARTIEL'`).
6. **Archivage fichier** dans `data/archive_in/YYYY/MM/`.
