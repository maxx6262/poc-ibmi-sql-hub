"""Simulateur d'extractions ERP IBM i déposées en XML sur l'IFS (/data/sas_in)."""

from __future__ import annotations

import argparse
import os
import random
from datetime import date, timedelta
from pathlib import Path

from lxml import etree

from src.utils import XML_NS, date_to_cyymmdd

try:
    from faker import Faker
    _fake = Faker("fr_FR")
    Faker.seed(42)
    def _company_name(idx: int) -> str:
        return __company_name(i)
except ImportError:
    _FALLBACK_COMPANIES = [
        "Nord Finance Conseil SAS", "Béthune Logistique SA", "Artois Systèmes SARL",
        "Hauts-de-France Distribution", "Flandres Assurances Mutuelle", "Lille Métropole Services",
        "Valenciennes Industrie SAS", "Arras Gestion Immobilière", "Dunkerque Fret Maritime",
        "Douai Solutions Numériques", "Lens Ingénierie & Audit", "Calais Transit Europe",
    ]
    def _company_name(idx: int) -> str:
        return _FALLBACK_COMPANIES[(idx - 1) % len(_FALLBACK_COMPANIES)]

random.seed(42)


def _el(parent, tag: str, text: str | None = None, **attrib):
    node = etree.SubElement(parent, f"{{{XML_NS}}}{tag}", **attrib)
    if text is not None:
        node.text = str(text)
    return node


