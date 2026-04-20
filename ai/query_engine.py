import ollama
import duckdb
import chromadb
import pandas as pd
import re
from pathlib import Path

# Configuration des chemins
DB_PATH = "data/billdrill.duckdb"
CHROMA_PATH = "data/vector_db"

# --- INITIALISATION CHROMA (RAG) ---
chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
collection = chroma_client.get_or_create_collection(name="finops_docs")

if collection.count() == 0:
    collection.add(
        documents=[
            "Le passage de gp2 à gp3 sur AWS réduit les coûts de 20% sans perte de performance.",
            "Les instances Graviton (ARM) sont 40% plus performantes en ratio prix/perf que le x86.",
            "Une instance est considérée comme 'Zombie' si son CPU moyen est inférieur à 5% sur 30 jours.",
            "Le 'Right-sizing' consiste à réduire la taille d'une instance dont le CPU ne dépasse jamais 20%."
        ],
        ids=["doc1", "doc2", "doc3", "doc4"]
    )

def get_finops_advice(query):
    """Cherche un conseil expert dans la base de connaissances local."""
    try:
        results = collection.query(query_texts=[query], n_results=1)
        return results['documents'][0][0] if results['documents'] else "Pas de conseil spécifique trouvé."
    except:
        return "Consultez la documentation FinOps Foundation pour cette ressource."

def clean_sql_output(raw_text):
    """Nettoie la sortie de l'IA pour n'extraire que le SQL pur."""
    # Supprime les blocs de code markdown si présents
    clean = re.sub(r"```sql", "", raw_text)
    clean = re.sub(r"```", "", clean)
    # Ne garde que ce qui commence par SELECT ou WITH
    match = re.search(r"(SELECT|WITH).*", clean, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(0).strip()
    return clean.strip()

def ask_billdrill(question):
    """Transforme une question en SQL, l'exécute et commente le résultat."""
    
    # PROMPT STRICT : On interdit à l'IA de parler, on veut du code.
    SCHEMA_PROMPT = """
    You are a DuckDB SQL generator. Output ONLY the SQL code. No explanation.
    Table: 'focus_billings'
    Columns: BillingPeriodStart, Provider, ServiceName, ResourceId, ResourceType, BilledCost, x_cpu_avg, Tags (JSON)
    Rules:
    - For tags use: json_extract_string(Tags, '$.team')
    - For environment use: json_extract_string(Tags, '$.environment')
    - Zombie = x_cpu_avg < 5
    - Question: """

    try:
        # 1. Génération du SQL
        res = ollama.generate(model='qwen2.5:3b', prompt=f"{SCHEMA_PROMPT} {question}")
        sql = clean_sql_output(res['response'])
        
        # 2. Exécution DuckDB
        con = duckdb.connect(DB_PATH)
        df = con.execute(sql).df()
        
        # 3. RAG : Conseil expert
        advice = get_finops_advice(question)
        
        # 4. Synthèse finale (Explication des chiffres)
        summary_prompt = f"""
        En tant qu'expert FinOps, résume ces données en une phrase simple :
        Question: {question}
        Données: {df.head(5).to_string()}
        """
        summary_res = ollama.generate(model='qwen2.5:3b', prompt=summary_prompt)
        
        return summary_res['response'], df, advice

    except Exception as e:
        return f"Désolé, je n'ai pas pu générer une requête SQL valide. Erreur : {str(e)}", None, "Vérifiez que la base de données est bien initialisée."