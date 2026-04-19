import pandas as pd
import numpy as np
import gzip
import json
from pathlib import Path
from datetime import datetime, timedelta
import random
import string

# --- Config ---
OUTPUT_DIR = Path("data/raw")
SEED = 42
np.random.seed(SEED)
random.seed(SEED)

# Période de génération : 3 mois d'historique
START_DATE = datetime(2025, 11, 1)
END_DATE   = datetime(2026, 1, 31)

# Instances qu'on va simuler
# Format : (instance_type, vcpu, ram_gb, price_hourly)
INSTANCE_CATALOG = [
    ("t3.micro",    2,  1,   0.0104),
    ("t3.small",    2,  2,   0.0208),
    ("t3.medium",   2,  4,   0.0416),
    ("t3.large",    2,  8,   0.0832),
    ("m5.large",    2,  8,   0.1100),
    ("m5.xlarge",   4,  16,  0.2200),
    ("m5.2xlarge",  8,  32,  0.4400),
    ("m5.4xlarge",  16, 64,  0.8800),
    ("r5.large",    2,  16,  0.1460),
    ("r5.xlarge",   4,  32,  0.2920),
    ("r5.2xlarge",  8,  64,  0.5840),
    ("c5.large",    2,  4,   0.0960),
    ("c5.xlarge",   4,  8,   0.1920),
    ("c5.2xlarge",  8,  16,  0.3840),
]

REGIONS = ["eu-west-1", "us-east-1", "eu-central-1"]
TEAMS   = ["data", "backend", "ml", "frontend", "devops"]
ENVS    = ["prod", "staging", "dev"]
SERVICES = ["AmazonEC2", "AmazonRDS", "AmazonS3", "AWSLambda", "AmazonCloudFront"]


def random_resource_id(prefix: str = "i") -> str:
    """Génère un ID de ressource AWS réaliste."""
    suffix = "".join(random.choices(string.hexdigits[:16], k=17))
    return f"{prefix}-{suffix}"


def generate_date_range(start: datetime, end: datetime, freq_hours: int = 24):
    """Génère une liste de timestamps entre start et end."""
    dates = []
    current = start
    while current < end:
        dates.append(current)
        current += timedelta(hours=freq_hours)
    return dates


def generate_ec2_instances(n_instances: int = 25) -> list[dict]:
    """
    Génère la liste des instances EC2 simulées.

    On définit ici le profil de chaque instance :
    - Son type (détermine le prix)
    - Son équipe et environnement
    - Son profil CPU (normal, zombie, surdimensionné)
    """
    instances = []

    for i in range(n_instances):
        inst_type, vcpu, ram, price = random.choice(INSTANCE_CATALOG)
        region = random.choice(REGIONS)
        team   = random.choice(TEAMS)
        env    = random.choice(ENVS)

        # Profil CPU — c'est ici qu'on injecte les zombies
        roll = random.random()

        if roll < 0.20:
            # ZOMBIE : CPU très bas, instance inutile
            cpu_avg = round(random.uniform(0.5, 5.0), 2)
            cpu_max = round(random.uniform(5.0, 12.0), 2)
            mem_avg = round(random.uniform(5.0, 15.0), 2)
            profile = "zombie"

        elif roll < 0.35:
            # SURDIMENSIONNÉ : CPU bas mais pas mort
            cpu_avg = round(random.uniform(5.0, 20.0), 2)
            cpu_max = round(random.uniform(20.0, 40.0), 2)
            mem_avg = round(random.uniform(20.0, 45.0), 2)
            profile = "oversized"

        else:
            # NORMAL : utilisation raisonnable
            cpu_avg = round(random.uniform(25.0, 75.0), 2)
            cpu_max = round(random.uniform(60.0, 95.0), 2)
            mem_avg = round(random.uniform(40.0, 80.0), 2)
            profile = "normal"

        # Egress élevé sur certaines instances (data transfer zombie)
        network_out = round(random.uniform(0.1, 500.0), 2) if random.random() < 0.15 else round(random.uniform(0.1, 10.0), 2)

        instances.append({
            "resource_id":   random_resource_id("i"),
            "instance_type": inst_type,
            "vcpu":          vcpu,
            "ram_gb":        ram,
            "price_hourly":  price,
            "region":        region,
            "team":          team,
            "env":           env,
            "cpu_avg":       cpu_avg,
            "cpu_max":       cpu_max,
            "mem_avg":       mem_avg,
            "network_out_gb": network_out,
            "profile":       profile,  # metadata interne — pas dans le CUR réel
        })

    return instances


