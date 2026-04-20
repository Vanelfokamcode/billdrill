from fpdf import FPDF
from datetime import datetime

class BillDrillReport(FPDF):
    def header(self):
        self.set_font("Arial", "B", 16)
        # On utilise un tiret simple "-" au lieu de "—"
        self.set_text_color(100, 100, 255) 
        self.cell(0, 10, "BillDrill - Rapport d'Audit FinOps", ln=True, align="C")
        self.ln(10)

    def footer(self):
        self.set_y(-15)
        self.set_font("Arial", "I", 8)
        self.cell(0, 10, f"Page {self.page_no()} | Genere le {datetime.now().strftime('%d/%m/%Y')}", align="C")

def generate_pdf_report(summary, zombies_df):
    pdf = BillDrillReport()
    pdf.add_page()
    
    # 1. Résumé Exécutif
    pdf.set_font("Arial", "B", 14)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 10, "1. Resume Executif", ln=True)
    pdf.ln(2)
    
    pdf.set_font("Arial", "", 12)
    pdf.cell(0, 10, f"- Gaspillage total detecte : ${summary['total_potential_savings']:,.2f}", ln=True)
    pdf.cell(0, 10, f"- Ressources zombies identifiees : {summary['zombie_count']}", ln=True)
    pdf.cell(0, 10, f"- Instances a redimensionner : {summary['oversized_count']}", ln=True)
    pdf.ln(10)
    
    # 2. Tableau des économies
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 10, "2. Top Ressources Zombies", ln=True)
    pdf.ln(2)
    
    # Header du tableau
    pdf.set_fill_color(240, 240, 240)
    pdf.set_font("Arial", "B", 10)
    pdf.cell(70, 10, "ResourceId", 1, 0, 'C', True)
    pdf.cell(60, 10, "Type", 1, 0, 'C', True)
    pdf.cell(50, 10, "Economie Mensuelle", 1, 0, 'C', True)
    pdf.ln()
    
    # Lignes du tableau
    pdf.set_font("Arial", "", 9)
    if not zombies_df.empty:
        # On prend les 15 premiers pour que ça tienne sur une page
        for _, row in zombies_df.head(15).iterrows():
            # Troncature propre de l'ID pour éviter de casser le tableau
            r_id = str(row['ResourceId'])
            r_id = (r_id[:25] + '...') if len(r_id) > 25 else r_id
            
            pdf.cell(70, 10, r_id, 1)
            pdf.cell(60, 10, str(row['ResourceType']), 1)
            pdf.cell(50, 10, f"${row['wasted_amount']:,.2f}", 1, 0, 'R')
            pdf.ln()
    else:
        pdf.cell(180, 10, "Aucune ressource zombie detectee.", 1, 0, 'C')
        
    return bytes(pdf.output())
