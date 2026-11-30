"""
BioDessert DataHub | Frente B - Teste de extração: FoodData Central (USDA)

O que este script faz:
  1. Busca produtos comerciais ("Branded") com termos de sobremesas e bebidas lácteas,
     filtra o que está fora do escopo e mantém uma pequena amostra por termo.
  2. Busca a composição de ingredientes básicos em "Foundation" e "SR Legacy"
     (os dois conjuntos com dados analíticos), só com descrições que correspondem ao ingrediente.
  3. Salva as respostas brutas em JSON (evidência do teste).
  4. Organiza os dados em tabelas:
       - produtos.csv           -> um alimento por linha (produtos e ingredientes básicos)
       - ingredientes.csv       -> um ingrediente do rótulo por linha, com agentes tecnológicos marcados
       - nutrientes.csv         -> um nutriente por linha (formato longo)
       - produtos_excluidos.csv -> o que a busca trouxe e foi descartado, com o motivo
       - resumo.txt             -> contagens, indicadores e campos devolvidos pela API
       - fdc_amostra.xlsx       -> tudo numa planilha (se o pandas estiver instalado)
  5. Registra fonte, link e data de extração em todas as linhas.

Chave da API: gratuita em https://fdc.nal.usda.gov/api-key-signup.html
Licença dos dados: domínio público (USDA). Citar "FoodData Central (USDA)".

Como usar (a partir da raiz do repositório):
    $env:FDC_API_KEY = "sua-chave"
    python scripts/extracao/fdc.py
Saídas em data/raw/fdc/.
"""

import csv
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import date

# ---------------------------------------------------------------- configuração
# A chave NÃO fica no código: ela é lida da variável de ambiente FDC_API_KEY.
# Cada pessoa usa a sua (gratuita em https://fdc.nal.usda.gov/api-key-signup.html).
# No PowerShell, para a sessão atual:  $env:FDC_API_KEY = "sua-chave"
API_KEY = os.environ.get("FDC_API_KEY", "")
URL_BUSCA = "https://api.nal.usda.gov/fdc/v1/foods/search"
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # raiz do repositório
PASTA = os.path.join(RAIZ, "data", "raw", "fdc")

ITENS_POR_TERMO = 10   # produtos mantidos por termo (teste de extração)
TAMANHO_PAGINA = 50    # resultados pedidos por consulta (folga para os filtros)
PAGINAS_MAX = 3        # páginas por termo, caso a primeira não complete a cota

# Produtos comerciais (Branded): termo de busca -> (a descrição precisa ter UMA destas
# palavras, a descrição NÃO pode ter nenhuma destas). Mesmo escopo usado no Open Food Facts.
TERMOS_PRODUTOS = {
    # sobremesas lácteas
    "pudding": (["pudding"], ["bread", "rice", "chia", "cereal", "cake", "cookie", "pie",
                              "peanut", "cheesecake"]),
    "flan": (["flan"], ["cake"]),
    "custard": (["custard"], ["pie", "tart", "cake", "donut", "doughnut", "filled", "powder"]),
    "mousse": (["mousse"], ["duck", "liver", "pate", "pâté", "pork", "chicken", "salmon",
                            "cake", "hair"]),
    # iogurtes e fermentados
    "yogurt": (["yogurt", "yoghurt"], ["coated", "covered", "pretzel", "raisin", "bar",
                                       "bites", "dressing", "dip", "granola", "cereal",
                                       "frozen", "melts"]),
    "kefir": (["kefir"], ["water"]),
    # sorvetes
    "ice cream": (["ice cream"], ["cone only", "cake", "mix"]),
    "frozen yogurt": (["frozen yogurt"], ["bar", "bites", "coated", "covered"]),
    # bebidas lácteas
    "chocolate milk": (["milk"], ["candy", "cookie", "bar", "chips", "morsels", "powder"]),
    # fit
    "protein shake": (["shake"], ["mix", "powder"]),
}

