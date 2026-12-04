"""Leitura dos JSONs gerados pelos scripts e funções de busca em texto."""

import json
import unicodedata

from app.config import ARQUIVO_FORMULACOES, ARQUIVO_FUNCIONAIS, ARQUIVO_INGREDIENTES


def carregar(caminho, chave):
    """Lê um JSON gerado pelos scripts; se o arquivo não existir, devolve vazio."""
    if not caminho.exists():
        print(f"Aviso: {caminho.name} não encontrado; essa parte da API fica vazia.")
        return {}, []
    with open(caminho, encoding="utf-8") as f:
        dados = json.load(f)
    return dados, dados.get(chave, [])


DADOS_ING, INGREDIENTES_FDC = carregar(ARQUIVO_INGREDIENTES, "ingredientes")
DADOS_FUN, FUNCIONAIS = carregar(ARQUIVO_FUNCIONAIS, "ingredientes_funcionais")

# Os dois conjuntos ficam em arquivos separados (FDC é extraído automaticamente; as fichas são
# curadas numa planilha), mas a API mostra todos juntos. O campo "origem" diz de onde veio cada um.
ORIGEM_FDC = "FoodData Central"
ORIGEM_FICHA = "ficha de ingrediente funcional"
INGREDIENTES = ([dict(i, origem=ORIGEM_FDC) for i in INGREDIENTES_FDC]
                + [dict(i, origem=ORIGEM_FICHA) for i in FUNCIONAIS])
DADOS_FORM, FORMULACOES = carregar(ARQUIVO_FORMULACOES, "formulacoes")


def simplificar(texto):
    """Minúsculas e sem acentos, para 'maracujá' encontrar 'Maracuja' e vice-versa."""
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def contem(alvo, *textos):
    """True se o alvo aparece em algum dos textos, ignorando acentos e maiúsculas."""
    a = simplificar(alvo)
    return any(a in simplificar(t) for t in textos)
