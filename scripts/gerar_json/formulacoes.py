"""
BioDessert DataHub | Frente B - JSON único de formulações

Reúne num só arquivo (formulacoes.json) três origens de "formulação", diferenciando a fonte
e o nível de detalhe da composição de cada registro:

  - produtos comerciais do Open Food Facts   (pasta saida_off, do teste_off.py)
  - produtos comerciais do FDC Branded        (pasta saida_fdc, do teste_fdc.py)
  - formulações de artigos científicos        (planilha formulacoes_artigos.xlsx, opcional)

Nível de detalhe da composição:
  - "qualitativo":  só a lista de ingredientes (em geral na ordem do rótulo), sem quantidades
  - "parcial":      parte dos ingredientes com quantidade declarada
  - "quantitativo": todos os ingredientes com quantidade declarada ou informada no artigo
  Percentuais ESTIMADOS pelo Open Food Facts são guardados, mas não contam como quantidade.

Como usar (a partir da raiz do repositório):  python scripts/gerar_json/formulacoes.py
Origens ausentes são puladas.
"""

import json
import os
import re
from datetime import date

import pandas as pd

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # raiz do repositório
SAIDA_OFF = os.path.join(RAIZ, "data", "raw", "off")
SAIDA_FDC = os.path.join(RAIZ, "data", "raw", "fdc")
ARQUIVO_ARTIGOS = os.path.join(RAIZ, "data", "artigos", "formulacoes_artigos.xlsx")
PASTA_SAIDA = os.path.join(RAIZ, "data", "processed")

LICENCA_OFF = "Open Database License (ODbL). Citar: Open Food Facts contributors"
LICENCA_FDC = "Domínio público (USDA)"

# Função tecnológica de cada marcação feita pelo teste_fdc.py nos rótulos do FDC Branded
FUNCAO_AGENTE_FDC = {
    "carragena": "espessante/gelificante",
    "extrato de alga": "espessante/gelificante",
    "amido": "espessante/estabilizante",
    "goma": "espessante",
    "pectina": "gelificante/estabilizante",
    "gelatina": "gelificante/estabilizante",
    "celulose/CMC": "espessante/estabilizante",
    "alginato": "gelificante",
    "inulina/FOS": "fibra/prebiótico",
    "polidextrose": "fibra/espessante/umectante",
    "emulsificante": "emulsificante",
    "fosfato": "estabilizante/sequestrante",
    "edulcorante": "edulcorante",
}
CULTURAS_FDC = {"cultura (genérica)", "microrganismo nomeado"}

# Tipo de produto pelas categorias da legislação brasileira de produtos lácteos.
# tipo_produto: categoria legal provável (grupo)
# subtipo_produto: o produto específico, quando dá para saber
# base_legal: norma brasileira que define a categoria. É referência: o DataHub não verifica
#   se o produto cumpre a norma (isso exige composição e processo).
# origem_classificacao: de onde veio a categoria (rótulo brasileiro, nome estimado, produto
#   estrangeiro ou descrição dos autores do artigo).
BASE_LEGAL = {
    "leite fermentado": "IN MAPA nº 46/2007 (RTIQ de leites fermentados)",
    "sobremesa láctea": "IN SDA/MAPA nº 72/2020 (RTIQ de sobremesa láctea)",
    "bebida láctea": "Portaria SDA/MAPA nº 1.174/2024 (RTIQ de bebida láctea)",
    "gelado comestível": "RDC Anvisa nº 713/2022 (gelados comestíveis)",
    "composto lácteo": "Portaria SDA/MAPA nº 1.170/2024 (RTIQ de composto lácteo)",
}
ORIGEM_ROTULO_BR = "denominação no nome do produto (Brasil)"
ORIGEM_ESTIMADA = "estimada pelo nome ou pela marca"
ORIGEM_ESTRANGEIRO = "equivalência aproximada (produto estrangeiro)"
ORIGEM_ARTIGO = "como descrito pelos autores do artigo"