# Excluídos em qualquer termo: produtos não lácteos (bebidas e sobremesas vegetais)
PROIBIDAS_GERAIS = ["almondmilk", "almond milk", "soymilk", "soy milk", "oatmilk", "oat milk",
                    "coconutmilk", "coconut milk", "cashew", "plant-based", "plant based",
                    "dairy free", "dairy-free", "non-dairy", "nondairy", "vegan"]

# Categorias do FDC aceitas para os produtos comerciais. Produtos de outras categorias
# (salgadinhos, frios, pães, bolos...) são excluídos mesmo que o nome contenha o termo buscado.
# Confira as categorias que aparecem em produtos_excluidos.csv e ajuste se necessário.
CATEGORIAS_FDC_ACEITAS = {
    "Puddings & Custards",
    "Ice Cream & Frozen Yogurt",
    "Other Frozen Desserts",
    "Yogurt",
    "Milk",
    "Energy, Protein & Muscle Recovery Drinks",
}

# Ingredientes básicos (Foundation e SR Legacy).
# nome em português -> (categoria, termo de busca, palavras que a descrição precisa ter TODAS,
# palavras proibidas). Se um ingrediente vier com 0 mantidos no resumo, confira o motivo em
# produtos_excluidos.csv e ajuste as palavras.
NAO_LACTEOS = ["soy", "almond", "oat milk", "coconut milk", "rice milk", "imitation", "substitute"]
LACTEOS_PROIBIDAS = ["chocolate", "goat", "human", "sheep", "buffalo"] + NAO_LACTEOS
FRUTAS_PROIBIDAS = ["juice", "canned", "frozen", "dried", "dehydrated", "sweetened", "syrup",
                    "nectar", "pie", "jam", "baby"]

