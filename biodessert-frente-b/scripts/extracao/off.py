"""
BioDessert DataHub | Frente B - Teste de extração: Open Food Facts (OFF)

O que este script faz:
  1. Conta quantos produtos existem em cada categoria, no mundo e no Brasil.
  2. Baixa uma pequena amostra de produtos brasileiros de cada categoria
     (PRODUTOS_POR_CATEGORIA produtos novos por categoria), pela API v2.
  3. Descarta os produtos das categorias em EXCLUIR_CATEGORIAS (arroz-doce)
     e registra os descartados em produtos_excluidos.csv.
  4. Salva as respostas brutas em JSON (evidência do teste).
  5. Organiza os dados em tabelas:
       - produtos.csv           -> um produto por linha
       - ingredientes.csv       -> um ingrediente por linha, com % declarada e % estimada pelo OFF
       - aditivos.csv           -> um aditivo (código INS/E) por linha, com nome e função
       - produtos_excluidos.csv -> produtos descartados e o motivo
       - resumo.txt             -> contagens, indicadores de qualidade e campos encontrados
       - off_amostra.xlsx       -> tudo numa planilha (se o pandas estiver instalado)

Regras da API respeitadas:
  - Máximo de 10 buscas por minuto (o script espera 7 s entre buscas).
  - User-Agent identificando o projeto com e-mail de contato.
  - Para extração em massa, o OFF pede que se use o download completo, não a API.

Licença dos dados: Open Database License (ODbL). Citar "Open Food Facts contributors".

Como usar (a partir da raiz do repositório):
    $env:OFF_CONTATO = "email@dominio.com"
    python scripts/extracao/off.py
Saídas em data/raw/off/.
"""

import csv
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

# ---------------------------------------------------------------- configuração
# E-mail de contato exigido pela API do OFF: defina a variável de ambiente OFF_CONTATO
# (no PowerShell:  $env:OFF_CONTATO = "email@dominio.com")
CONTATO = os.environ.get("OFF_CONTATO", "contato-nao-informado@exemplo.com")
USER_AGENT = f"BioDessertDataHub/0.1 ({CONTATO})"
URL_BUSCA = "https://world.openfoodfacts.org/api/v2/search"
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # raiz do repositório
PASTA = os.path.join(RAIZ, "data", "raw", "off")
PRODUTOS_POR_CATEGORIA = 10  # produtos novos mantidos por categoria (teste de extração)
TAMANHO_PAGINA = 25          # produtos pedidos por consulta (folga para duplicatas e excluídos)
PAGINAS_MAX = 2              # páginas por categoria, caso a primeira não complete a cota
PAIS = "en:brazil"
# A contagem mundo x Brasil faz 2 consultas por categoria. Como ela já foi registrada
# em 25/11/2026, pode ser desligada (False) para poupar consultas quando a API estiver lenta.
FAZER_CONTAGEM = False

# Categorias da taxonomia do OFF. Buscar uma categoria já traz as subcategorias dela.
CATEGORIAS = [
    # Sobremesas lácteas
    "en:dairy-desserts",
    "en:puddings",
    "en:flans",
    "en:chocolate-mousses",
    "en:flavoured-milk-jelly",
    # Iogurtes (en:dairy-desserts já traz parte deles; esta categoria garante os demais)
    "en:yogurts",
    # Sorvetes
    "en:ice-creams",
    "en:frozen-yogurts",
    # Bebidas lácteas e fermentadas
    "en:dairy-drinks",
    "en:fermented-milk-drinks",
    "en:flavoured-milks",
    # Fit
    "en:protein-shakes",
]

# Produtos com qualquer uma destas categorias são descartados...
EXCLUIR_CATEGORIAS = {"en:rice-puddings"}
# ...a não ser que também tenham uma destas (vazio = sem exceções)
MANTER_SE_TIVER = set()

CAMPOS = ",".join([
    "code", "product_name", "product_name_pt", "brands", "quantity",
    "categories_tags", "countries_tags", "labels_tags",
    "ingredients_text", "ingredients_text_pt", "ingredients",
    "additives_tags", "nutriments", "nova_group",
])

