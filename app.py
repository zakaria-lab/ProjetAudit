import streamlit as st
import pdfplumber
import pandas as pd
import re

# ==========================================
# DICTIONNAIRE ET FONCTIONS DE BASE
# ==========================================
TARGET_VARIABLES = {
    "chiffre_daffaires": [r"^chiffre d.?affaires", r"produits d.?exploitation"],
    "achats_consommes": [r"^achats consomm", r"achats et autres charges", r"achats revendus"],
    "charges_personnel": [r"^charges de personnel", r"frais de personnel"],
    "dotations_amortissements": [r"^dotations d.?exploitation"],
    "resultat_exploitation": [r"^r.sultat d.?exploitation"],
    "resultat_financier": [r"^r.sultat financier"],
    "resultat_courant": [r"^r.sultat courant"],
    "resultat_net": [r"^r.sultat net", r"^r.sultat net de l.?ensemble"],
    "actif_immobilise": [r"^actif immobilis.", r"total actif immobilis."],
    "immobilisations_incorporelles": [r"immobilisations incorporelles"], 
    "immobilisations_corporelles": [r"immobilisations corporelles"],     
    "stocks": [r"^stocks et en.cours", r"^stocks"],
    "creances_clients": [r"cr.ances d.?exploitation", r"clients et comptes rattach.s"],
    "tresorerie_actif": [r"tr.sorerie.*actif", r"disponibilit.s"],
    "total_actif": [r"^total actif"],
    "capitaux_propres": [r"^capitaux propres", r"^total capitaux propres", r"fonds propres"],
    "dettes_financement": [r"^dettes de financement", r"emprunts et dettes"],
    "passif_circulant": [r"^passif circulant", r"dettes d.?exploitation"],
    "dettes_fournisseurs": [r"fournisseurs et comptes rattach.s"],
    "tresorerie_passif": [r"tr.sorerie.*passif", r"concours bancaires"],
    "total_passif": [r"^total passif"]
}

def split_two_numbers(line: str):
    s = line.strip()
    neg_matches = re.findall(r'\([\d ]+\)', s)
    if neg_matches:
        vals = []
        for m in neg_matches:
            raw = m.replace('(', '').replace(')', '').replace(' ', '')
            try:
                vals.append(-float(raw))
            except ValueError:
                pass
        if len(vals) >= 2: return vals[0], vals[1]
        elif len(vals) == 1: return vals[0], None
        return None, None

    tail_match = re.search(r'([\d][\d ]+)$', s)
    if not tail_match: return None, None
    tail = tail_match.group(1).strip()
    parts = tail.split(' ')

    def valid_num(ps: list):
        if not ps: return None
        if len(ps[0]) > 3: return None
        for p in ps[1:]:
            if len(p) != 3: return None
        return float(''.join(ps))

    candidates = []
    for cut in range(1, len(parts)):
        lv = valid_num(parts[:cut])
        rv = valid_num(parts[cut:])
        if lv is not None and rv is not None:
            diff = abs(len(''.join(parts[:cut])) - len(''.join(parts[cut:])))
            candidates.append((diff, lv, rv))

    if not candidates: return None, None
    candidates.sort(key=lambda x: x[0])
    _, lv, rv = candidates[0]
    return lv, rv

class GenericFinancialExtractor:
    def __init__(self, pdf_file):
        # Accepte le fichier directement depuis l'uploader Streamlit
        self.pages_text = []
        with pdfplumber.open(pdf_file) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    self.pages_text.append(text)

    def extract_features(self) -> pd.DataFrame:
        results = []
        for variable, patterns in TARGET_VARIABLES.items():
            val_n, val_n1 = None, None
            found = False
            for page_text in self.pages_text:
                for line in page_text.split('\n'):
                    for pattern in patterns:
                        if re.search(pattern, line, re.IGNORECASE):
                            v1, v2 = split_two_numbers(line)
                            if v1 is not None:
                                val_n, val_n1 = v1, v2
                                found = True
                                break
                    if found: break
                if found: break
            results.append({"Indicateur": variable, "Année N": val_n, "Année N-1": val_n1})
        return pd.DataFrame(results)

# ==========================================
# INTERFACE GRAPHIQUE STREAMLIT
# ==========================================
st.set_page_config(page_title="Audit Financier IA", page_icon="📊", layout="centered")

st.title("📊 Extracteur d'États Financiers")
st.markdown("Uploadez un rapport financier (PDF) pour extraire automatiquement les variables clés des états de synthèse consolidés.")

# Widget d'upload
uploaded_file = st.file_uploader("Choisissez un fichier PDF", type=["pdf"])

if uploaded_file is not None:
    with st.spinner('Analyse du document et extraction des données en cours...'):
        try:
            # Lancement de l'extraction
            extractor = GenericFinancialExtractor(uploaded_file)
            df_result = extractor.extract_features()
            
            st.success("Extraction terminée avec succès !")
            
            # Affichage du tableau interactif
            st.dataframe(df_result, use_container_width=True)
            
            # Bouton de téléchargement CSV
            csv = df_result.to_csv(index=False, encoding='utf-8-sig').encode('utf-8')
            st.download_button(
                label="📥 Télécharger les données (CSV)",
                data=csv,
                file_name="donnees_extraites.csv",
                mime="text/csv",
            )
        except Exception as e:
            st.error(f"Une erreur s'est produite lors de la lecture du fichier : {e}")