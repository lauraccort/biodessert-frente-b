"""Leitura dos JSONs gerados pelos scripts e funções de busca em texto."""

import json
import unicodedata

from app.config import ARQUIVO_FORMULACOES, ARQUIVO_INGREDIENTES


def carregar(caminho, chave):
    """Lê um JSON gerado pelos scripts; se o arquivo não existir, devolve vazio."""
    if not caminho.exists():
        print(f"Aviso: {caminho.name} não encontrado; essa parte da API fica vazia.")
        return {}, []
    with open(caminho, encoding="utf-8") as f:
        dados = json.load(f)
    return dados, dados.get(chave, [])


DADOS_ING, INGREDIENTES = carregar(ARQUIVO_INGREDIENTES, "ingredientes")
DADOS_FORM, FORMULACOES = carregar(ARQUIVO_FORMULACOES, "formulacoes")


def simplificar(texto):
    """Minúsculas e sem acentos, para 'maracujá' encontrar 'Maracuja' e vice-versa."""
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def contem(alvo, *textos):
    """True se o alvo aparece em algum dos textos, ignorando acentos e maiúsculas."""
    a = simplificar(alvo)
    return any(a in simplificar(t) for t in textos)
