import streamlit as st
import pdfplumber
import pandas as pd
import re

# ==========================================
# DICTIONNAIRE UNIVERSEL (BTP, ÉNERGIE, FINTECH)
# ==========================================
TARGET_VARIABLES = {
    "chiffre_daffaires": ["chiffre d'affaires", "produits d'exploitation"],
    "achats_consommes": ["achats consommes", "achats et autres charges", "achats revendus"],
    "charges_personnel": ["charges de personnel", "frais de personnel"],
    "dotations_amortissements": ["dotations d'exploitation"],
    "resultat_exploitation": ["resultat d'exploitation"],
    "resultat_financier": ["resultat financier"],
    "resultat_courant": ["resultat courant"],
    "resultat_net": ["resultat net", "resultat net de l'ensemble"],
    "actif_immobilise": ["actif immobilise", "total actif immobilise"],
    "immobilisations_incorporelles": ["immobilisations incorporelles"], 
    "immobilisations_corporelles": ["immobilisations corporelles"],     
    "stocks": ["stocks et en-cours", "stocks"],
    "creances_clients": ["creances d'exploitation", "clients et comptes rattaches"],
    "tresorerie_actif": ["tresorerie - actif", "tresorerie actif", "disponibilites"],
    "total_actif": ["total actif"],
    "capitaux_propres": ["capitaux propres", "total capitaux propres", "fonds propres"],
    "dettes_financement": ["dettes de financement", "emprunts et dettes"],
    "passif_circulant": ["passif circulant", "dettes d'exploitation"],
    "dettes_fournisseurs": ["fournisseurs et comptes rattaches"],
    "tresorerie_passif": ["tresorerie - passif", "tresorerie passif", "concours bancaires"],
    "total_passif": ["total passif"]
}

# ==========================================
# UTILITAIRES DE NETTOYAGE
# ==========================================
def clean_text(text):
    """Enlève les accents et standardise le texte pour le matching."""
    if not text or pd.isna(text): return ""
    text = str(text).lower()
    text = text.replace("é", "e").replace("è", "e").replace("ê", "e").replace("ë", "e")
    text = text.replace("à", "a").replace("â", "a")
    text = text.replace("ô", "o")
    text = text.replace("’", "'").replace("`", "'")
    return re.sub(r"\s+", " ", text).strip()

def extract_number(value):
    """Extrait un vrai float depuis une chaîne comptable (gère les négatifs)."""
    if pd.isna(value) or str(value).strip() in ['None', '', '-']: return None
    val_str = re.sub(r'[^\d,\.\-\(\)]', '', str(value))
    if not val_str: return None
    
    is_negative = False
    if '(' in val_str and ')' in val_str:
        is_negative = True
        val_str = val_str.replace('(', '').replace(')', '')
    elif '-' in val_str:
        is_negative = True
        val_str = val_str.replace('-', '')
        
    val_str = val_str.replace(',', '.')
    try:
        num = float(val_str)
        return -num if is_negative else num
    except ValueError:
        return None

def split_two_numbers(line: str):
    """Dernier recours : sépare deux nombres collés par un espace dans du texte brut."""
    s = line.strip()
    neg_matches = re.findall(r'\([\d ]+\)', s)
    if neg_matches:
        vals = []
        for m in neg_matches:
            raw = m.replace('(', '').replace(')', '').replace(' ', '')
            try: vals.append(-float(raw))
            except ValueError: pass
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

def match_variable(label):
    label_clean = clean_text(label)
    for key, keywords in TARGET_VARIABLES.items():
        for kw in keywords:
            if kw in label_clean:
                return key
    return None