INGREDIENTES_BASICOS = {
    # base láctea
    "Leite integral": ("base láctea", "milk whole fluid", ["milk", "whole"],
                       LACTEOS_PROIBIDAS + ["dry", "powder", "buttermilk", "canned", "evaporated",
                                            "condensed", "cheese", "yogurt", "greek", "kefir"]),
    "Leite desnatado": ("base láctea", "milk nonfat fluid", ["milk", "nonfat"],
                        LACTEOS_PROIBIDAS + ["dry", "powder", "cheese", "yogurt", "greek"]),
    "Leite semidesnatado": ("base láctea", "milk reduced fat 2%", ["milk", "2%"],
                            LACTEOS_PROIBIDAS + ["dry", "powder", "cheese", "yogurt"]),
    "Leite em pó integral": ("base láctea", "milk dry whole", ["milk", "dry", "whole"],
                             LACTEOS_PROIBIDAS),
    "Leite em pó desnatado": ("base láctea", "milk dry nonfat", ["milk", "dry", "nonfat"],
                              LACTEOS_PROIBIDAS),
    "Leite condensado": ("base láctea", "milk canned condensed sweetened",
                         ["milk", "condensed"], LACTEOS_PROIBIDAS),
    "Creme de leite": ("base láctea", "cream fluid heavy whipping", ["cream", "heavy"],
                       ["sour", "cheese", "ice", "substitute", "imitation"]),
    "Creme de leite leve": ("base láctea", "cream fluid light", ["cream", "light"],
                            ["sour", "cheese", "ice", "substitute", "imitation", "whipped"]),
    "Manteiga": ("base láctea", "butter without salt", ["butter"],
                 ["peanut", "nut", "apple", "cookie", "oil", "margarine", "whipped"]),
    "Iogurte natural integral": ("base láctea", "yogurt plain whole milk", ["yogurt", "plain"],
                                 NAO_LACTEOS + ["frozen", "fruit", "vanilla"]),
    "Iogurte grego natural": ("base láctea", "yogurt greek plain", ["yogurt", "greek", "plain"],
                              NAO_LACTEOS + ["frozen", "fruit"]),
    "Kefir": ("base láctea", "kefir plain", ["kefir"], ["water"]),
    "Cream cheese": ("base láctea", "cheese cream", ["cheese", "cream"],
                     ["sour", "frosting", "cake", "imitation", "substitute"]),
    "Ricota": ("base láctea", "cheese ricotta whole milk", ["ricotta"], []),
    "Soro de leite em pó": ("base láctea", "whey sweet dried", ["whey", "dried"], ["acid"]),
    # açúcares e mel
    "Açúcar refinado": ("açúcar", "sugars granulated", ["sugars", "granulated"], []),
    "Açúcar mascavo": ("açúcar", "sugars brown", ["sugars", "brown"], []),
    "Mel": ("açúcar", "honey", ["honey"], ["mustard", "roasted", "cereal", "bun", "ham", "nut"]),
    # ovos
    "Ovo inteiro": ("ovo", "egg whole raw fresh", ["egg", "whole", "raw"],
                    ["substitute", "duck", "goose", "quail", "frozen", "dried"]),
    "Gema de ovo": ("ovo", "egg yolk raw fresh", ["egg", "yolk", "raw"],
                    ["duck", "goose", "frozen", "dried"]),
    "Clara de ovo": ("ovo", "egg white raw fresh", ["egg", "white", "raw"],
                     ["duck", "goose", "frozen", "dried"]),
    # amidos, cereais e farinhas
    "Amido de milho": ("amido/cereal", "cornstarch", ["cornstarch"], []),
    "Aveia em flocos": ("amido/cereal", "oats", ["oats"],
                        ["bread", "bar", "cookie", "puffed", "instant", "flavored", "milk"]),
    "Farelo de aveia": ("fibra", "oat bran raw", ["oat bran"], ["muffin", "cooked"]),
    "Farinha de arroz": ("amido/cereal", "rice flour white", ["rice flour"], []),
    "Tapioca": ("amido/cereal", "tapioca pearl dry", ["tapioca"], ["pudding"]),
    # fibras, sementes e agentes de origem alimentar
    "Chia": ("fibra", "seeds chia seeds dried", ["chia"], []),
    "Linhaça": ("fibra", "seeds flaxseed", ["flaxseed"], ["oil"]),
    "Gelatina em pó": ("agente tecnológico", "gelatins dry powder unsweetened",
                       ["gelatin", "unsweetened"], []),
    "Ágar": ("agente tecnológico", "seaweed agar dried", ["agar"], []),
    # cacau e chocolate
    "Cacau em pó": ("cacau/chocolate", "cocoa dry powder unsweetened", ["cocoa", "powder"],
                    ["mix", "beverage"]),
    "Chocolate amargo": ("cacau/chocolate", "chocolate dark 70-85% cacao solids",
                         ["chocolate", "dark"], ["candies", "milk", "beverage"]),
    "Chocolate ao leite": ("cacau/chocolate", "candies milk chocolate", ["milk chocolate"],
                           ["almond", "rice", "peanut", "beverage", "drink", "coated"]),
    # frutas
    "Morango": ("fruta", "strawberries raw", ["strawberries", "raw"], ["guava"] + FRUTAS_PROIBIDAS),
    "Manga": ("fruta", "mangos raw", ["mango", "raw"], FRUTAS_PROIBIDAS),
    "Maracujá": ("fruta", "passion-fruit raw", ["passion", "raw"], FRUTAS_PROIBIDAS),
    "Acerola": ("fruta", "acerola raw", ["acerola", "raw"], FRUTAS_PROIBIDAS),
    "Goiaba": ("fruta", "guavas common raw", ["guava", "raw"], ["strawberry"] + FRUTAS_PROIBIDAS),
    "Banana": ("fruta", "bananas raw", ["bananas", "raw"], ["plantain"] + FRUTAS_PROIBIDAS),
    "Abacaxi": ("fruta", "pineapple raw", ["pineapple", "raw"], FRUTAS_PROIBIDAS),
    "Mamão": ("fruta", "papayas raw", ["papaya", "raw"], FRUTAS_PROIBIDAS),
    "Mirtilo": ("fruta", "blueberries raw", ["blueberries", "raw"], FRUTAS_PROIBIDAS),
    "Framboesa": ("fruta", "raspberries raw", ["raspberries", "raw"], FRUTAS_PROIBIDAS),
    "Amora": ("fruta", "blackberries raw", ["blackberries", "raw"], FRUTAS_PROIBIDAS),
    "Laranja": ("fruta", "oranges raw", ["oranges", "raw"], ["peel"] + FRUTAS_PROIBIDAS),
    "Limão": ("fruta", "lemons raw without peel", ["lemons", "raw"], FRUTAS_PROIBIDAS),
    "Pêssego": ("fruta", "peaches yellow raw", ["peaches", "raw"], FRUTAS_PROIBIDAS),
    "Maçã": ("fruta", "apples raw with skin", ["apples", "raw"], FRUTAS_PROIBIDAS),
    "Abacate": ("fruta", "avocados raw", ["avocados", "raw"], FRUTAS_PROIBIDAS),
    "Coco (polpa)": ("fruta", "nuts coconut meat raw", ["coconut", "raw"],
                     ["milk", "water", "cream", "oil"] + FRUTAS_PROIBIDAS),
    "Leite de coco": ("fruta", "nuts coconut milk raw", ["coconut milk"],
                      ["canned", "frozen", "sweetened", "beverage"]),
}
TIPOS_REFERENCIA = ["Foundation", "SR Legacy"]
ITENS_POR_INGREDIENTE = 10  # resultados pedidos por ingrediente e tipo de dado
MANTIDOS_POR_TIPO = 1       # resultados mantidos por ingrediente e tipo (o mais relevante)