# FDC Branded (produtos dos EUA): termo de busca -> (categoria equivalente, subtipo).
# Leite com chocolate e shake proteico não têm equivalente claro entre as categorias acima
# (podem ser leite aromatizado, bebida láctea ou suplemento): ficam "a definir".
TIPOS_FDC = {
    "pudding": ("sobremesa láctea", "pudim"),
    "flan": ("sobremesa láctea", "flan"),
    "custard": ("sobremesa láctea", "creme (custard)"),
    "mousse": ("sobremesa láctea", "mousse"),
    "yogurt": ("leite fermentado", "iogurte"),
    "kefir": ("leite fermentado", "kefir"),
    "ice cream": ("gelado comestível", "sorvete"),
    "frozen yogurt": ("gelado comestível", "frozen yogurt"),
    "chocolate milk": ("bebida à base de leite (categoria a definir)", "leite com chocolate"),
    "protein shake": ("bebida à base de leite (categoria a definir)", "proteico"),
}
# OFF e artigos: categoria pelo nome. A ordem importa: "bebida láctea fermentada" é bebida
# láctea pela norma, então "bebida láctea" é testada antes de "fermentado".
TIPOS_PELO_NOME = [
    ("composto lácteo", r"composto l[aá]cteo"),
    ("bebida láctea", r"bebida l[aá]ctea"),
    ("gelado comestível", r"sorvete|gelad|gelato|ice cream|picol|sorbet|\bcone\b"),
    ("leite fermentado", r"fermentad|yakult|actimel|kefir|coalhada|iogurte|iorgute|yogurt|"
                         r"yoghurt|skyr|grego|activia|danoninho|corpus|yopro|yobem"),
    ("sobremesa láctea", r"sobremesa|pudim|flan|mousse|panna|mingau|postre|fondant|flamby"),
    ("bebida à base de leite (categoria a definir)",
     r"bebida|achocolatado|milk ?shake|shake|leite com|choco ?mil|chocoleite|toddynho|whey"),
    ("outro lácteo/ingrediente", r"creme de leite|requeij|queijo|quark|leite condensado|"
                                 r"doce de leite"),
]
# Termos que, no nome de um produto brasileiro, são a própria denominação legal
DENOMINACAO_LEGAL = (r"composto l[aá]cteo|bebida l[aá]ctea|sobremesa l[aá]ctea|leite fermentado|"
                     r"iogurte|kefir|coalhada|sorvete|gelado comest")
# Subtipo pelo nome do produto, na ordem: o primeiro que casar vale
SUBTIPOS_PELO_NOME = [
    ("frozen yogurt", r"frozen"),
    ("kefir", r"kefir"),
    ("coalhada", r"coalhada"),
    ("iogurte grego", r"grego|greek|skyr"),
    ("pudim", r"pudim|pudding"),
    ("flan", r"\bflan"),
    ("mousse", r"mousse"),
    ("leite com chocolate", r"achocolatad|chocolate milk|choco ?mil|chocoleite|toddynho"),
    ("proteico", r"whey|high protein|prote[ií]n|\d+ ?g prot|yopro"),
    ("iogurte", r"iogurte|yogurt|activia|corpus|danoninho|yobem"),
    ("leite fermentado", r"leite fermentado|yakult|actimel"),
]


def classificacao_off(nome):
    """Categoria, subtipo, norma e origem da classificação de um produto brasileiro do OFF."""
    tipo = classificar(nome, TIPOS_PELO_NOME) or "não identificado"
    denominacao = re.search(DENOMINACAO_LEGAL, nome.lower()) if isinstance(nome, str) else None
    return {
        "tipo_produto": tipo,
        "subtipo_produto": classificar(nome, SUBTIPOS_PELO_NOME),
        "base_legal": BASE_LEGAL.get(tipo),
        "origem_classificacao": ORIGEM_ROTULO_BR if denominacao else ORIGEM_ESTIMADA,
    }


def classificacao_fdc(termo):
    tipo, subtipo = TIPOS_FDC.get(termo, ("não identificado", None))
    return {"tipo_produto": tipo, "subtipo_produto": subtipo,
            "base_legal": BASE_LEGAL.get(tipo), "origem_classificacao": ORIGEM_ESTRANGEIRO}


def classificacao_artigo(texto):
    """Categoria pelo que os autores chamam o produto; o texto original fica como subtipo."""
    tipo = classificar(texto, TIPOS_PELO_NOME) or valor(texto)
    return {"tipo_produto": tipo,
            "subtipo_produto": valor(texto) if valor(texto) != tipo else None,
            "base_legal": BASE_LEGAL.get(tipo), "origem_classificacao": ORIGEM_ARTIGO}


def classificar(texto, regras):
    """Primeiro tipo cuja expressão aparece no texto; None se nenhuma aparecer."""
    t = texto.lower() if isinstance(texto, str) else ""
    for tipo, padrao in regras:
        if re.search(padrao, t):
            return tipo
    return None

