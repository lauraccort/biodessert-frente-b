"""
BioDessert DataHub | Frente B - Fichas de ingredientes funcionais

Lê a planilha data/funcionais/fichas_ingredientes_funcionais.xlsx (abas fichas e fontes) e gera
data/processed/ingredientes_funcionais.json: um registro por ingrediente que não está no
FoodData Central (polióis, edulcorantes, fibras e gomas), com as fontes de cada informação.

Na planilha, as colunas fonte_kcal, fonte_ida, fonte_situacao_brasil e fonte_efeito_probioticos
guardam o código da fonte (F01, F02...). Aqui cada código é trocado pela referência completa.

Como usar (a partir da raiz do repositório):  python scripts/gerar_json/ingredientes_funcionais.py
"""

import json
import os
import re
from datetime import date

import pandas as pd

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ARQUIVO = os.path.join(RAIZ, "data", "funcionais", "fichas_ingredientes_funcionais.xlsx")
PASTA_SAIDA = os.path.join(RAIZ, "data", "processed")

# coluna com o valor -> coluna com o código da fonte
CAMPOS_COM_FONTE = {
    "kcal_por_g": "fonte_kcal",
    "ida": "fonte_ida",
    "situacao_brasil": "fonte_situacao_brasil",
    "efeito_probioticos": "fonte_efeito_probioticos",
}


def valor(v):
    """Célula vazia vira null; números inteiros guardados como float viram int."""
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if isinstance(v, str):
        v = v.strip()
        return v or None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def lista(texto):
    return [t.strip() for t in str(texto).split(";") if t.strip()] if valor(texto) else []


def main():
    # a linha 2 da aba fichas é a descrição das colunas, não um ingrediente
    fichas = pd.read_excel(ARQUIVO, sheet_name="fichas", dtype={"ins": str}, skiprows=[1])
    fontes = pd.read_excel(ARQUIVO, sheet_name="fontes", dtype=str)
    fontes = {f["id_fonte"]: {k: valor(v) for k, v in f.items()} for f in fontes.to_dict("records")}

    registros, avisos = [], []
    for f in fichas.to_dict("records"):
        if not valor(f.get("id_ficha")):
            continue
        fid = valor(f["id_ficha"])
        info = {}
        usadas = []
        for campo, col_fonte in CAMPOS_COM_FONTE.items():
            cod = valor(f.get(col_fonte))
            if cod and cod not in fontes:
                avisos.append(f"{fid}: fonte {cod} não existe na aba fontes")
            info[campo] = {"valor": valor(f.get(campo)), "fonte": cod}
            if cod:
                usadas.append(cod)
        # fontes citadas no texto das observações e da origem (ex.: "F06", "F09")
        for col in ("observacoes", "origem_informacao"):
            usadas += re.findall(r"\bF\d{2}\b", str(valor(f.get(col)) or ""))
        registros.append({
            "id": fid,
            "nome": valor(f["nome"]),
            "sinonimos": lista(f.get("sinonimos")),
            "categoria": valor(f.get("categoria")),
            "ins": valor(f.get("ins")),
            "funcao_tecnologica": lista(f.get("funcao_tecnologica")),
            "descricao_uso": valor(f.get("descricao_uso")),
            "faixa_uso_tipica": valor(f.get("faixa_uso_tipica")),
            "poder_adocante_relativo": valor(f.get("poder_adocante_relativo")),
            "energia_kcal_por_g": info["kcal_por_g"],
            "ida": info["ida"],
            "situacao_brasil": info["situacao_brasil"],
            "efeito_probioticos": info["efeito_probioticos"],
            "observacoes": valor(f.get("observacoes")),
            "curadoria": {
                "origem_informacao": valor(f.get("origem_informacao")),
                "situacao_conferencia": valor(f.get("situacao_conferencia")),
            },
            # referências completas das fontes citadas na ficha (sem repetir)
            "fontes": [fontes[c] for c in dict.fromkeys(usadas) if c in fontes],
        })

    saida = {
        "descricao": "Fichas de ingredientes funcionais usados em sobremesas lácteas e que não estão "
                     "no FoodData Central (polióis, edulcorantes, fibras e gomas)",
        "observacao": ("Cada informação com número ou situação legal traz a fonte. Descrições, doçura "
                       "relativa e faixas de uso vieram de levantamento da equipe e estão a conferir. "
                       "Faixas de uso tiradas de artigos descrevem aquele estudo, não são recomendação. "
                       "Efeito prebiótico in vitro não comprova benefício à saúde."),
        "gerado_em": date.today().isoformat(),
        "total": len(registros),
        "ingredientes_funcionais": registros,
        "fontes": list(fontes.values()),
    }
    os.makedirs(PASTA_SAIDA, exist_ok=True)
    caminho = os.path.join(PASTA_SAIDA, "ingredientes_funcionais.json")
    with open(caminho, "w", encoding="utf-8") as arq:
        json.dump(saida, arq, ensure_ascii=False, indent=2)

    print(f"{len(registros)} fichas gravadas em {caminho}")
    for a in avisos:
        print("Aviso:", a)
    for r in registros:
        print(f"  {r['id']} {r['nome']} (INS {r['ins'] or '-'}): "
              f"{r['energia_kcal_por_g']['valor']} kcal/g")


if __name__ == "__main__":
    main()
