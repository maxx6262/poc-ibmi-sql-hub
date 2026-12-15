"""Moteur d'export paramétré par métadonnées SQL vers /data/sas_out (CSV / XML / Colonné)."""

from __future__ import annotations

import csv
import os
from datetime import datetime
from pathlib import Path

from lxml import etree

from src.utils import (
    format_fixed_field,
    format_value,
    get_connection,
    get_db_mode,
    init_sqlite_schema,
)


def _table(name: str, mode: str) -> str:
    return name.replace(".", "_") if mode == "sqlite" else name


def _render_filename(mask: str, now: datetime) -> str:
    return (
        mask.replace("{YYYYMMDD}", now.strftime("%Y%m%d"))
        .replace("{HHMMSS}", now.strftime("%H%M%S"))
    )


def run_exports(data_dir: Path | None = None) -> list[dict]:
    """Exécute tous les exports actifs déclarés dans meta.Export_Config."""
    data_dir = data_dir or Path(os.getenv("DATA_DIR", "data"))
    mode = get_db_mode()
    conn = get_connection()
    if mode == "sqlite":
        init_sqlite_schema(conn)
    cur = conn.cursor()

    t_cfg = _table("meta.Export_Config", mode)
    t_col = _table("meta.Export_Colonnes", mode)
    t_log = _table("meta.Flux_Log", mode)

    cur.execute(
        f"""SELECT ExportCode, AppCible, FormatCible, RequeteSQL, Separateur,
                   Encodage, MasqueNomFichier, BaliseRacineXML, BaliseLigneXML
            FROM {t_cfg}
            WHERE Actif = 1
            ORDER BY ExportCode"""
    )
    configs = cur.fetchall()
    results = []

    for cfg in configs:
        (
            exp_code,
            app_cible,
            fmt_cible,
            sql_query,
            sep,
            enc,
            mask,
            root_tag,
            row_tag,
        ) = cfg

        cur.execute(
            f"""SELECT Ordre, NomColonneSource, NomColonneCible, LongueurFixe,
                       Alignement, CaractereRemplissage, FormatDateOuNombre
                FROM {t_col}
                WHERE ExportCode = ?
                ORDER BY Ordre""",
            (exp_code,),
        )
        col_specs = cur.fetchall()

        cur.execute(sql_query)
        src_cols = [desc[0] for desc in cur.description]
        rows = [dict(zip(src_cols, r)) for r in cur.fetchall()]

        now = datetime.now()
        out_dir = data_dir / "sas_out" / app_cible.lower()
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / _render_filename(mask, now)

        if fmt_cible == "CSV":
            with out_path.open("w", encoding=enc, newline="") as f:
                writer = csv.writer(f, delimiter=sep or ";")
                writer.writerow([c[2] for c in col_specs])
                for row in rows:
                    writer.writerow([format_value(row.get(c[1]), c[6]) for c in col_specs])

        elif fmt_cible == "XML":
            xml_root = etree.Element(root_tag or "Export")
            xml_root.set("exportCode", exp_code)
            xml_root.set("generatedAt", now.isoformat(timespec="seconds"))
            xml_root.set("count", str(len(rows)))
            for row in rows:
                item_el = etree.SubElement(xml_root, row_tag or "Ligne")
                for c in col_specs:
                    child = etree.SubElement(item_el, c[2])
                    child.text = format_value(row.get(c[1]), c[6])
            etree.ElementTree(xml_root).write(
                str(out_path), encoding=enc, xml_declaration=True, pretty_print=True
            )

        elif fmt_cible == "FIXED":
            lines = []
            for row in rows:
                line = "".join(
                    format_fixed_field(
                        row.get(c[1]),
                        length=int(c[3]),
                        align=c[4] or "L",
                        pad_char=c[5] or " ",
                        fmt=c[6],
                    )
                    for c in col_specs
                )
                lines.append(line)
            out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding=enc)

        # Journalisation OUT + mise à jour Watermark
        cur.execute(
            f"""INSERT INTO {t_log}
                (Sens, IdFluxSource, NomFichier, Statut, NbLignesLues, NbLignesIntegrees, DateFin)
                VALUES ('OUT', ?, ?, 'SUCCES', ?, ?, CURRENT_TIMESTAMP)""",
            (exp_code, str(out_path.relative_to(data_dir)), len(rows), len(rows)),
        )
        cur.execute(
            f"UPDATE {t_cfg} SET LastWatermark = CURRENT_TIMESTAMP WHERE ExportCode = ?",
            (exp_code,),
        )
        conn.commit()

        results.append(
            {
                "export_code": exp_code,
                "format": fmt_cible,
                "rows": len(rows),
                "output": str(out_path),
            }
        )

    conn.close()
    return results


def main():
    results = run_exports()
    for r in results:
        print(f"[Export Engine] {r['export_code']} ({r['format']}) -> {r['rows']} lignes -> {r['output']}")


if __name__ == "__main__":
    main()