# Aditivos de interesse para a Frente B (código E/INS -> nome e função)
ADITIVOS = {
    # espessantes, gelificantes e estabilizantes
    "e407": ("Carragena", "espessante/gelificante"),
    "e407a": ("Alga Eucheuma processada", "espessante/gelificante"),
    "e410": ("Goma alfarroba (LBG)", "espessante"),
    "e412": ("Goma guar", "espessante"),
    "e414": ("Goma arábica", "espessante/estabilizante"),
    "e415": ("Goma xantana", "espessante"),
    "e418": ("Goma gelana", "gelificante"),
    "e440": ("Pectina", "gelificante/estabilizante"),
    "e401": ("Alginato de sódio", "gelificante"),
    "e406": ("Ágar", "gelificante"),
    "e460": ("Celulose", "espessante/estabilizante"),
    "e460i": ("Celulose microcristalina", "espessante/estabilizante"),
    "e460ii": ("Celulose em pó", "espessante/estabilizante"),
    "e466": ("Carboximetilcelulose (CMC)", "espessante/estabilizante"),
    "e400": ("Ácido algínico", "espessante"),
    "e428": ("Gelatina", "gelificante/estabilizante"),
    "e1200": ("Polidextrose", "fibra/espessante/umectante"),
    # emulsificantes
    "e471": ("Mono e diglicerídeos", "emulsificante"),
    "e472b": ("Ésteres láticos de mono e diglicerídeos", "emulsificante"),
    "e322": ("Lecitina", "emulsificante"),
    "e433": ("Polissorbato 80", "emulsificante"),
    "e435": ("Polissorbato 60", "emulsificante"),
    "e470": ("Sais de ácidos graxos", "emulsificante/antiumectante"),
    "e477": ("Ésteres de propilenoglicol de ácidos graxos", "emulsificante"),
    "e491": ("Monoestearato de sorbitana", "emulsificante"),
    # reguladores de acidez, acidulantes e sequestrantes
    "e330": ("Ácido cítrico", "acidulante"),
    "e270": ("Ácido lático", "acidulante"),
    "e297": ("Ácido fumárico", "acidulante"),
    "e331": ("Citratos de sódio", "regulador de acidez/sequestrante"),
    "e339": ("Fosfatos de sódio", "estabilizante/sequestrante"),
    "e340": ("Fosfatos de potássio", "regulador de acidez/estabilizante"),
    "e450": ("Difosfatos", "estabilizante"),
    "e451": ("Trifosfatos", "estabilizante"),
    "e452": ("Polifosfatos", "estabilizante"),
    "di-and-triphosphates": ("Di e trifosfatos", "estabilizante"),  # grupo registrado sem código no OFF
    "e500": ("Carbonatos de sódio", "regulador de acidez/fermento químico"),
    # edulcorantes (termo usado pela Anvisa)
    "e950": ("Acesulfame K", "edulcorante"),
    "e951": ("Aspartame", "edulcorante"),
    "e952": ("Ciclamato", "edulcorante"),
    "e954": ("Sacarina", "edulcorante"),
    "e955": ("Sucralose", "edulcorante"),
    "e960": ("Glicosídeos de esteviol", "edulcorante"),
    "e420": ("Sorbitol", "edulcorante/umectante"),
    "e965": ("Maltitol", "edulcorante"),
    # conservantes e antioxidantes
    "e202": ("Sorbato de potássio", "conservante"),
    "e307": ("Alfa-tocoferol", "antioxidante"),
    "e321": ("BHT", "antioxidante"),
    # corantes
    "e102": ("Tartrazina", "corante"),
    "e110": ("Amarelo crepúsculo", "corante"),
    "e120": ("Carmim/cochonilha", "corante"),
    "e122": ("Azorrubina", "corante"),
    "e123": ("Amaranto", "corante"),
    "e132": ("Indigotina", "corante"),
    "e133": ("Azul brilhante", "corante"),
    "e150": ("Caramelo", "corante"),
    "e160b": ("Urucum (annatto)", "corante"),
}

