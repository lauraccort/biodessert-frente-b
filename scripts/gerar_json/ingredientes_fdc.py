"""
BioDessert DataHub | Frente B - Primeira estrutura em JSON

Lê o resultado do teste_fdc.py (pasta saida_fdc) e gera o arquivo ingredientes_fdc.json:
um registro por ingrediente básico, com a composição e a identificação das fontes.

Regra de junção Foundation x SR Legacy:
  - Um alimento do Foundation e um do SR Legacy são o MESMO ingrediente quando têm o mesmo
    ndb_number (código da tabela antiga do USDA). A junção é feita pelo código, nunca pelo nome.
  - Se os dois têm o mesmo componente, vale o valor do Foundation (mais recente).
  - Componentes que só existem no SR Legacy são acrescentados.
  - Os dois aparecem como fonte do registro, e cada valor da composição indica de qual veio.

Como usar (a partir da raiz do repositório):  python scripts/gerar_json/ingredientes_fdc.py
"""

import json
import os
from datetime import date

import pandas as pd

# ---------------------------------------------------------------- onde estão os dados
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # raiz do repositório
SAIDA_FDC = os.path.join(RAIZ, "data", "raw", "fdc", "saida_fdc")
PASTA_SAIDA = os.path.join(RAIZ, "data", "processed")

# Ordem de prioridade: o primeiro conjunto da lista prevalece quando há divergência
PRIORIDADE = ["Foundation", "SR Legacy"]

# O mesmo componente pode ter nomes diferentes no Foundation e no SR Legacy.
# Nome encontrado -> nome padronizado. O nome original fica registrado no JSON.
# Acrescente aqui os casos que aparecerem; é uma decisão para o dicionário de dados.
NOMES_EQUIVALENTES = {
    "Total Sugars": "Sugars, Total",
    "Sugars, total including NLEA": "Sugars, Total",
}

# ---------------------------------------------------------------- 1. ler as tabelas da extração
produtos = pd.read_csv(os.path.join(SAIDA_FDC, "produtos.csv"), sep=";",
                       dtype={"codigo_barras": str, "ndb_number": str})
nutrientes = pd.read_csv(os.path.join(SAIDA_FDC, "nutrientes.csv"), sep=";")

# Só os ingredientes básicos (Foundation e SR Legacy), não os produtos comerciais
basicos = produtos[produtos["grupo"] == "ingrediente básico"].copy()


def valor_ou_nulo(v):
    """O pandas usa NaN para dado ausente; o JSON usa null (None, no Python)."""
    return None if pd.isna(v) else v


# Chave de junção: o ndb_number; sem ele, o alimento fica sozinho (chave = fdc_id)
basicos["chave"] = [
    f"ndb:{ndb}" if pd.notna(ndb) and str(ndb).strip() else f"fdc:{fdc}"
    for ndb, fdc in zip(basicos["ndb_number"], basicos["fdc_id"])
]
# Foundation antes de SR Legacy dentro de cada grupo
basicos["ordem"] = basicos["tipo_dado"].map({t: i for i, t in enumerate(PRIORIDADE)})
basicos = basicos.sort_values(["chave", "ordem"])

# ---------------------------------------------------------------- 2. montar um registro por ingrediente
registros = []
totais = {"juntados": 0, "divergencias": 0, "acrescentados_do_sr": 0}

for numero, (chave, grupo) in enumerate(basicos.groupby("chave", sort=False), start=1):
    principal = grupo.iloc[0]  # o de maior prioridade (Foundation, se houver)
    composicao = {}            # componente + unidade -> item da composição
    fontes = []

    for posicao, p in enumerate(grupo.itertuples()):
        papel = "principal" if posicao == 0 else "complementar"
        fontes.append({
            "base": p.fonte,
            "conjunto": p.tipo_dado,
            "papel": papel,
            "fdc_id": int(p.fdc_id),
            "ndb_number": valor_ou_nulo(p.ndb_number),
            "descricao_original": p.descricao,
            "link": p.link_fonte,
            "data_consulta": p.data_extracao,
            "licenca": "Domínio público (USDA)",
        })

        for n in nutrientes[nutrientes["fdc_id"] == p.fdc_id].itertuples():
            nome_padrao = NOMES_EQUIVALENTES.get(n.nutriente, n.nutriente)
            item = {
                "componente": nome_padrao,
                "componente_original": n.nutriente,  # nome exato na base de origem
                "valor": valor_ou_nulo(n.valor),
                "unidade": valor_ou_nulo(n.unidade),
                "fonte_fdc_id": int(p.fdc_id),  # de qual alimento veio este valor
            }
            k = (nome_padrao, n.unidade)
            if k not in composicao:
                composicao[k] = item
                if papel == "complementar":
                    totais["acrescentados_do_sr"] += 1
            elif composicao[k]["valor"] != item["valor"]:
                # já existe um valor de maior prioridade: ele é mantido
                totais["divergencias"] += 1

    if len(grupo) > 1:
        totais["juntados"] += 1

    registros.append({
        "id": f"ING-{numero:04d}",              # código próprio do DataHub
        "nome": principal["termo_busca"],       # nome em português usado na busca
        "categoria": valor_ou_nulo(principal.get("categoria_ingrediente")),
        "descricao_original": principal["descricao"],
        "base_composicao": "100 g",
        "composicao": list(composicao.values()),
        "fontes": fontes,                       # rastreabilidade: de onde veio e quando
    })

# ---------------------------------------------------------------- 3. gravar o arquivo JSON
saida = {
    "descricao": "Ingredientes básicos extraídos do FoodData Central",
    "regra_de_juncao": ("Foundation e SR Legacy unidos pelo ndb_number; em caso de "
                        "divergência prevalece o Foundation; componentes só do SR Legacy "
                        "são acrescentados."),
    "gerado_em": date.today().isoformat(),
    "total": len(registros),
    "ingredientes": registros,
}

os.makedirs(PASTA_SAIDA, exist_ok=True)
caminho = os.path.join(PASTA_SAIDA, "ingredientes_fdc.json")
with open(caminho, "w", encoding="utf-8") as f:
    # indent=2 deixa o arquivo legível; ensure_ascii=False mantém os acentos
    json.dump(saida, f, ensure_ascii=False, indent=2)

print(f"{len(registros)} ingredientes gravados em {caminho}")
print(f"Ingredientes com Foundation e SR Legacy juntados: {totais['juntados']}")
print(f"Valores divergentes (mantido o Foundation): {totais['divergencias']}")
print(f"Componentes acrescentados do SR Legacy: {totais['acrescentados_do_sr']}")
for r in registros:
    conjuntos = " + ".join(f["conjunto"] for f in r["fontes"])
    print(f"  {r['id']} {r['nome']}: {r['descricao_original']} ({conjuntos})")