# ==========================================
# MOTEUR D'EXTRACTION HYBRIDE
# ==========================================
class GenericFinancialExtractor:
    def __init__(self, pdf_file):
        self.pdf_file = pdf_file

    def extract_features(self) -> pd.DataFrame:
        results = []
        extracted_vars = set()

        with pdfplumber.open(self.pdf_file) as pdf:
            is_consolidated = False
            
            for page in pdf.pages:
                text = page.extract_text()
                if not text: continue
                
                # 1. Tracking du périmètre Consolidé vs Social
                text_lower = text.lower()
                if "comptes consolid" in text_lower:
                    is_consolidated = True
                elif "comptes sociaux" in text_lower:
                    is_consolidated = False

                # 2. MOTEUR A : Recherche dans les vrais tableaux (Haute précision)
                tables = page.extract_tables()
                if tables:
                    for table in tables:
                        for row in table:
                            valid_cells = [str(c).strip() for c in row if c and str(c).strip() not in ["", "None"]]
                            if len(valid_cells) < 2: continue
                            
                            var_key = match_variable(valid_cells[0])
                            if var_key and var_key not in extracted_vars:
                                val_n = extract_number(valid_cells[-2]) if len(valid_cells) >= 3 else extract_number(valid_cells[-1])
                                val_n1 = extract_number(valid_cells[-1]) if len(valid_cells) >= 3 else None
                                
                                results.append({"Indicateur": var_key, "Année N": val_n, "Année N-1": val_n1, "Méthode": "Tableau"})
                                extracted_vars.add(var_key)

                # 3. MOTEUR B : Recherche dans le texte formaté (Secours pour LafargeHolcim)
                for line in text.split('\n'):
                    line_strip = line.strip()
                    
                    # 🔥 LE FILTRE MAGIQUE : La ligne DOIT se terminer par un chiffre ou une parenthèse comptable
                    # Cela ignore automatiquement tout le blabla du rapport de gestion !
                    if not re.search(r'[\d\)]\s*$', line_strip):
                        continue
                        
                    var_key = match_variable(line_strip)
                    if var_key and var_key not in extracted_vars:
                        v1, v2 = split_two_numbers(line_strip)
                        if v1 is not None:
                            results.append({"Indicateur": var_key, "Année N": v1, "Année N-1": v2, "Méthode": "Texte Linéaire"})
                            extracted_vars.add(var_key)

        # 4. Remplir les vides avec des NaN pour le modèle de Machine Learning
        for var in TARGET_VARIABLES.keys():
            if var not in extracted_vars:
                results.append({"Indicateur": var, "Année N": None, "Année N-1": None, "Méthode": "Non Trouvé"})

        return pd.DataFrame(results)

# ==========================================
# INTERFACE GRAPHIQUE STREAMLIT
# ==========================================
st.set_page_config(page_title="Audit ML - Data Extractor", page_icon="🤖", layout="centered")

st.title("🤖 welcome to zakaria Data Extractor : BTP, Énergie & Fintech")
st.markdown("Glissez-déposez un rapport financier (TAQA, LafargeHolcim...) pour extraire la data.")

uploaded_file = st.file_uploader("📂 Choisissez un fichier PDF", type=["pdf"])

if uploaded_file is not None:
    with st.spinner('Analyse hybride (Tableaux + Texte) en cours...'):
        try:
            extractor = GenericFinancialExtractor(uploaded_file)
            df_result = extractor.extract_features()
            
            # Formater les colonnes N et N-1 pour qu'elles s'affichent sans ".0" quand c'est possible
            df_result['Année N'] = df_result['Année N'].apply(lambda x: f"{x:,.2f}".replace(',', ' ') if pd.notnull(x) else x)
            df_result['Année N-1'] = df_result['Année N-1'].apply(lambda x: f"{x:,.2f}".replace(',', ' ') if pd.notnull(x) else x)

            st.success("Extraction terminée ! Dataset prêt pour l'imputation ML.")
            
            st.dataframe(df_result, use_container_width=True)
            
            csv = df_result.to_csv(index=False, encoding='utf-8-sig').encode('utf-8')
            st.download_button(
                label="📥 Télécharger le Dataset (.CSV) , THANK ME LATER !",
                data=csv,
                file_name=f"dataset_ml_{uploaded_file.name}.csv",
                mime="text/csv",
            )
        except Exception as e:
            st.error(f"Une erreur s'est produite : {e}")