# Tipo de produto deduzido do nome (indicativo, para apoiar a curadoria).
# A ordem importa: a primeira regra que casar define o tipo.
TIPOS_PELO_NOME = [
    ("ingrediente/outro lácteo", r"creme de leite|requeij|queijo|quark|leite condensado"),
    ("leite/bebida fermentada", r"fermentad|yakult|actimel|kefir"),
    ("iogurte", r"iogurte|iorgute|yogurt|yoghurt|skyr|grego|activia|danoninho|corpus|yopro|yobem|probio"),
    ("sorvete", r"sorvete|gelato|ice cream|picol|sorbet|\bcone\b"),
    ("bebida láctea", r"bebida|achocolatado|milk ?shake|shake|leite com|choco ?mil|chocoleite|toddynho|whey|vitamina"),
    ("sobremesa láctea", r"sobremesa|pudim|flan|mousse|panna|doce|mingau|arroz|creme|postre|riz au lait|fondant|flamby"),
]

HOJE = date.today().isoformat()


# ---------------------------------------------------------------- funções
def buscar(parametros):
    url = f"{URL_BUSCA}?{urllib.parse.urlencode(parametros)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for tentativa in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as erro:
            if erro.code in (429, 503):
                print("  Limite da API atingido ou servidor ocupado; aguardando 60 s...")
                time.sleep(60)
            else:
                print(f"  Erro HTTP {erro.code}: {erro.reason}")
                return None
        except (urllib.error.URLError, TimeoutError, ConnectionError,
                json.JSONDecodeError) as erro:
            print(f"  Falha na consulta: {erro}")
            time.sleep(10)
    return None


def pausa():
    time.sleep(10)  # respeita o limite de 10 buscas por minuto, com folga


def contar(categoria, pais=None):
    params = {"categories_tags": categoria, "page_size": 1, "fields": "code"}
    if pais:
        params["countries_tags"] = pais
    resposta = buscar(params)
    pausa()
    return resposta.get("count") if resposta else None


def nome_aditivo(tag):
    codigo = tag.split(":")[-1].lower()
    if codigo in ADITIVOS:
        return ADITIVOS[codigo]
    if codigo.startswith("e14") and len(codigo) == 5:
        return ("Amido modificado", "espessante/estabilizante")
    # subtipos (E322i, E331iii, E500ii, E307b...) usam o nome do código base
    base = re.match(r"^(e\d{3,4})[a-z]+$", codigo)
    if base and base.group(1) in ADITIVOS:
        return ADITIVOS[base.group(1)]
    return ("", "")


def tipo_pelo_nome(nome):
    nome = nome.lower() if isinstance(nome, str) else ""
    for tipo, padrao in TIPOS_PELO_NOME:
        if re.search(padrao, nome):
            return tipo
    return "não identificado"


def salvar_csv(caminho, linhas, colunas):
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=colunas, delimiter=";", extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(linhas)


def processar(produto, categoria, produtos, ingredientes, aditivos, campos):
    campos.update(produto.keys())
    codigo = produto.get("code")
    nutr = produto.get("nutriments") or {}
    texto = produto.get("ingredients_text_pt") or produto.get("ingredients_text")
    tem_ing = bool(texto and texto.strip())
    produtos.append({
        "codigo_barras": codigo,
        "categoria_busca": categoria,
        "nome": produto.get("product_name_pt") or produto.get("product_name"),
        "tipo_pelo_nome": tipo_pelo_nome(produto.get("product_name_pt")
                                         or produto.get("product_name")),
        "marca": produto.get("brands"),
        "quantidade": produto.get("quantity"),
        "categorias": ", ".join(produto.get("categories_tags") or []),
        "selos": ", ".join(produto.get("labels_tags") or []),
        "ingredientes_texto": texto,
        "tem_ingredientes": tem_ing,
        # vazio = não informado; 0 só quando há lista de ingredientes e nenhum aditivo
        "n_aditivos": len(produto.get("additives_tags") or []) if tem_ing else "",
        # 789/790 = prefixo GS1 Brasil; os demais podem ser importados
        "prefixo_gs1_brasil": str(codigo or "").startswith(("789", "790")),
        "rotulo_em_portugues": bool(produto.get("ingredients_text_pt")
                                    or produto.get("product_name_pt")),
        "energia_kcal_100g": nutr.get("energy-kcal_100g"),
        "proteina_100g": nutr.get("proteins_100g"),
        "gordura_100g": nutr.get("fat_100g"),
        "acucares_100g": nutr.get("sugars_100g"),
        "fibra_100g": nutr.get("fiber_100g"),
        "grupo_nova": produto.get("nova_group"),
        "fonte": "Open Food Facts contributors (ODbL)",
        "link_fonte": f"https://world.openfoodfacts.org/product/{codigo}",
        "data_extracao": HOJE,
    })
    for ordem, ing in enumerate(produto.get("ingredients") or [], start=1):
        ingredientes.append({
            "codigo_barras": codigo,
            "ordem_no_rotulo": ordem,
            "ingrediente_texto": ing.get("text"),
            "ingrediente_padronizado": ing.get("id"),
            "percentual_declarado": ing.get("percent"),
            "percentual_estimado_off": ing.get("percent_estimate"),
        })
    for tag in produto.get("additives_tags") or []:
        nome, funcao = nome_aditivo(tag)
        aditivos.append({
            "codigo_barras": codigo,
            "codigo_aditivo": tag.split(":")[-1].upper(),
            "nome": nome,
            "funcao": funcao,
        })