# Palavras-chave para marcar agentes tecnológicos e outros grupos na lista de ingredientes
AGENTES = {
    "carragena": ["carrageenan"],
    "extrato de alga": ["seaweed extract", "agar"],
    "amido": ["starch"],
    "goma": ["gum"],
    "pectina": ["pectin"],
    "gelatina": ["gelatin"],
    "celulose/CMC": ["cellulose"],
    "alginato": ["alginate"],
    "inulina/FOS": ["inulin", "chicory", "oligofructose", "fructooligosaccharide"],
    "polidextrose": ["polydextrose"],
    "emulsificante": ["diglyceride", "monoglyceride", "lecithin", "polysorbate", "sorbitan"],
    "fosfato": ["phosphate"],
    "edulcorante": ["sucralose", "acesulfame", "aspartame", "stevia", "rebaudioside",
                    "erythritol", "allulose", "monk fruit", "sorbitol", "maltitol", "xylitol"],
    # "culture" aparece também em culturas de queijo e fermentos; não é sinônimo de probiótico
    "cultura (genérica)": ["culture"],
    "microrganismo nomeado": ["lactobacillus", "bifidobacter", "acidophilus", "bifidus",
                              "casei", "rhamnosus", "thermophilus", "bulgaricus", "lactis"],
}

HOJE = date.today().isoformat()


