import streamlit as st
import pandas as pd
import duckdb
from datetime import datetime # <--- Celle-ci manquait
from analyzers.rules import ForensicEngine
from ai.query_engine import ask_billdrill
from engine.forecaster import get_forecast
from reporter.pdf_generator import generate_pdf_report

# ═══════════════════════════════════════════════════════════════════════════════
# CONFIG & STYLE (Ton design préservé)
# ═══════════════════════════════════════════════════════════════════════════════

st.set_page_config(page_title="BillDrill — FinOps Intelligence", layout="wide", page_icon="⚡")

# On réutilise ton bloc CSS (abrégé ici pour la clarté, garde ton bloc complet dans ton fichier)
st.markdown("""
<style>
    :root {
        --bg-primary: #0a0a0f;
        --accent-indigo: #818cf8;
        --bg-card: #16161f;
    }
    .stApp { background: var(--bg-primary); color: white; }
    [data-testid="stMetric"] { background: var(--bg-card); border-radius: 16px; padding: 1.5rem; border: 1px solid rgba(255,255,255,0.1); }
    .chat-message { padding: 1.25rem; border-radius: 16px; margin-bottom: 1rem; border: 1px solid rgba(255,255,255,0.1); background: #1c1c27; }
    .glass-card { background: rgba(22, 22, 31, 0.8); border-radius: 20px; padding: 1.5rem; border: 1px solid rgba(255,255,255,0.1); }
</style>
""", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# LOGIQUE DE DONNÉES RÉELLES
# ═══════════════════════════════════════════════════════════════════════════════

engine = ForensicEngine()
summary = engine.get_summary()

# Pour le graphique de tendance (données réelles de DuckDB)
con = duckdb.connect("data/billdrill.duckdb")
trend_df = con.execute("""
    SELECT CAST(BillingPeriodStart AS DATE) as date, SUM(BilledCost) as cost 
    FROM focus_billings GROUP BY date ORDER BY date
""").df()

# ═══════════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════════════════════════

with st.sidebar:
    st.title("⚡ BillDrill")
    st.info("Ollama: qwen2.5:3b (Local)")
    st.success("DuckDB: Connected")
    st.divider()
    st.metric("Total Recoverable", f"${summary['total_potential_savings']:,.2f}")
    if st.button("🔄 Clear Cache & Rerun"):
        st.cache_data.clear()
        st.rerun()

# ═══════════════════════════════════════════════════════════════════════════════
# MAIN UI
# ═══════════════════════════════════════════════════════════════════════════════

st.title("BillDrill Intelligence")
st.markdown("Analyse FinOps en temps réel sur données locales.")

# KPI
c1, c2, c3, c4 = st.columns(4)
c1.metric("Savings Potential", f"${summary['total_potential_savings']:,.2f}")
c2.metric("Zombie Count", summary['zombie_count'])
c3.metric("Oversized", summary['oversized_count'])
c4.metric("Last Month Spend", f"${trend_df['cost'].sum():,.0f}" if not trend_df.empty else "$0")


# --- SECTION FORECASTING ---
st.divider()
forecast_30d, run_rate = get_forecast()

f1, f2 = st.columns(2)
with f1:
    st.markdown(f"""
    <div class="glass-card">
        <p style="color: #a1a1aa; margin:0;">Prédiction Facture (30j)</p>
        <h2 style="color: #22d3ee; margin:0;">${forecast_30d:,.2f}</h2>
    </div>
    """, unsafe_allow_html=True)
with f2:
    st.markdown(f"""
    <div class="glass-card">
        <p style="color: #a1a1aa; margin:0;">Run Rate Annuel (Projeté)</p>
        <h2 style="color: #fbbf24; margin:0;">${run_rate:,.2f}</h2>
    </div>
    """, unsafe_allow_html=True)

# --- BOUTON EXPORT PDF ---
st.sidebar.divider()
report_pdf = generate_pdf_report(summary, engine.detect_zombies())
st.sidebar.download_button(
    label="📥 Télécharger le Rapport PDF",
    data=report_pdf,
    file_name=f"Audit_FinOps_{datetime.now().strftime('%Y%m%d')}.pdf",
    mime="application/pdf",
    use_container_width=True
)

# Graphique de tendance réel
st.subheader("📈 Spending Trend")
if not trend_df.empty:
    st.area_chart(trend_df.set_index('date'), height=250, width='stretch')
else:
    st.info("Pas encore assez de données pour le graphique.")

st.divider()

# AI CHAT SECTION (Le coeur du projet)
st.subheader("💬 Expert FinOps Virtuel")
query = st.text_input("Pose une question sur tes coûts (ex: 'Quelles sont les instances zombies ?')", placeholder="L'IA va générer le SQL et analyser les résultats...")

if query:
    with st.spinner("L'IA analyse la base de données DuckDB..."):
        answer, df, advice = ask_billdrill(query)
        
        col_left, col_right = st.columns([2, 1])
        
        with col_left:
            st.markdown(f"""
            <div class="chat-message">
                <p style="color: #34d399; font-weight: bold;">🤖 Analyse BillDrill :</p>
                <p>{answer}</p>
            </div>
            """, unsafe_allow_html=True)
            
            if df is not None:
                st.dataframe(df, width='stretch')
        
        with col_right:
            st.markdown(f"""
            <div class="glass-card" style="border-left: 4px solid #fbbf24;">
                <p style="color: #fbbf24; font-weight: bold;">💡 Conseil Expert :</p>
                <p style="font-size: 0.9rem;">{advice}</p>
            </div>
            """, unsafe_allow_html=True)

st.divider()

# DETAILS
st.subheader("📋 Detailed Findings")
tab1, tab2 = st.tabs(["🛡️ Zombies", "📏 Right-sizing"])
with tab1:
    st.dataframe(engine.detect_zombies(), width='stretch')
with tab2:
    st.dataframe(engine.detect_oversized(), width='stretch')