# Nutrientes do FDC Branded levados para a tabela nutricional resumida (por 100 g)
NUTRIENTES_FDC = {
    ("Energy", "KCAL"): "energia_kcal",
    ("Protein", "G"): "proteina_g",
    ("Total lipid (fat)", "G"): "gordura_g",
    ("Total Sugars", "G"): "acucares_g",
    ("Sugars, total including NLEA", "G"): "acucares_g",
    ("Fiber, total dietary", "G"): "fibra_g",
}


# ---------------------------------------------------------------- utilidades
def valor(v):
    """NaN vira null; floats inteiros viram int; tipos do numpy viram tipos do Python."""
    if v is None or (not isinstance(v, (str, list, dict)) and pd.isna(v)):
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def booleano(v):
    if isinstance(v, str):
        return v.strip().lower() == "true"
    return None if v is None or pd.isna(v) else bool(v)


def ler_csv(pasta, nome):
    caminho = os.path.join(pasta, f"{nome}.csv")
    if not os.path.exists(caminho):
        return None
    return pd.read_csv(caminho, sep=";", encoding="utf-8-sig",
                       dtype={"codigo_barras": str, "ndb_number": str})


def nivel_detalhe(ingredientes):
    """Classifica a composição pelo quanto dela tem quantidade de verdade (não estimada)."""
    if not ingredientes:
        return "sem lista de ingredientes"
    com_qtd = [i for i in ingredientes if i["quantidade"] is not None]
    if not com_qtd:
        return "qualitativo"
    return "quantitativo" if len(com_qtd) == len(ingredientes) else "parcial"


# ---------------------------------------------------------------- 1. Open Food Facts
def formulacoes_off():
    produtos = ler_csv(SAIDA_OFF, "produtos")
    if produtos is None:
        print("Open Food Facts: pasta data/raw/off sem dados; pulando.")
        return []
    ingredientes = ler_csv(SAIDA_OFF, "ingredientes")
    aditivos = ler_csv(SAIDA_OFF, "aditivos")
    registros = []
    for p in produtos.to_dict(orient="records"):
        codigo = p["codigo_barras"]
        ing = ingredientes[ingredientes["codigo_barras"] == codigo].sort_values("ordem_no_rotulo")
        lista_ing = [{
            "ordem": valor(i["ordem_no_rotulo"]),
            "texto": valor(i["ingrediente_texto"]),
            "padronizado_fonte": valor(i["ingrediente_padronizado"]),
            "quantidade": valor(i["percentual_declarado"]),
            "unidade": "%" if valor(i["percentual_declarado"]) is not None else None,
            "origem_quantidade": "declarada no rótulo" if valor(i["percentual_declarado"]) is not None else None,
            "percentual_estimado_off": valor(i["percentual_estimado_off"]),  # cálculo do OFF
            "ingrediente_id": None,  # ligação com a base de ingredientes: a definir
        } for i in ing.to_dict(orient="records")]
        tem_ing = booleano(p.get("tem_ingredientes"))
        registros.append({
            "id": f"FORM-OFF-{codigo}",
            "nome": valor(p.get("nome")),
            "marca": valor(p.get("marca")),
            **classificacao_off(p.get("nome")),
            "tipo_fonte": "produto comercial",
            "base": "Open Food Facts",
            "mercado": "Brasil",
            "nivel_detalhe": nivel_detalhe(lista_ing),
            "ingredientes": lista_ing,
            "aditivos": [{"codigo": valor(a["codigo_aditivo"]), "nome": valor(a["nome"]),
                          "funcao": valor(a["funcao"])}
                         for a in aditivos[aditivos["codigo_barras"] == codigo].to_dict(orient="records")],
            "culturas_no_rotulo": [],  # o OFF não marca culturas separadamente
            "processamento": None,     # rótulos não informam o preparo
            "resultados": [],          # rótulos não trazem resultados experimentais
            "nutricao_100g": {
                "energia_kcal": valor(p.get("energia_kcal_100g")),
                "proteina_g": valor(p.get("proteina_100g")),
                "gordura_g": valor(p.get("gordura_100g")),
                "acucares_g": valor(p.get("acucares_100g")),
                "fibra_g": valor(p.get("fibra_100g")),
                "origem": "declarada no rótulo (cadastro colaborativo)",
            },
            "curadoria": {
                "tem_lista_de_ingredientes": tem_ing,
                "aditivos_informados": tem_ing,  # sem lista, ausência de aditivo = não informado
                "prefixo_gs1_brasil": booleano(p.get("prefixo_gs1_brasil")),
                "rotulo_em_portugues": booleano(p.get("rotulo_em_portugues")),
            },
            "fontes": [{
                "tipo": "base de dados", "base": "Open Food Facts",
                "identificador": codigo, "link": valor(p.get("link_fonte")),
                "data_consulta": valor(p.get("data_extracao")), "licenca": LICENCA_OFF,
            }],
        })
    print(f"Open Food Facts: {len(registros)} produtos")
    return registros