def generate_erp_batch(
    output_dir: Path,
    nb_tiers: int = 10,
    nb_factures: int = 15,
    with_anomalies: bool = True,
) -> list[Path]:
    """Génère un lot XML cohérent (Tiers, Commandes, Prestations, Factures, Encaissements)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    today = date.today()
    ts = today.strftime("%Y%m%d")
    generated_files: list[Path] = []

    root = etree.Element(f"{{{XML_NS}}}FluxIBMi", nsmap={None: XML_NS})
    entete = _el(root, "EnTete")
    _el(entete, "IdFlux", f"ERP_FULL_{ts}_001")
    _el(entete, "ProgrammeSource", "PGM_EXP_ERP")
    _el(entete, "DateExtraction", date_to_cyymmdd(today))
    nb_records_el = _el(entete, "NbEnregistrements", "0")

    donnees = _el(root, "Donnees")
    tiers_list_el = _el(donnees, "TiersList")
    commandes_el = _el(donnees, "Commandes")
    prestations_el = _el(donnees, "Prestations")
    factures_el = _el(donnees, "Factures")
    encaissements_el = _el(donnees, "Encaissements")

    tiers_codes: list[tuple[str, str]] = []
    total_records = 0

    # 1. Tiers (Clients & Fournisseurs)
    for i in range(1, nb_tiers + 1):
        ttype = "CLI" if i % 2 == 1 else "FRN"
        code = f"{ttype}{i:04d}"
        tiers_codes.append((code, ttype))
        t_el = _el(tiers_list_el, "Tiers")
        _el(t_el, "CodeTiers", code)
        _el(t_el, "TypeTiers", ttype)
        _el(t_el, "RaisonSociale", _company_name(i))
        _el(t_el, "SIRET", "".join(str(random.randint(0, 9)) for _ in range(14)))
        _el(t_el, "Pays", "FR")
        _el(t_el, "Actif", "true")
        total_records += 1

    prestations_catalogue = [
        ("CONS_DEV", "Développement spécifique IBM i / RPG"),
        ("AUDIT_SI", "Audit architecture et flux financiers"),
        ("MAINT_RUN", "TMA / MCO ERP Anaël"),
        ("FORM_TECH", "Formation technique ILE / SQL"),
    ]

    # 2. Commandes, Prestations, Factures & Encaissements
    for i in range(1, nb_factures + 1):
        code_tiers, ttype = random.choice(tiers_codes)
        sens = "VTE" if ttype == "CLI" else "ACH"
        d_cmd = today - timedelta(days=random.randint(10, 60))
        d_fac = d_cmd + timedelta(days=random.randint(2, 10))
        d_ech = d_fac + timedelta(days=30)

        num_cmd = f"CMD{today.year}-{i:05d}"
        num_fac = f"FA{today.year}-{i:05d}"
        code_prest, lib_prest = random.choice(prestations_catalogue)
        qte = random.randint(1, 5)
        pu = round(random.uniform(450.0, 950.0), 2)
        mt_ht = round(qte * pu, 2)
        tva = 20.00
        mt_ttc = round(mt_ht * (1 + tva / 100.0), 2)

        # Commande
        c_el = _el(commandes_el, "Commande")
        _el(c_el, "NumCommande", num_cmd)
        _el(c_el, "CodeTiers", code_tiers)
        _el(c_el, "DateCommande", date_to_cyymmdd(d_cmd))
        _el(c_el, "Devise", "EUR")
        _el(c_el, "MontantHT", f"{mt_ht:.2f}")
        _el(c_el, "Statut", "FACTUREE")
        total_records += 1

        # Prestation
        p_el = _el(prestations_el, "Prestation")
        _el(p_el, "CodePrestation", code_prest)
        _el(p_el, "NumCommande", num_cmd)
        _el(p_el, "Libelle", lib_prest)
        _el(p_el, "Quantite", f"{qte:.2f}")
        _el(p_el, "DateRealisation", date_to_cyymmdd(d_cmd + timedelta(days=2)))
        total_records += 1

        # Facture + Lignes
        f_el = _el(factures_el, "Facture")
        _el(f_el, "NumFacture", num_fac)
        _el(f_el, "Sens", sens)
        _el(f_el, "CodeTiers", code_tiers)
        _el(f_el, "NumCommande", num_cmd)
        _el(f_el, "DateFacture", date_to_cyymmdd(d_fac))
        _el(f_el, "DateEcheance", date_to_cyymmdd(d_ech))
        _el(f_el, "Devise", "EUR")
        _el(f_el, "MontantHT", f"{mt_ht:.2f}")
        _el(f_el, "TauxTVA", f"{tva:.2f}")
        lignes_el = _el(f_el, "Lignes")
        _el(
            lignes_el,
            "Ligne",
            num="1",
            codePrestation=code_prest,
            qte=f"{qte:.2f}",
            puHT=f"{pu:.2f}",
        )
        total_records += 1

        # Encaissement (70% soldées ou partielles)
        if random.random() < 0.7:
            ratio = 1.0 if random.random() < 0.75 else 0.5
            mt_regle = round(mt_ttc * ratio, 2)
            e_el = _el(encaissements_el, "Encaissement")
            _el(e_el, "RefEncaissement", f"ENC{today.year}-{i:05d}")
            _el(e_el, "NumFacture", num_fac)
            _el(e_el, "DateReglement", date_to_cyymmdd(d_fac + timedelta(days=random.randint(3, 25))))
            _el(e_el, "MontantRegle", f"{mt_regle:.2f}")
            _el(e_el, "ModeReglement", random.choice(["VIR_SEPA", "PRELEVEMENT", "LCR"]))
            _el(e_el, "RefBancaire", f"BNQ-{random.randint(10000000, 99999999)}")
            total_records += 1

    # Injection volontaire d'une anomalie métier (CodeTiers inexistant) dans le lot principal
    if with_anomalies:
        bad_fac = _el(factures_el, "Facture")
        _el(bad_fac, "NumFacture", f"FA{today.year}-99999")
        _el(bad_fac, "Sens", "VTE")
        _el(bad_fac, "CodeTiers", "CLI_INCONNU")
        _el(bad_fac, "DateFacture", date_to_cyymmdd(today))
        _el(bad_fac, "DateEcheance", date_to_cyymmdd(today + timedelta(days=30)))
        _el(bad_fac, "Devise", "EUR")
        _el(bad_fac, "MontantHT", "1000.00")
        _el(bad_fac, "TauxTVA", "20.00")
        l_el = _el(bad_fac, "Lignes")
        _el(l_el, "Ligne", num="1", codePrestation="CONS_DEV", qte="1.00", puHT="1000.00")
        total_records += 1

    nb_records_el.text = str(total_records)

    main_file = output_dir / f"IBMI_ERP_FULL_{ts}_001.xml"
    tree = etree.ElementTree(root)
    tree.write(str(main_file), encoding="utf-8", xml_declaration=True, pretty_print=True)
    generated_files.append(main_file)

    # Injection volontaire d'un fichier XML non conforme XSD (date IBM i invalide)
    if with_anomalies:
        bad_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<FluxIBMi xmlns="{XML_NS}">
  <EnTete>
    <IdFlux>ERP_BAD_{ts}_002</IdFlux>
    <ProgrammeSource>PGM_EXP_ERR</ProgrammeSource>
    <DateExtraction>9999999</DateExtraction>
    <NbEnregistrements>1</NbEnregistrements>
  </EnTete>
  <Donnees/>
</FluxIBMi>
"""
        bad_file = output_dir / f"IBMI_ERP_INVALID_XSD_{ts}_002.xml"
        bad_file.write_text(bad_xml, encoding="utf-8")
        generated_files.append(bad_file)

    return generated_files


def main():
    parser = argparse.ArgumentParser(description="Simulateur d'extractions XML IBM i vers /sas_in")
    parser.add_argument("--tiers", type=int, default=10, help="Nombre de tiers à générer")
    parser.add_argument("--factures", type=int, default=15, help="Nombre de factures à générer")
    parser.add_argument("--no-anomalies", action="store_true", help="Désactive l'injection d'anomalies")
    args = parser.parse_args()

    data_dir = Path(os.getenv("DATA_DIR", "data"))
    files = generate_erp_batch(
        output_dir=data_dir / "sas_in",
        nb_tiers=args.tiers,
        nb_factures=args.factures,
        with_anomalies=not args.no_anomalies,
    )
    print(f"[IBM i Simulator] {len(files)} fichier(s) déposé(s) dans {data_dir / 'sas_in'} :")
    for f in files:
        print(f"  - {f.name}")


if __name__ == "__main__":
    main()
