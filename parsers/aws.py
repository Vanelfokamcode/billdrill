import duckdb
import gzip
import pandas as pd
import json
from pathlib import Path
from datetime import datetime

DB_PATH  = Path("data/billdrill.duckdb")
RAW_DIR  = Path("data/raw")


def parse_tags(row: pd.Series) -> str:
    """
    Sérialise les colonnes de tags en JSON.

    Dans un CUR réel il peut y avoir des dizaines de colonnes
    resource_tags_user_*. On les regroupe dans un seul champ JSON
    pour garder le schema FOCUS propre.

    Ex: {"environment": "prod", "team": "data", "name": "data-server-a1b2"}
    """
    tags = {}
    tag_cols = [c for c in row.index if c.startswith("resource_tags_")]
    for col in tag_cols:
        # "resource_tags_user_environment" → "environment"
        key = col.replace("resource_tags_user_", "").replace("resource_tags_", "")
        val = row[col]
        if pd.notna(val) and val != "":
            tags[key] = val
    return json.dumps(tags)


def normalize_aws(filepath: Path) -> int:
    """
    Parse un fichier AWS CUR et insère les données dans
    la table focus_billings de DuckDB au format FOCUS 1.0.

    Retourne le nombre de lignes insérées.
    """
    print(f"Parsing {filepath.name}...")

    # Lit le CSV compressé
    with gzip.open(filepath, "rt", encoding="utf-8") as f:
        df = pd.read_csv(f)

    print(f"  Colonnes source : {len(df.columns)}")
    print(f"  Lignes source   : {len(df):,}")

    # ── Transformation FOCUS ──────────────────────────────────

    focus_rows = []

    for _, row in df.iterrows():
        focus_rows.append({
            # Période
            "BillingPeriodStart": row["line_item_usage_start_date"],
            "BillingPeriodEnd":   row["line_item_usage_end_date"],

            # Provider
            "Provider":    "AWS",
            "ServiceName": row["line_item_product_code"],

            # Ressource
            "ResourceId":   row["line_item_resource_id"],
            "ResourceType": row.get("product_instance_type", "unknown"),
            "Region":       row.get("product_region", "unknown"),

            # Coûts
            "BilledCost":  float(row["line_item_unblended_cost"]),
            "UsageAmount": float(row["line_item_usage_amount"]),
            "UsageUnit":   "Hours",

            # Tags (JSON sérialisé)
            "Tags": parse_tags(row),

            # Extensions BillDrill (préfixe x_ = convention FOCUS custom)
            "x_cpu_avg":        float(row.get("metric_cpu_avg", 0)),
            "x_cpu_max":        float(row.get("metric_cpu_max", 0)),
            "x_mem_avg":        float(row.get("metric_mem_avg", 0)),
            "x_network_out_gb": float(row.get("metric_network_out_gb", 0)),
            "x_egress_cost":    float(row.get("metric_egress_cost_usd", 0)),
        })

    focus_df = pd.DataFrame(focus_rows)

    # ── Chargement dans DuckDB ────────────────────────────────

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    con.execute("""
        CREATE TABLE IF NOT EXISTS focus_billings (
            -- Période
            BillingPeriodStart TIMESTAMP,
            BillingPeriodEnd   TIMESTAMP,

            -- Provider
            Provider    VARCHAR NOT NULL,
            ServiceName VARCHAR,

            -- Ressource
            ResourceId   VARCHAR,
            ResourceType VARCHAR,
            Region       VARCHAR,

            -- Coûts (FOCUS core)
            BilledCost   DOUBLE NOT NULL,
            UsageAmount  DOUBLE,
            UsageUnit    VARCHAR,

            -- Tags (JSON)
            Tags VARCHAR,

            -- Extensions BillDrill
            x_cpu_avg        DOUBLE,
            x_cpu_max        DOUBLE,
            x_mem_avg        DOUBLE,
            x_network_out_gb DOUBLE,
            x_egress_cost    DOUBLE
        )
    """)

    # Upsert — si on reparse le même fichier, on ne duplique pas
    # Strategy : DELETE par période + INSERT
    if len(focus_df) > 0:
        min_date = focus_df["BillingPeriodStart"].min()
        max_date = focus_df["BillingPeriodEnd"].max()

        con.execute("""
            DELETE FROM focus_billings
            WHERE BillingPeriodStart >= ?
              AND BillingPeriodEnd   <= ?
              AND Provider = 'AWS'
        """, [min_date, max_date])

        con.execute("""
            INSERT INTO focus_billings
            SELECT * FROM focus_df
        """)

    count = con.execute(
        "SELECT COUNT(*) FROM focus_billings"
    ).fetchone()[0]

    con.close()

    print(f"  Lignes insérées : {len(focus_df):,}")
    print(f"  Total en DB     : {count:,}")
    return len(focus_df)


def quick_check() -> None:
    """
    Vérifie que la normalisation est correcte.
    Quelques requêtes de sanity check sur focus_billings.
    """
    con = duckdb.connect(str(DB_PATH), read_only=True)

    print("\n── Coût total par provider ──")
    print(con.execute("""
        SELECT Provider,
               COUNT(DISTINCT ResourceId)          as nb_resources,
               ROUND(SUM(BilledCost), 2)           as total_cost_usd,
               ROUND(AVG(x_cpu_avg), 1)            as avg_cpu_pct
        FROM focus_billings
        GROUP BY Provider
    """).df().to_string(index=False))

    print("\n── Coût total par service ──")
    print(con.execute("""
        SELECT ServiceName,
               ROUND(SUM(BilledCost), 2) as total_usd
        FROM focus_billings
        GROUP BY ServiceName
        ORDER BY total_usd DESC
    """).df().to_string(index=False))

    print("\n── Preview FOCUS (5 lignes) ──")
    print(con.execute("""
        SELECT BillingPeriodStart,
               Provider,
               ResourceId,
               ResourceType,
               ROUND(BilledCost, 4) as BilledCost,
               x_cpu_avg
        FROM focus_billings
        LIMIT 5
    """).df().to_string(index=False))

    print("\n── Répartition CPU (aperçu des zombies potentiels) ──")
    print(con.execute("""
        SELECT
            CASE
                WHEN x_cpu_avg < 5  THEN '< 5% (zombie?)'
                WHEN x_cpu_avg < 20 THEN '5-20% (oversized?)'
                WHEN x_cpu_avg < 60 THEN '20-60% (normal)'
                ELSE '> 60% (healthy)'
            END as cpu_bucket,
            COUNT(DISTINCT ResourceId) as nb_resources,
            ROUND(SUM(BilledCost), 2)  as total_cost_usd
        FROM focus_billings
        GROUP BY cpu_bucket
        ORDER BY MIN(x_cpu_avg)
    """).df().to_string(index=False))

    con.close()


if __name__ == "__main__":
    # Cherche tous les fichiers CUR AWS dans data/raw/
    cur_files = list(RAW_DIR.glob("aws_cur_*.csv.gz"))

    if not cur_files:
        print("Aucun fichier AWS CUR trouvé dans data/raw/")
        print("Lance d'abord : python generator/aws_cur_generator.py")
        exit(1)

    for f in cur_files:
        normalize_aws(f)

    quick_check()