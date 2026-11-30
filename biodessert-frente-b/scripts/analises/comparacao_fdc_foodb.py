"""
BioDessert DataHub | Frente B - Comparação FooDB x FoodData Central

Verifica se os valores do FooDB repetem os do FoodData Central (SR Legacy e Foundation),
comparando cálcio, potássio e vitamina C em frutas e cacau em pó.

Como usar (a partir da raiz do repositório), depois de rodar scripts/extracao/foodb.py:
    $env:FDC_API_KEY = "sua-chave"
    python scripts/analises/comparacao_fdc_foodb.py
Saídas em data/raw/comparacao/.
"""

import os
import time
from datetime import date

import pandas as pd
import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ARQUIVO_FOODB = os.path.join(RAIZ, "data", "raw", "foodb", "saida", "conteudo_amostra.csv")
PASTA_SAIDA = os.path.join(RAIZ, "data", "raw", "comparacao")
HOJE = date.today().isoformat()
URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
CHAVE = os.environ.get("FDC_API_KEY", "")

# alimento no FooDB: (termo de busca no FDC, palavras obrigatórias, palavras proibidas)
TERMOS = {
    "Strawberry": ("strawberries raw", ["strawberries", "raw"], ["guava"]),
    "Mango": ("mangos raw", ["mango", "raw"], []),
    "Passion fruit": ("passion-fruit raw", ["passion", "raw"], []),
    "Acerola": ("acerola raw", ["acerola", "raw"], []),
    "Cocoa powder": ("cocoa dry powder unsweetened", ["cocoa", "powder"], []),
}
# nome do nutriente no FDC -> nome padronizado
NUTRIENTES_FDC = {"Vitamin C": "Vitamina C", "Potassium": "Potássio", "Calcium": "Cálcio"}
# código do composto no FooDB -> o mesmo nome padronizado (junção pelo código, não pelo nome)
IDS_FOODB = {
    "FDB001224": "Vitamina C",   # L-Ascorbic acid
    "FDBN00042": "Vitamina C",   # vitamina C como nutriente
    "FDB003521": "Potássio",
    "FDB003513": "Cálcio",
}


def buscar_fdc():
    linhas = []
    for alimento, (termo, obrigatorias, proibidas) in TERMOS.items():
        for tipo in ["Foundation", "SR Legacy"]:
            resp = requests.get(URL, params={"api_key": CHAVE, "query": termo,
                                             "dataType": tipo, "pageSize": 5}, timeout=30)
            resp.raise_for_status()
            for f in resp.json().get("foods", []):
                descricao = f.get("description", "")
                d = descricao.lower()
                if not all(p in d for p in obrigatorias) or any(p in d for p in proibidas):
                    continue
                for n in f.get("foodNutrients", []):
                    nome = n.get("nutrientName", "")
                    padrao = next((v for k, v in NUTRIENTES_FDC.items() if nome.startswith(k)), None)
                    if padrao:
                        linhas.append({
                            "alimento": alimento, "nutriente": padrao, "tipo_fdc": tipo,
                            "fdc_id": f.get("fdcId"), "ndb_number": f.get("ndbNumber"),
                            "descricao_fdc": descricao, "valor": n.get("value"),
                            "unidade": n.get("unitName"), "fonte": "FoodData Central (USDA)",
                            "data_consulta": HOJE})
            time.sleep(0.5)
    return pd.DataFrame(linhas)


def valores_foodb():
    c = pd.read_csv(ARQUIVO_FOODB, sep=";")
    c["orig_content"] = pd.to_numeric(c["orig_content"], errors="coerce")
    c = c[c["orig_content"].notna()].copy()
    c["nutriente"] = c["composto_id_foodb"].map(IDS_FOODB)
    c = c[c["nutriente"].notna()]
    return (c.groupby(["alimento", "nutriente"])
             .agg(valores_foodb=("orig_content",
                                 lambda s: ", ".join(f"{v:g}" for v in sorted(set(s)))),
                  unidade_foodb=("orig_unit", "first"),
                  fonte_foodb=("citation", "first"))
             .reset_index())


def main():
    if not CHAVE:
        raise SystemExit("Defina a variável de ambiente FDC_API_KEY (veja o README).")
    os.makedirs(PASTA_SAIDA, exist_ok=True)
    fdc = buscar_fdc()
    fdc.to_csv(os.path.join(PASTA_SAIDA, "fdc_detalhado.csv"),
               sep=";", index=False, encoding="utf-8-sig")
    print(f"{len(fdc)} valores encontrados no FDC")

    fdc_lado = fdc[["alimento", "nutriente", "tipo_fdc", "descricao_fdc", "fdc_id", "valor"]]
    comparacao = (fdc_lado.merge(valores_foodb(), on=["alimento", "nutriente"], how="outer")
                          .sort_values(["alimento", "nutriente", "tipo_fdc"]))
    comparacao.to_csv(os.path.join(PASTA_SAIDA, "comparacao_fdc_foodb.csv"),
                      sep=";", index=False, encoding="utf-8-sig")
    print("\n=== Comparação (FooDB em mg/100 g; FDC por 100 g) ===")
    print(comparacao.to_string(index=False))


if __name__ == "__main__":
    main()