def main():
    os.makedirs(os.path.join(PASTA, "json_bruto"), exist_ok=True)
    produtos, ingredientes, aditivos, campos, vistos = [], [], [], set(), set()
    excluidos, falhas = [], []
    resumo = ["Contagem de produtos por categoria (mundo x Brasil):"
              if FAZER_CONTAGEM else "Contagem mundo x Brasil desligada (FAZER_CONTAGEM = False)."]

    # 1. Cobertura: quantos produtos existem no mundo e no Brasil
    for cat in (CATEGORIAS if FAZER_CONTAGEM else []):
        print(f"Contando '{cat}'...")
        mundo, brasil = contar(cat), contar(cat, PAIS)
        if mundo is None or brasil is None:
            falhas.append(f"contagem de {cat}")
        resumo.append(f"  {cat}: mundo = {mundo} | Brasil = {brasil}")

    # 2. Amostra de produtos brasileiros (cota por categoria, sem as categorias excluídas)
    for cat in CATEGORIAS:
        nome_cat = cat.split(":")[-1]
        novos = 0
        for pagina in range(1, PAGINAS_MAX + 1):
            print(f"Baixando '{cat}', página {pagina}...")
            resposta = buscar({
                "categories_tags": cat, "countries_tags": PAIS,
                "page_size": TAMANHO_PAGINA, "page": pagina, "fields": CAMPOS,
            })
            pausa()
            if resposta is None:
                falhas.append(f"download de {cat}, página {pagina}")
                break
            if not resposta.get("products"):
                break
            with open(os.path.join(PASTA, "json_bruto", f"{nome_cat}_p{pagina}.json"),
                      "w", encoding="utf-8") as f:
                json.dump(resposta, f, ensure_ascii=False, indent=2)
            for produto in resposta["products"]:
                if novos >= PRODUTOS_POR_CATEGORIA:
                    break
                codigo = produto.get("code")
                if codigo in vistos:
                    continue
                vistos.add(codigo)
                tags = set(produto.get("categories_tags") or [])
                motivo = tags & EXCLUIR_CATEGORIAS
                if motivo and not (tags & MANTER_SE_TIVER):
                    excluidos.append({
                        "codigo_barras": codigo,
                        "nome": produto.get("product_name_pt") or produto.get("product_name"),
                        "categoria_busca": cat,
                        "motivo": ", ".join(sorted(motivo)),
                    })
                    continue
                processar(produto, cat, produtos, ingredientes, aditivos, campos)
                novos += 1
            if novos >= PRODUTOS_POR_CATEGORIA:
                break  # cota da categoria atingida
            if pagina * TAMANHO_PAGINA >= (resposta.get("count") or 0):
                break  # não há mais páginas

    # 3. Salvar tabelas
    col_prod = list(produtos[0].keys()) if produtos else ["codigo_barras"]
    col_ing = ["codigo_barras", "ordem_no_rotulo", "ingrediente_texto", "ingrediente_padronizado",
               "percentual_declarado", "percentual_estimado_off"]
    col_adit = ["codigo_barras", "codigo_aditivo", "nome", "funcao"]
    col_excl = ["codigo_barras", "nome", "categoria_busca", "motivo"]
    salvar_csv(os.path.join(PASTA, "produtos.csv"), produtos, col_prod)
    salvar_csv(os.path.join(PASTA, "ingredientes.csv"), ingredientes, col_ing)
    salvar_csv(os.path.join(PASTA, "aditivos.csv"), aditivos, col_adit)
    salvar_csv(os.path.join(PASTA, "produtos_excluidos.csv"), excluidos, col_excl)

    # 4. Resumo
    contagem = {}
    for a in aditivos:
        chave = f"{a['codigo_aditivo']} {a['nome']}".strip()
        contagem[chave] = contagem.get(chave, 0) + 1
    por_categoria = {}
    for p in produtos:
        por_categoria[p["categoria_busca"]] = por_categoria.get(p["categoria_busca"], 0) + 1
    com_percentual = sum(1 for i in ingredientes if i["percentual_declarado"] not in (None, ""))
    sem_traducao = sorted({a["codigo_aditivo"] for a in aditivos if not a["nome"]})
    por_tipo = {}
    for p in produtos:
        por_tipo[p["tipo_pelo_nome"]] = por_tipo.get(p["tipo_pelo_nome"], 0) + 1
    resumo += [
        "",
        "Consultas que falharam (None = falha, não ausência de produtos): "
        + (", ".join(falhas) or "nenhuma"),
        "",
        f"Produtos brasileiros mantidos (sem duplicatas): {len(produtos)}",
        f"Produtos excluídos por categoria ({', '.join(sorted(EXCLUIR_CATEGORIAS))}): {len(excluidos)}",
        "",
        "Produtos mantidos por categoria de busca (cada produto conta na primeira em que apareceu):",
    ] + [f"  {k}: {v}" for k, v in por_categoria.items()] + [
        "",
        "Produtos mantidos por tipo deduzido do nome (indicativo):",
    ] + [f"  {k}: {v}" for k, v in sorted(por_tipo.items(), key=lambda x: -x[1])] + [
        "",
        f"Produtos sem lista de ingredientes (aditivos = não informado): "
        f"{sum(1 for p in produtos if not p['tem_ingredientes'])}",
        f"Produtos sem prefixo GS1 Brasil (possivelmente importados): "
        f"{sum(1 for p in produtos if not p['prefixo_gs1_brasil'])}",
        f"Ingredientes: {len(ingredientes)} (com percentual declarado no rótulo: {com_percentual})",
        f"Aditivos encontrados: {len(aditivos)}",
        "Aditivos sem tradução no dicionário: " + (", ".join(sem_traducao) or "nenhum"),
        "",
        "Aditivos mais frequentes:",
    ] + [f"  {k}: {v}" for k, v in sorted(contagem.items(), key=lambda x: -x[1])[:15]]
    resumo += ["", "Campos devolvidos pela API (por produto):"] + sorted(campos)
    with open(os.path.join(PASTA, "resumo.txt"), "w", encoding="utf-8") as f:
        f.write(f"Extração em {HOJE}\n\n" + "\n".join(resumo))
    print("\n".join(resumo[: resumo.index("Campos devolvidos pela API (por produto):")]))

    # 5. Planilha única (opcional)
    try:
        import pandas as pd
        ilegais = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # caracteres que o .xlsx não aceita
        with pd.ExcelWriter(os.path.join(PASTA, "off_amostra.xlsx")) as planilha:
            for nome in ["produtos", "ingredientes", "aditivos", "produtos_excluidos"]:
                df = pd.read_csv(os.path.join(PASTA, f"{nome}.csv"), sep=";",
                                 encoding="utf-8-sig", dtype={"codigo_barras": str})
                for col in df.columns:
                    if not pd.api.types.is_numeric_dtype(df[col]):
                        df[col] = df[col].map(
                            lambda v: ilegais.sub("", v) if isinstance(v, str) else v)
                df.to_excel(planilha, sheet_name=nome, index=False)
        print("Planilha off_amostra.xlsx criada.")
    except ImportError:
        print("pandas não instalado: a planilha .xlsx não foi criada (os CSVs estão prontos).")

    print(f"Arquivos salvos em: {PASTA}")


if __name__ == "__main__":
    main()