def build_cur_rows(instances: list[dict], dates: list[datetime]) -> list[dict]:
    """
    Construit les lignes du CUR.

    Un CUR réel a une ligne par ressource par jour (ou par heure).
    On simule du daily billing — une ligne par instance par jour.

    Le coût journalier = price_hourly × 24h
    avec une légère variation aléatoire pour simuler le réel.
    """
    rows = []

    for date in dates:
        for inst in instances:
            # Coût de base : 24h d'utilisation
            base_cost = inst["price_hourly"] * 24
            # Variation ±5% pour simuler des fluctuations réelles
            cost = base_cost * random.uniform(0.95, 1.05)

            # Frais egress : $0.09/GB sortant (tarif AWS eu-west-1)
            egress_cost = inst["network_out_gb"] * 0.09

            usage_start = date
            usage_end   = date + timedelta(hours=24)

            rows.append({
                # Identifiants
                "line_item_resource_id":      inst["resource_id"],
                "line_item_product_code":     "AmazonEC2",
                "line_item_line_item_type":   "Usage",

                # Usage
                "line_item_usage_type":       f"BoxUsage:{inst['instance_type']}",
                "line_item_usage_amount":     24.0,  # heures
                "line_item_usage_start_date": usage_start.isoformat(),
                "line_item_usage_end_date":   usage_end.isoformat(),

                # Coûts
                "line_item_unblended_cost":   round(cost, 6),
                "line_item_blended_cost":     round(cost * 1.02, 6),

                # Produit
                "product_instance_type":      inst["instance_type"],
                "product_vcpu":               inst["vcpu"],
                "product_memory":             f"{inst['ram_gb']} GiB",
                "product_region":             inst["region"],
                "product_operating_system":   "Linux",

                # Tags
                "resource_tags_user_environment": inst["env"],
                "resource_tags_user_team":        inst["team"],
                "resource_tags_user_name":        f"{inst['team']}-server-{inst['resource_id'][-4:]}",

                # Métriques CloudWatch (dans un vrai setup c'est un fichier séparé)
                # On les inclut ici pour simplifier le Jour 1
                "metric_cpu_avg":             inst["cpu_avg"],
                "metric_cpu_max":             inst["cpu_max"],
                "metric_mem_avg":             inst["mem_avg"],
                "metric_network_in_gb":       round(random.uniform(0.1, 50.0), 2),
                "metric_network_out_gb":      inst["network_out_gb"],
                "metric_egress_cost_usd":     round(egress_cost, 6),
            })

    return rows


def save_cur(rows: list[dict], filename: str) -> Path:
    """
    Sauvegarde le CUR en CSV compressé gzip.
    C'est le format exact qu'AWS livre dans S3.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    path = OUTPUT_DIR / filename

    with gzip.open(path, "wt", encoding="utf-8") as f:
        df.to_csv(f, index=False)

    size_kb = path.stat().st_size / 1024
    print(f"Saved {path} — {len(rows)} rows — {size_kb:.1f} KB")
    return path


def generate_summary(instances: list[dict]) -> None:
    """
    Affiche un résumé de ce qu'on a généré.
    Utile pour vérifier que les zombies sont bien présents.
    """
    profiles = {}
    for inst in instances:
        p = inst["profile"]
        profiles[p] = profiles.get(p, 0) + 1

    total_monthly = sum(
        inst["price_hourly"] * 24 * 30 for inst in instances
    )

    zombie_cost = sum(
        inst["price_hourly"] * 24 * 30
        for inst in instances if inst["profile"] == "zombie"
    )

    print("\n=== Dataset Summary ===")
    print(f"Instances générées : {len(instances)}")
    for profile, count in profiles.items():
        print(f"  {profile:12s} : {count}")
    print(f"\nCoût mensuel simulé  : ${total_monthly:,.2f}")
    print(f"Coût zombies/mois    : ${zombie_cost:,.2f}")
    print(f"Gaspillage potentiel : {zombie_cost/total_monthly*100:.1f}%")
    print("=======================\n")


def save_metadata(instances: list[dict]) -> None:
    """
    Sauvegarde les métadonnées des instances (profils, ground truth).
    Ce fichier est notre "vérité terrain" pour valider les détections.
    En production réelle ce fichier n'existe pas — on le garde pour le dev.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    meta_path = OUTPUT_DIR / "instances_metadata.json"
    with open(meta_path, "w") as f:
        json.dump(instances, f, indent=2)
    print(f"Metadata saved → {meta_path}")


if __name__ == "__main__":
    print("Generating BillDrill synthetic AWS CUR dataset...")
    print(f"Period: {START_DATE.date()} → {END_DATE.date()}")

    # 1. Génère les instances
    instances = generate_ec2_instances(n_instances=25)
    generate_summary(instances)

    # 2. Génère les dates (3 mois, granularité quotidienne)
    dates = generate_date_range(START_DATE, END_DATE, freq_hours=24)
    print(f"Days in dataset : {len(dates)}")

    # 3. Construit les lignes CUR
    rows = build_cur_rows(instances, dates)
    print(f"Total rows      : {len(rows):,}")

    # 4. Sauvegarde
    save_cur(rows, "aws_cur_2025_11_2026_01.csv.gz")
    save_metadata(instances)

    print("\nDone. Lance maintenant :")
    print("  python generator/aws_cur_generator.py")
    print("  → data/raw/aws_cur_2025_11_2026_01.csv.gz")