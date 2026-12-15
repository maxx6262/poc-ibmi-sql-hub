"""Script de démonstration bout-en-bout (Simulateur IBM i -> Ingestion -> Exports SAS OUT)."""

from pathlib import Path
import os

os.environ.setdefault("DB_MODE", "sqlite")
os.environ.setdefault("SQLITE_PATH", "data/poc_ibmi_hub.db")
os.environ.setdefault("DATA_DIR", "data")

from src.ibmi_simulator import generate_erp_batch
from src.ingest_engine import run_ingestion
from src.export_engine import run_exports


def main():
    data_dir = Path(os.environ["DATA_DIR"])
    print("=" * 72)
    print("POC IBM i -> SQL Hub : Démonstration complète (XML IN -> SQL -> SAS OUT)")
    print("=" * 72)

    # 1. Simulation dépôt IFS IBM i
    files = generate_erp_batch(data_dir / "sas_in", nb_tiers=8, nb_factures=12, with_anomalies=True)
    print(f"\n[1/3] Simulateur IBM i : {len(files)} fichiers déposés dans data/sas_in/")
    for f in files:
        print(f"      - {f.name}")

    # 2. Ingestion, validation XSD, contrôle anomalies, archivage
    ing_res = run_ingestion(data_dir=data_dir)
    print("\n[2/3] Moteur d'Ingestion :")
    for r in ing_res:
        print(f"      - {r['file']} => {r['status']} (intégrés={r.get('integrated', 0)}, rejets={r.get('rejected', 0)})")

    # 3. Exports paramétrés par métadonnées SQL
    exp_res = run_exports(data_dir=data_dir)
    print("\n[3/3] Moteur d'Export Paramétré (SAS OUT) :")
    for r in exp_res:
        print(f"      - {r['export_code']:<16} [{r['format']:<5}] => {r['rows']:>2} lignes -> {r['output']}")

    print("\nDémo terminée avec succès. Consultez data/sas_out/, data/archive_in/ et data/rejets/.")


if __name__ == "__main__":
    main()
