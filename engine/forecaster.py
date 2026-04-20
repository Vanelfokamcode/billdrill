import duckdb
import pandas as pd
from datetime import datetime, timedelta

def get_forecast():
    con = duckdb.connect("data/billdrill.duckdb")
    
    # 1. On récupère le coût quotidien historique
    df = con.execute("""
        SELECT 
            CAST(BillingPeriodStart AS DATE) as day,
            SUM(BilledCost) as daily_cost
        FROM focus_billings
        GROUP BY day
        ORDER BY day
    """).df()
    
    if len(df) < 2:
        return 0, 0
    
    # 2. Calcul de la tendance (moyenne des 7 derniers jours)
    last_7_days = df.tail(7)
    avg_daily = last_7_days['daily_cost'].mean()
    
    # 3. Projection à 30 jours
    forecast_30d = avg_daily * 30
    
    # 4. Calcul du "Run Rate" annuel
    run_rate_annual = avg_daily * 365
    
    return round(forecast_30d, 2), round(run_rate_annual, 2)