# ---------------------------------------------------------------- 2. FDC Branded
def formulacoes_fdc_branded():
    produtos = ler_csv(SAIDA_FDC, "produtos")
    if produtos is None:
        print("FDC Branded: pasta data/raw/fdc sem dados; pulando.")
        return []
    ingredientes = ler_csv(SAIDA_FDC, "ingredientes")
    nutrientes = ler_csv(SAIDA_FDC, "nutrientes")
    produtos = produtos[produtos["tipo_dado"] == "Branded"]
    registros = []
    for p in produtos.to_dict(orient="records"):
        fdc_id = p["fdc_id"]
        ing = ingredientes[ingredientes["fdc_id"] == fdc_id].sort_values("ordem_no_rotulo")
        lista_ing, aditivos, culturas = [], {}, []
        for i in ing.to_dict(orient="records"):
            marcas = [m for m in str(valor(i["agente_tecnologico"]) or "").split("; ") if m]
            lista_ing.append({
                "ordem": valor(i["ordem_no_rotulo"]),
                "texto": valor(i["ingrediente"]),
                "padronizado_fonte": None,
                "quantidade": None, "unidade": None, "origem_quantidade": None,
                "percentual_estimado_off": None,
                "ingrediente_id": None,
            })
            for m in marcas:
                if m in CULTURAS_FDC:
                    culturas.append({"texto": valor(i["ingrediente"]), "marcacao": m})
                else:
                    aditivos.setdefault(m, {"codigo": None, "nome": m,
                                            "funcao": FUNCAO_AGENTE_FDC.get(m)})
        nut = nutrientes[nutrientes["fdc_id"] == fdc_id]
        nutricao = {"energia_kcal": None, "proteina_g": None, "gordura_g": None,
                    "acucares_g": None, "fibra_g": None}
        for n in nut.to_dict(orient="records"):
            campo = NUTRIENTES_FDC.get((n["nutriente"], n["unidade"]))
            if campo and nutricao[campo] is None:
                nutricao[campo] = valor(n["valor"])
        nutricao["origem"] = "declarada no rótulo (enviada pela indústria)"
        registros.append({
            "id": f"FORM-FDC-{fdc_id}",
            "nome": valor(p.get("descricao")),
            "marca": valor(p.get("marca")),
            **classificacao_fdc(p.get("termo_busca")),
            "tipo_fonte": "produto comercial",
            "base": "FoodData Central (Branded)",
            "mercado": valor(p.get("pais_mercado")) or "EUA/Nova Zelândia",
            "nivel_detalhe": nivel_detalhe(lista_ing),
            "ingredientes": lista_ing,
            "aditivos": list(aditivos.values()),  # marcados por palavra-chave no rótulo
            "culturas_no_rotulo": culturas,       # culturas citadas não comprovam probiótico
            "processamento": None,
            "resultados": [],
            "nutricao_100g": nutricao,
            "curadoria": {
                "tem_lista_de_ingredientes": bool(lista_ing),
                "aditivos_informados": bool(lista_ing),
                "categoria_fdc": valor(p.get("categoria_fdc")),
            },
            "fontes": [{
                "tipo": "base de dados", "base": "FoodData Central (Branded)",
                "identificador": valor(fdc_id), "codigo_barras": valor(p.get("codigo_barras")),
                "link": valor(p.get("link_fonte")), "data_consulta": valor(p.get("data_extracao")),
                "licenca": LICENCA_FDC,
            }],
        })
    print(f"FDC Branded: {len(registros)} produtos")
    return registros