# ---------------------------------------------------------------- funções
def buscar(termo, tipo_dado, tamanho, pagina=1):
    """Faz uma busca (POST) na API e devolve o JSON da resposta, ou None se falhar."""
    corpo = json.dumps({
        "query": termo,
        "dataType": [tipo_dado],
        "pageSize": tamanho,
        "pageNumber": pagina,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{URL_BUSCA}?api_key={API_KEY}",
        data=corpo,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    for tentativa in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as erro:
            if erro.code in (429, 503):
                print("  Limite da API atingido ou servidor ocupado; aguardando 60 s...")
                time.sleep(60)
            else:
                print(f"  Erro HTTP {erro.code} em '{termo}': {erro.reason}")
                return None
        except (urllib.error.URLError, TimeoutError, ConnectionError,
                json.JSONDecodeError) as erro:
            print(f"  Falha na consulta '{termo}': {erro}")
            time.sleep(10)
    return None


def separar_ingredientes(texto):
    """Separa a lista de ingredientes por vírgulas, sem quebrar o que está entre parênteses."""
    itens, atual, nivel = [], "", 0
    for c in texto or "":
        if c in "([":
            nivel += 1
        elif c in ")]" and nivel > 0:
            nivel -= 1
        if c == "," and nivel == 0:
            itens.append(atual)
            atual = ""
        else:
            atual += c
    itens.append(atual)
    return [i.strip(" .;") for i in itens if i.strip(" .;")]


def marcar_agente(ingrediente):
    texto = ingrediente.lower()
    return "; ".join(nome for nome, chaves in AGENTES.items() if any(k in texto for k in chaves))


def contem(texto, palavra):
    """Procura a palavra no início de palavra (evita, por exemplo, 'bar' dentro de 'barley')."""
    return re.search(r"\b" + re.escape(palavra), texto) is not None


def motivo_exclusao_produto(descricao, aceitas, proibidas):
    d = (descricao or "").lower()
    if not any(contem(d, p) for p in aceitas):
        return "descrição sem o termo buscado"
    achadas = [p for p in proibidas + PROIBIDAS_GERAIS if contem(d, p)]
    if achadas:
        return "palavra fora do escopo: " + ", ".join(achadas)
    return ""


def motivo_exclusao_ingrediente(descricao, obrigatorias, proibidas):
    d = (descricao or "").lower()
    faltando = [p for p in obrigatorias if p not in d]
    if faltando:
        return "faltam as palavras: " + ", ".join(faltando)
    achadas = [p for p in proibidas if p in d]
    if achadas:
        return "palavra proibida: " + ", ".join(achadas)
    return ""


def salvar_csv(caminho, linhas, colunas):
    # utf-8-sig + ponto e vírgula: abre direto no Excel em português, com acentos corretos
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=colunas, delimiter=";", extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(linhas)


def registrar(alimento, grupo, termo, produtos, ingredientes, nutrientes, categoria=""):
    """Transforma um alimento da API em linhas das três tabelas."""
    fdc_id = alimento.get("fdcId")
    texto_ing = alimento.get("ingredients")
    microbios = alimento.get("microbes")
    produtos.append({
        "fdc_id": fdc_id,
        "grupo": grupo,
        "categoria_ingrediente": categoria,
        "termo_busca": termo,
        "tipo_dado": alimento.get("dataType"),
        "descricao": alimento.get("description"),
        "marca": alimento.get("brandName") or alimento.get("brandOwner"),
        "fabricante": alimento.get("brandOwner"),
        "categoria_fdc": alimento.get("foodCategory"),
        "pais_mercado": alimento.get("marketCountry"),
        # texto, para não perder zeros à esquerda nem virar notação científica
        "codigo_barras": str(alimento.get("gtinUpc") or ""),
        "ndb_number": alimento.get("ndbNumber"),
        "porcao": alimento.get("servingSize"),
        "unidade_porcao": alimento.get("servingSizeUnit"),
        "tem_ingredientes": bool(texto_ing and texto_ing.strip()),
        "ingredientes": texto_ing,
        "microrganismos": json.dumps(microbios, ensure_ascii=False) if microbios else "",
        "data_publicacao": alimento.get("publishedDate"),
        "fonte": "FoodData Central (USDA)",
        "link_fonte": f"https://fdc.nal.usda.gov/food-details/{fdc_id}/nutrients",
        "data_extracao": HOJE,
    })
    for ordem, ing in enumerate(separar_ingredientes(texto_ing), start=1):
        ingredientes.append({
            "fdc_id": fdc_id,
            "ordem_no_rotulo": ordem,
            "ingrediente": ing,
            # ingrediente composto, ex.: "MARGARINE (SOYBEAN OIL, LECITHIN)"
            "ingrediente_composto": "(" in ing,
            "agente_tecnologico": marcar_agente(ing),
        })
    for n in alimento.get("foodNutrients", []):
        nutrientes.append({
            "fdc_id": fdc_id,
            "nutriente": n.get("nutrientName"),
            "valor": n.get("value"),
            "unidade": n.get("unitName"),
        })


def salvar_json(resposta, nome):
    with open(os.path.join(PASTA, "json_bruto", nome), "w", encoding="utf-8") as f:
        json.dump(resposta, f, ensure_ascii=False, indent=2)


def main():
    if not API_KEY:
        raise SystemExit("Defina a variável de ambiente FDC_API_KEY com a sua chave do "
                         "FoodData Central antes de rodar (veja o README).")
    os.makedirs(os.path.join(PASTA, "json_bruto"), exist_ok=True)
    produtos, ingredientes, nutrientes, excluidos = [], [], [], []
    campos, vistos, falhas = set(), set(), []
    resumo_buscas = []

    # 1. Produtos comerciais (Branded)
    for termo, (aceitas, proibidas) in TERMOS_PRODUTOS.items():
        mantidos, total = 0, "?"
        for pagina in range(1, PAGINAS_MAX + 1):
            print(f"Buscando '{termo}' (Branded), página {pagina}...")
            resposta = buscar(termo, "Branded", TAMANHO_PAGINA, pagina)
            time.sleep(1)
            if resposta is None:
                falhas.append(f"{termo} (Branded), página {pagina}")
                break
            salvar_json(resposta, f"Branded_{termo.replace(' ', '_')}_p{pagina}.json")
            total = resposta.get("totalHits", "?")
            for alimento in resposta.get("foods", []):
                if mantidos >= ITENS_POR_TERMO:
                    break
                campos.update(alimento.keys())
                fdc_id = alimento.get("fdcId")
                if fdc_id in vistos:
                    continue
                vistos.add(fdc_id)
                motivo = motivo_exclusao_produto(alimento.get("description"), aceitas, proibidas)
                if not motivo and alimento.get("foodCategory") not in CATEGORIAS_FDC_ACEITAS:
                    motivo = f"categoria fora do escopo: {alimento.get('foodCategory')}"
                if motivo:
                    excluidos.append({"fdc_id": fdc_id, "termo_busca": termo,
                                      "descricao": alimento.get("description"),
                                      "motivo": motivo})
                    continue
                registrar(alimento, "produto comercial", termo, produtos, ingredientes, nutrientes)
                mantidos += 1
            if mantidos >= ITENS_POR_TERMO or pagina * TAMANHO_PAGINA >= (resposta.get("totalHits") or 0):
                break
        resumo_buscas.append(f"  {termo} (Branded): {total} resultados na base; {mantidos} mantidos")

    # 2. Ingredientes básicos (Foundation e SR Legacy)
    for nome, (categoria, termo, obrigatorias, proibidas) in INGREDIENTES_BASICOS.items():
        for tipo in TIPOS_REFERENCIA:
            print(f"Buscando '{nome}' ({tipo})...")
            resposta = buscar(termo, tipo, ITENS_POR_INGREDIENTE)
            time.sleep(1)
            if resposta is None:
                falhas.append(f"{nome} ({tipo})")
                continue
            salvar_json(resposta, f"{tipo.replace(' ', '_')}_{termo.replace(' ', '_')}.json")
            mantidos = 0
            for alimento in resposta.get("foods", []):
                if mantidos >= MANTIDOS_POR_TIPO:
                    break
                campos.update(alimento.keys())
                fdc_id = alimento.get("fdcId")
                if fdc_id in vistos:
                    continue
                vistos.add(fdc_id)
                motivo = motivo_exclusao_ingrediente(alimento.get("description"),
                                                     obrigatorias, proibidas)
                if motivo:
                    excluidos.append({"fdc_id": fdc_id, "termo_busca": f"{nome} ({tipo})",
                                      "descricao": alimento.get("description"),
                                      "motivo": motivo})
                    continue
                registrar(alimento, "ingrediente básico", nome, produtos, ingredientes, nutrientes,
                          categoria)
                mantidos += 1
            resumo_buscas.append(f"  {nome} ({tipo}): {mantidos} mantidos")
        # ingredientes sem nenhum resultado nos dois conjuntos ficam registrados para revisão

    # 3. Salvar tabelas
    col_prod = list(produtos[0].keys()) if produtos else ["fdc_id"]
    col_ing = ["fdc_id", "ordem_no_rotulo", "ingrediente", "ingrediente_composto",
               "agente_tecnologico"]
    col_nut = ["fdc_id", "nutriente", "valor", "unidade"]
    col_exc = ["fdc_id", "termo_busca", "descricao", "motivo"]
    salvar_csv(os.path.join(PASTA, "produtos.csv"), produtos, col_prod)
    salvar_csv(os.path.join(PASTA, "ingredientes.csv"), ingredientes, col_ing)
    salvar_csv(os.path.join(PASTA, "nutrientes.csv"), nutrientes, col_nut)
    salvar_csv(os.path.join(PASTA, "produtos_excluidos.csv"), excluidos, col_exc)

    # 4. Resumo
    comerciais = [p for p in produtos if p["grupo"] == "produto comercial"]
    ids_comerciais = {p["fdc_id"] for p in comerciais}
    # agentes contados por produto (um produto com 3 gomas conta uma vez em "goma")
    agentes_por_produto = {}
    for linha in ingredientes:
        if linha["fdc_id"] not in ids_comerciais:
            continue
        for agente in filter(None, linha["agente_tecnologico"].split("; ")):
            agentes_por_produto.setdefault(agente, set()).add(linha["fdc_id"])
    categorias = {}
    for p in comerciais:
        categorias[p["categoria_fdc"]] = categorias.get(p["categoria_fdc"], 0) + 1
    motivos = {}
    for e in excluidos:
        chave = e["motivo"].split(":")[0]
        motivos[chave] = motivos.get(chave, 0) + 1

    resumo = [
        f"Extração em {HOJE}",
        "",
        "Consultas que falharam: " + (", ".join(falhas) or "nenhuma"),
        "",
        "Buscas:",
    ] + resumo_buscas + [
        "",
        f"Produtos comerciais mantidos: {len(comerciais)}",
        f"Ingredientes básicos mantidos: {len(produtos) - len(comerciais)}",
        f"Resultados excluídos: {len(excluidos)}",
    ] + [f"  {k}: {v}" for k, v in motivos.items()] + [
        "",
        f"Produtos comerciais sem lista de ingredientes: "
        f"{sum(1 for p in comerciais if not p['tem_ingredientes'])}",
        f"Produtos com o campo de microrganismos preenchido: "
        f"{sum(1 for p in produtos if p['microrganismos'])}",
        f"Linhas de ingredientes: {len(ingredientes)} "
        f"(compostas, com subingredientes entre parênteses: "
        f"{sum(1 for i in ingredientes if i['ingrediente_composto'])})",
        f"Valores de nutrientes: {len(nutrientes)}",
        "",
        f"Agentes e grupos nos produtos comerciais (número de produtos, de {len(comerciais)}):",
    ] + [f"  {k}: {len(v)}" for k, v in sorted(agentes_por_produto.items(),
                                               key=lambda x: -len(x[1]))] + [
        "",
        "Categorias do FDC entre os produtos mantidos:",
    ] + [f"  {k}: {v}" for k, v in sorted(categorias.items(), key=lambda x: -x[1])]
    resumo_tela = list(resumo)
    resumo += ["", "Campos devolvidos pela API (por alimento):"] + sorted(campos)
    with open(os.path.join(PASTA, "resumo.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(resumo))
    print("\n" + "\n".join(resumo_tela))

    # 5. Planilha única (opcional)
    try:
        import pandas as pd
        ilegais = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # caracteres que o .xlsx não aceita
        tabelas = {"produtos": (produtos, col_prod), "ingredientes": (ingredientes, col_ing),
                   "nutrientes": (nutrientes, col_nut), "produtos_excluidos": (excluidos, col_exc)}
        with pd.ExcelWriter(os.path.join(PASTA, "fdc_amostra.xlsx")) as planilha:
            for nome, (linhas, colunas) in tabelas.items():
                df = pd.DataFrame(linhas, columns=colunas)
                for col in df.columns:
                    if not pd.api.types.is_numeric_dtype(df[col]):
                        df[col] = df[col].map(
                            lambda v: ilegais.sub("", v) if isinstance(v, str) else v)
                df.to_excel(planilha, sheet_name=nome, index=False)
            pd.DataFrame({"resumo": resumo}).to_excel(planilha, sheet_name="resumo", index=False)
        print("Planilha fdc_amostra.xlsx criada.")
    except ImportError:
        print("pandas não instalado: a planilha .xlsx não foi criada (os CSVs estão prontos).")

    print(f"Arquivos salvos em: {PASTA}")


if __name__ == "__main__":
    main()
