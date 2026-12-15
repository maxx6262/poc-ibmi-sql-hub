"""Moteur d'ingestion XML IN : validation XSD, idempotence SHA-256, normalisation et chargement."""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from lxml import etree

from src.utils import (
    NSMAP,
    cyymmdd_to_iso,
    get_connection,
    get_db_mode,
    init_sqlite_schema,
    sha256_file,
)


def _text(node, path: str) -> str | None:
    el = node.find(path, namespaces=NSMAP)
    return el.text.strip() if el is not None and el.text is not None else None


def _table(name: str, mode: str) -> str:
    return name.replace(".", "_") if mode == "sqlite" else name


def _log_anomaly(cur, mode: str, flux_id: int, entite: str, cle: str, code: str, detail: str):
    tbl = _table("meta.Flux_Anomalies", mode)
    cur.execute(
        f"INSERT INTO {tbl} (FluxID, Entite, CleMetier, CodeErreur, DetailErreur) VALUES (?, ?, ?, ?, ?)",
        (flux_id, entite, cle, code, detail),
    )


def ingest_file(xml_path: Path, xsd_schema: etree.XMLSchema, data_dir: Path) -> dict:
    """Traite un fichier XML déposé sur /sas_in."""
    mode = get_db_mode()
    conn = get_connection()
    if mode == "sqlite":
        init_sqlite_schema(conn)
    cur = conn.cursor()

    file_hash = sha256_file(xml_path)
    t_log = _table("meta.Flux_Log", mode)
    t_raw = _table("stg.RawPayload", mode)

    # 1. Contrôle d'idempotence (SHA-256)
    cur.execute(
        f"SELECT FluxID FROM {t_log} WHERE Sens = 'IN' AND HashSHA256 = ? AND Statut IN ('SUCCES', 'PARTIEL')",
        (file_hash,),
    )
    if cur.fetchone():
        cur.execute(
            f"INSERT INTO {t_log} (Sens, NomFichier, HashSHA256, Statut, DateFin, MessageErreur) "
            f"VALUES ('IN', ?, ?, 'DOUBLON', CURRENT_TIMESTAMP, 'Fichier déjà intégré (SHA-256 identique)')",
            (xml_path.name, file_hash),
        )
        conn.commit()
        conn.close()
        rejets_dir = data_dir / "rejets"
        rejets_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(xml_path), str(rejets_dir / f"DOUBLON_{xml_path.name}"))
        return {"file": xml_path.name, "status": "DOUBLON", "integrated": 0, "rejected": 0}

    # 2. Ouverture du log d'exécution
    cur.execute(
        f"INSERT INTO {t_log} (Sens, NomFichier, HashSHA256, Statut) VALUES ('IN', ?, ?, 'EN_COURS')",
        (xml_path.name, file_hash),
    )
    if mode == "sqlite":
        flux_id = cur.lastrowid
    else:
        cur.execute("SELECT CAST(SCOPE_IDENTITY() AS INT)")
        flux_id = cur.fetchone()[0]
    conn.commit()

    # 3. Parsing & Validation XSD
    try:
        xml_bytes = xml_path.read_bytes()
        doc = etree.fromstring(xml_bytes)
        xsd_schema.assertValid(doc)
    except Exception as exc:
        err_msg = f"Validation XML/XSD échouée : {exc}"
        cur.execute(
            f"UPDATE {t_log} SET Statut = 'REJETE', DateFin = CURRENT_TIMESTAMP, MessageErreur = ? WHERE FluxID = ?",
            (err_msg, flux_id),
        )
        conn.commit()
        conn.close()
        rejets_dir = data_dir / "rejets"
        rejets_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(xml_path), str(rejets_dir / xml_path.name))
        return {"file": xml_path.name, "status": "REJETE", "error": err_msg, "integrated": 0, "rejected": 1}

    # 4. Archivage brut en table stg.RawPayload + En-tête
    id_flux_src = _text(doc, "erp:EnTete/erp:IdFlux")
    pgm_src = _text(doc, "erp:EnTete/erp:ProgrammeSource")
    cur.execute(
        f"INSERT INTO {t_raw} (FluxID, XmlContenu) VALUES (?, ?)",
        (flux_id, xml_bytes.decode("utf-8")),
    )

    nb_lues = 0
    nb_ok = 0
    nb_rej = 0

    t_tiers = _table("erp.Tiers", mode)
    t_cmd = _table("erp.Commandes", mode)
    t_prest = _table("erp.Prestations", mode)
    t_fac = _table("erp.Factures", mode)
    t_flig = _table("erp.FactureLignes", mode)
    t_enc = _table("erp.Encaissements", mode)
    t_let = _table("erp.Lettrage", mode)

    # 5a. Tiers
    for node in doc.findall("erp:Donnees/erp:TiersList/erp:Tiers", namespaces=NSMAP):
        nb_lues += 1
        code = _text(node, "erp:CodeTiers")
        ttype = _text(node, "erp:TypeTiers")
        rs = _text(node, "erp:RaisonSociale")
        siret = _text(node, "erp:SIRET")
        pays = _text(node, "erp:Pays")
        actif = 1 if _text(node, "erp:Actif") == "true" else 0
        cur.execute(f"SELECT TiersID FROM {t_tiers} WHERE CodeTiers_IBMi = ?", (code,))
        row = cur.fetchone()
        if row:
            cur.execute(
                f"UPDATE {t_tiers} SET TypeTiers=?, RaisonSociale=?, SIRET=?, Pays=?, Actif=?, UpdatedAt=CURRENT_TIMESTAMP WHERE CodeTiers_IBMi=?",
                (ttype, rs, siret, pays, actif, code),
            )
        else:
            cur.execute(
                f"INSERT INTO {t_tiers} (CodeTiers_IBMi, TypeTiers, RaisonSociale, SIRET, Pays, Actif, FluxID_Creation) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (code, ttype, rs, siret, pays, actif, flux_id),
            )
        nb_ok += 1

    # 5b. Commandes
    for node in doc.findall("erp:Donnees/erp:Commandes/erp:Commande", namespaces=NSMAP):
        nb_lues += 1
        num = _text(node, "erp:NumCommande")
        code_tiers = _text(node, "erp:CodeTiers")
        cur.execute(f"SELECT TiersID FROM {t_tiers} WHERE CodeTiers_IBMi = ?", (code_tiers,))
        t_row = cur.fetchone()
        if not t_row:
            _log_anomaly(cur, mode, flux_id, "Commande", num, "TIERS_INCONNU", f"CodeTiers '{code_tiers}' introuvable")
            nb_rej += 1
            continue
        tiers_id = t_row[0]
        d_cmd = cyymmdd_to_iso(_text(node, "erp:DateCommande"))
        devise = _text(node, "erp:Devise")
        mt_ht = float(_text(node, "erp:MontantHT"))
        statut = _text(node, "erp:Statut")

        cur.execute(f"SELECT CommandeID FROM {t_cmd} WHERE NumCommande = ?", (num,))
        if cur.fetchone():
            cur.execute(
                f"UPDATE {t_cmd} SET TiersID=?, DateCommande=?, Devise=?, MontantHT=?, Statut=?, UpdatedAt=CURRENT_TIMESTAMP WHERE NumCommande=?",
                (tiers_id, d_cmd, devise, mt_ht, statut, num),
            )
        else:
            cur.execute(
                f"INSERT INTO {t_cmd} (NumCommande, TiersID, DateCommande, Devise, MontantHT, Statut, FluxID_Creation) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (num, tiers_id, d_cmd, devise, mt_ht, statut, flux_id),
            )
        nb_ok += 1

    # 5c. Prestations
    for node in doc.findall("erp:Donnees/erp:Prestations/erp:Prestation", namespaces=NSMAP):
        nb_lues += 1
        code_p = _text(node, "erp:CodePrestation")
        num_cmd = _text(node, "erp:NumCommande")
        cur.execute(f"SELECT CommandeID FROM {t_cmd} WHERE NumCommande = ?", (num_cmd,))
        c_row = cur.fetchone()
        if not c_row:
            _log_anomaly(cur, mode, flux_id, "Prestation", f"{code_p}/{num_cmd}", "CMD_INCONNUE", f"Commande '{num_cmd}' introuvable")
            nb_rej += 1
            continue
        cmd_id = c_row[0]
        lib = _text(node, "erp:Libelle")
        qte = float(_text(node, "erp:Quantite"))
        d_real = cyymmdd_to_iso(_text(node, "erp:DateRealisation"))

        cur.execute(f"SELECT PrestationID FROM {t_prest} WHERE CodePrestation=? AND CommandeID=?", (code_p, cmd_id))
        if cur.fetchone():
            cur.execute(
                f"UPDATE {t_prest} SET Libelle=?, Quantite=?, DateRealisation=?, UpdatedAt=CURRENT_TIMESTAMP WHERE CodePrestation=? AND CommandeID=?",
                (lib, qte, d_real, code_p, cmd_id),
            )
        else:
            cur.execute(
                f"INSERT INTO {t_prest} (CodePrestation, CommandeID, Libelle, Quantite, DateRealisation, FluxID_Creation) VALUES (?, ?, ?, ?, ?, ?)",
                (code_p, cmd_id, lib, qte, d_real, flux_id),
            )
        nb_ok += 1

    # 5d. Factures + Lignes
    for node in doc.findall("erp:Donnees/erp:Factures/erp:Facture", namespaces=NSMAP):
        nb_lues += 1
        num_fac = _text(node, "erp:NumFacture")
        code_tiers = _text(node, "erp:CodeTiers")
        cur.execute(f"SELECT TiersID FROM {t_tiers} WHERE CodeTiers_IBMi = ?", (code_tiers,))
        t_row = cur.fetchone()
        if not t_row:
            _log_anomaly(cur, mode, flux_id, "Facture", num_fac, "TIERS_INCONNU", f"CodeTiers '{code_tiers}' introuvable")
            nb_rej += 1
            continue
        tiers_id = t_row[0]

        num_cmd = _text(node, "erp:NumCommande")
        cmd_id = None
        if num_cmd:
            cur.execute(f"SELECT CommandeID FROM {t_cmd} WHERE NumCommande = ?", (num_cmd,))
            c_row = cur.fetchone()
            cmd_id = c_row[0] if c_row else None

        sens = _text(node, "erp:Sens")
        d_fac = cyymmdd_to_iso(_text(node, "erp:DateFacture"))
        d_ech = cyymmdd_to_iso(_text(node, "erp:DateEcheance"))
        devise = _text(node, "erp:Devise")
        mt_ht = Decimal(_text(node, "erp:MontantHT"))
        taux_tva = Decimal(_text(node, "erp:TauxTVA"))
        mt_tva = (mt_ht * taux_tva / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        mt_ttc = (mt_ht + mt_tva).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        cur.execute(f"SELECT FactureID FROM {t_fac} WHERE NumFacture = ?", (num_fac,))
        f_row = cur.fetchone()
        if f_row:
            fac_id = f_row[0]
            if mode == "sqlite":
                cur.execute(
                    f"UPDATE {t_fac} SET Sens=?, TiersID=?, CommandeID=?, DateFacture=?, DateEcheance=?, Devise=?, MontantHT=?, TauxTVA=?, MontantTVA=?, MontantTTC=?, UpdatedAt=CURRENT_TIMESTAMP WHERE FactureID=?",
                    (sens, tiers_id, cmd_id, d_fac, d_ech, devise, float(mt_ht), float(taux_tva), float(mt_tva), float(mt_ttc), fac_id),
                )
            else:
                cur.execute(
                    f"UPDATE {t_fac} SET Sens=?, TiersID=?, CommandeID=?, DateFacture=?, DateEcheance=?, Devise=?, MontantHT=?, TauxTVA=?, UpdatedAt=SYSUTCDATETIME() WHERE FactureID=?",
                    (sens, tiers_id, cmd_id, d_fac, d_ech, devise, float(mt_ht), float(taux_tva), fac_id),
                )
        else:
            if mode == "sqlite":
                cur.execute(
                    f"INSERT INTO {t_fac} (NumFacture, Sens, TiersID, CommandeID, DateFacture, DateEcheance, Devise, MontantHT, TauxTVA, MontantTVA, MontantTTC, FluxID_Creation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (num_fac, sens, tiers_id, cmd_id, d_fac, d_ech, devise, float(mt_ht), float(taux_tva), float(mt_tva), float(mt_ttc), flux_id),
                )
                fac_id = cur.lastrowid
            else:
                cur.execute(
                    f"INSERT INTO {t_fac} (NumFacture, Sens, TiersID, CommandeID, DateFacture, DateEcheance, Devise, MontantHT, TauxTVA, FluxID_Creation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (num_fac, sens, tiers_id, cmd_id, d_fac, d_ech, devise, float(mt_ht), float(taux_tva), flux_id),
                )
                cur.execute("SELECT CAST(SCOPE_IDENTITY() AS INT)")
                fac_id = cur.fetchone()[0]

        # Lignes de facture
        cur.execute(f"DELETE FROM {t_flig} WHERE FactureID = ?", (fac_id,))
        for lig in node.findall("erp:Lignes/erp:Ligne", namespaces=NSMAP):
            num_l = int(lig.attrib["num"])
            cp = lig.attrib["codePrestation"]
            qte = Decimal(lig.attrib["qte"])
            pu = Decimal(lig.attrib["puHT"])
            mt_l = (qte * pu).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if mode == "sqlite":
                cur.execute(
                    f"INSERT INTO {t_flig} (FactureID, NumLigne, CodePrestation, Quantite, PrixUnitaireHT, MontantLigneHT) VALUES (?, ?, ?, ?, ?, ?)",
                    (fac_id, num_l, cp, float(qte), float(pu), float(mt_l)),
                )
            else:
                cur.execute(
                    f"INSERT INTO {t_flig} (FactureID, NumLigne, CodePrestation, Quantite, PrixUnitaireHT) VALUES (?, ?, ?, ?, ?)",
                    (fac_id, num_l, cp, float(qte), float(pu)),
                )
        nb_ok += 1

    # 5e. Encaissements & Lettrage
    for node in doc.findall("erp:Donnees/erp:Encaissements/erp:Encaissement", namespaces=NSMAP):
        nb_lues += 1
        ref_enc = _text(node, "erp:RefEncaissement")
        num_fac = _text(node, "erp:NumFacture")
        cur.execute(f"SELECT FactureID, MontantTTC FROM {t_fac} WHERE NumFacture = ?", (num_fac,))
        f_row = cur.fetchone()
        if not f_row:
            _log_anomaly(cur, mode, flux_id, "Encaissement", ref_enc, "FACTURE_INCONNUE", f"Facture '{num_fac}' introuvable")
            nb_rej += 1
            continue
        fac_id, fac_ttc = f_row[0], Decimal(str(f_row[1]))
        d_reg = cyymmdd_to_iso(_text(node, "erp:DateReglement"))
        mt_reg = Decimal(_text(node, "erp:MontantRegle"))
        mode_reg = _text(node, "erp:ModeReglement")
        ref_bnq = _text(node, "erp:RefBancaire")

        cur.execute(f"SELECT EncaissementID FROM {t_enc} WHERE RefEncaissement = ?", (ref_enc,))
        e_row = cur.fetchone()
        if e_row:
            enc_id = e_row[0]
        else:
            cur.execute(
                f"INSERT INTO {t_enc} (RefEncaissement, DateReglement, MontantTotal, ModeReglement, RefBancaire, FluxID_Creation) VALUES (?, ?, ?, ?, ?, ?)",
                (ref_enc, d_reg, float(mt_reg), mode_reg, ref_bnq, flux_id),
            )
            if mode == "sqlite":
                enc_id = cur.lastrowid
            else:
                cur.execute("SELECT CAST(SCOPE_IDENTITY() AS INT)")
                enc_id = cur.fetchone()[0]

        # Lettrage + Mise à jour statut facture
        cur.execute(f"SELECT LettrageID FROM {t_let} WHERE FactureID=? AND EncaissementID=?", (fac_id, enc_id))
        if not cur.fetchone():
            cur.execute(
                f"INSERT INTO {t_let} (FactureID, EncaissementID, MontantLettre) VALUES (?, ?, ?)",
                (fac_id, enc_id, float(mt_reg)),
            )

        cur.execute(f"SELECT COALESCE(SUM(MontantLettre), 0) FROM {t_let} WHERE FactureID = ?", (fac_id,))
        total_lettre = Decimal(str(cur.fetchone()[0]))
        statut_let = "SOLDEE" if total_lettre >= fac_ttc else ("PARTIELLE" if total_lettre > 0 else "OUVERTE")
        cur.execute(f"UPDATE {t_fac} SET StatutLettrage = ? WHERE FactureID = ?", (statut_let, fac_id))
        nb_ok += 1

    # 6. Clôture du log et archivage
    statut_final = "PARTIEL" if nb_rej > 0 else "SUCCES"
    cur.execute(
        f"""UPDATE {t_log}
            SET IdFluxSource = ?, ProgrammeSource = ?, Statut = ?,
                NbLignesLues = ?, NbLignesIntegrees = ?, NbRejets = ?,
                DateFin = CURRENT_TIMESTAMP
            WHERE FluxID = ?""",
        (id_flux_src, pgm_src, statut_final, nb_lues, nb_ok, nb_rej, flux_id),
    )
    conn.commit()
    conn.close()

    now = datetime.now()
    archive_dir = data_dir / "archive_in" / f"{now:%Y}" / f"{now:%m}"
    archive_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(xml_path), str(archive_dir / xml_path.name))

    return {
        "file": xml_path.name,
        "status": statut_final,
        "read": nb_lues,
        "integrated": nb_ok,
        "rejected": nb_rej,
    }


def run_ingestion(data_dir: Path | None = None, xsd_path: Path | None = None) -> list[dict]:
    """Parcourt /sas_in et ingère tous les fichiers XML présents."""
    data_dir = data_dir or Path(os.getenv("DATA_DIR", "data"))
    xsd_path = xsd_path or Path("schemas_xsd/flux_ibmi_v1.xsd")
    xsd_schema = etree.XMLSchema(etree.parse(str(xsd_path)))

    sas_in = data_dir / "sas_in"
    results = []
    for xml_file in sorted(sas_in.glob("*.xml")):
        results.append(ingest_file(xml_file, xsd_schema, data_dir))
    return results


def main():
    results = run_ingestion()
    if not results:
        print("[Ingest Engine] Aucun fichier XML dans data/sas_in/.")
        return
    for r in results:
        print(
            f"[Ingest Engine] {r['file']} -> {r['status']} "
            f"(intégrés={r.get('integrated', 0)}, rejets={r.get('rejected', 0)})"
        )


if __name__ == "__main__":
    main()