# ---------------------------------------------------------------- 3. artigos científicos
def formulacoes_artigos():
    if not os.path.exists(ARQUIVO_ARTIGOS):
        print("Artigos: data/artigos/formulacoes_artigos.xlsx não encontrada; pulando.")
        return []
    abas = pd.read_excel(ARQUIVO_ARTIGOS, sheet_name=None, dtype={"id_formulacao": str})
    form, ing, res = abas["formulacoes"], abas["ingredientes"], abas["resultados"]
    form = form[form["id_formulacao"].notna() & ~form["id_formulacao"].str.upper().str.startswith("EXEMPLO")]
    registros = []
    for f in form.to_dict(orient="records"):
        fid = f["id_formulacao"]
        lista_ing = [{
            "ordem": valor(i.get("ordem")),
            "texto": valor(i.get("ingrediente")),
            "padronizado_fonte": None,
            "quantidade": valor(i.get("quantidade")),
            "unidade": valor(i.get("unidade")),
            "origem_quantidade": "informada no artigo" if valor(i.get("quantidade")) is not None else None,
            "percentual_estimado_off": None,
            "funcao_no_produto": valor(i.get("funcao_no_produto")),
            "ingrediente_id": None,
        } for i in ing[ing["id_formulacao"] == fid].sort_values("ordem").to_dict(orient="records")]
        registros.append({
            "id": f"FORM-ART-{fid}",
            "nome": valor(f.get("nome_ou_descricao")),
            "marca": None,
            **classificacao_artigo(f.get("tipo_produto")),
            "tipo_fonte": "artigo científico",
            "base": None,
            "mercado": None,
            "nivel_detalhe": nivel_detalhe(lista_ing),
            "ingredientes": lista_ing,
            "aditivos": [],
            "culturas_no_rotulo": [],
            "probiotico": {"cepa": valor(f.get("probiotico_cepa"))},
            "processamento": {
                "etapas": valor(f.get("processamento_etapas")),
                "ordem_de_adicao": valor(f.get("ordem_adicao")),
                "temperatura_e_tempo": valor(f.get("temperatura_tempo")),
                "ph": valor(f.get("ph")),
                "armazenamento": valor(f.get("armazenamento")),
            },
            "resultados": [{
                "propriedade": valor(r.get("propriedade")),
                "metodo": valor(r.get("metodo")),
                "condicao": valor(r.get("condicao")),
                "dias_estocagem": valor(r.get("dias_estocagem")),
                "valor": valor(r.get("valor")),
                "unidade": valor(r.get("unidade")),
                "interpretacao_autores": valor(r.get("interpretacao_autores")),
                "limitacoes": valor(r.get("limitacoes")),
            } for r in res[res["id_formulacao"] == fid].to_dict(orient="records")],
            "nutricao_100g": None,
            "curadoria": {"limitacoes": valor(f.get("limitacoes")),
                          "extraido_por": valor(f.get("extraido_por"))},
            "fontes": [{
                "tipo": "artigo",
                "autores": valor(f.get("autores")), "ano": valor(f.get("ano")),
                "titulo": valor(f.get("titulo")), "doi": valor(f.get("doi")),
                "link": valor(f.get("link")), "pagina_tabela": valor(f.get("pagina_tabela")),
                "data_consulta": valor(f.get("data_consulta")),
            }],
        })
    print(f"Artigos: {len(registros)} formulações")
    return registros


# ---------------------------------------------------------------- juntar e gravar
registros = formulacoes_off() + formulacoes_fdc_branded() + formulacoes_artigos()

resumo = {}
for r in registros:
    chave = f"{r['base'] or r['tipo_fonte']} | {r['nivel_detalhe']}"
    resumo[chave] = resumo.get(chave, 0) + 1

saida = {
    "descricao": "Formulações de sobremesas e bebidas lácteas: produtos comerciais e artigos",
    "niveis_de_detalhe": {
        "qualitativo": "lista de ingredientes sem quantidades (rótulos)",
        "parcial": "parte dos ingredientes com quantidade declarada",
        "quantitativo": "todos os ingredientes com quantidade (em geral, artigos)",
        "sem lista de ingredientes": "produto sem ingredientes informados na base",
    },
    "observacao": ("Percentuais estimados pelo Open Food Facts são cálculos da plataforma e não "
                   "contam como quantidade. Culturas citadas em rótulos não comprovam efeito probiótico. "
                   "tipo_produto segue as categorias da legislação brasileira de produtos lácteos; "
                   "base_legal indica a norma da categoria, mas o DataHub não verifica se o produto "
                   "a cumpre, e origem_classificacao diz de onde veio a categoria (nos produtos "
                   "estrangeiros, é só uma equivalência aproximada)."),
    "gerado_em": date.today().isoformat(),
    "total": len(registros),
    "resumo": resumo,
    "formulacoes": registros,
}
os.makedirs(PASTA_SAIDA, exist_ok=True)
caminho = os.path.join(PASTA_SAIDA, "formulacoes.json")
with open(caminho, "w", encoding="utf-8") as f:
    json.dump(saida, f, ensure_ascii=False, indent=2)

print(f"\n{len(registros)} formulações gravadas em {caminho}")
for k, v in sorted(resumo.items()):
    print(f"  {k}: {v}")
