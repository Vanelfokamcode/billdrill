import duckdb
import pandas as pd
from pathlib import Path

DB_PATH = "data/billdrill.duckdb"

class ForensicEngine:
    def __init__(self):
        self.con = duckdb.connect(DB_PATH)

    def detect_zombies(self):
        """
        Règle : CPU moyen < 5% sur toute la période.
        Impact : 100% du coût de l'instance est récupérable.
        """
        query = """
        SELECT 
            ResourceId,
            ResourceType,
            ROUND(SUM(BilledCost), 2) as wasted_amount,
            AVG(x_cpu_avg) as avg_cpu
        FROM focus_billings
        GROUP BY ResourceId, ResourceType
        HAVING avg_cpu < 5 AND wasted_amount > 0
        ORDER BY wasted_amount DESC
        """
        return self.con.execute(query).df()

    def detect_oversized(self):
        """
        Règle : CPU moyen < 20% mais > 5%.
        Impact : On estime 50% d'économie en passant à la taille inférieure.
        """
        query = """
        SELECT 
            ResourceId,
            ResourceType,
            ROUND(SUM(BilledCost), 2) as current_cost,
            ROUND(SUM(BilledCost) * 0.5, 2) as potential_savings,
            AVG(x_cpu_avg) as avg_cpu
        FROM focus_billings
        GROUP BY ResourceId, ResourceType
        HAVING avg_cpu >= 5 AND avg_cpu < 20
        ORDER BY potential_savings DESC
        """
        return self.con.execute(query).df()

    def get_summary(self):
        zombies = self.detect_zombies()
        oversized = self.detect_oversized()
        
        total_zombie_waste = zombies['wasted_amount'].sum()
        total_oversized_savings = oversized['potential_savings'].sum()
        
        return {
            "zombie_count": len(zombies),
            "zombie_waste": total_zombie_waste,
            "oversized_count": len(oversized),
            "oversized_savings": total_oversized_savings,
            "total_potential_savings": total_zombie_waste + total_oversized_savings
        }

if __name__ == "__main__":
    engine = ForensicEngine()
    
    print("🔎 ANALYSE EN COURS...\n")
    
    # 1. Zombies
    zombies = engine.detect_zombies()
    print(f"--- ZOMBIES DÉTECTÉS ({len(zombies)}) ---")
    print(zombies.to_string(index=False))
    
    # 2. Oversized
    oversized = engine.detect_oversized()
    print(f"\n--- OPPORTUNITÉS RIGHT-SIZING ({len(oversized)}) ---")
    print(oversized.to_string(index=False))
    
    # 3. Summary
    summary = engine.get_summary()
    print("\n" + "="*30)
    print(f"💰 ÉCONOMIES TOTALES : ${summary['total_potential_savings']:,.2f}")
    print("="*30)