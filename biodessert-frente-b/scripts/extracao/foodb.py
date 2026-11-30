"""
BioDessert DataHub | Frente B - Teste de extração: FooDB

O que este script faz:
  1. Extrai do pacote do FooDB (versão 2020) só as tabelas necessárias.
  2. Seleciona os alimentos de interesse pelo nome (lista ALIMENTOS, com exclusões).
  3. Lê a tabela de concentrações (Content.csv) em blocos e junta os nomes, separando
     compostos (Compound.csv) e nutrientes (Nutrient.csv), cujos ids se repetem.
  4. Gera conteudo_amostra.csv, alimentos_encontrados.csv, resumo.txt e foodb_amostra.xlsx.

Como usar (a partir da raiz do repositório):
  - Baixe o pacote CSV em https://foodb.ca/downloads e coloque o .tar.gz em data/raw/foodb/
  - python scripts/extracao/foodb.py
Saídas em data/raw/foodb/saida/. Os dados do FooDB não são distribuídos no repositório:
o uso comercial exige permissão dos autores.
"""

import glob
import os
import re
import tarfile
from datetime import date

import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

# ---------------------------------------------------------------- configuração
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PASTA_FOODB = os.path.join(RAIZ, "data", "raw", "foodb")
PASTA_SAIDA = os.path.join(PASTA_FOODB, "saida")
PASTA_TABELAS = os.path.join(PASTA_FOODB, "tabelas_extraidas")

# Termos buscados no nome dos alimentos (em inglês, como no FooDB). O leite foi excluído:
# a composição da base láctea vem do FoodData Central.
ALIMENTOS = ["passion fruit", "acerola", "strawberry", "cocoa", "mango"]
EXCLUIR = ["mangosteen", "guava", "breast", "soy", "almond", "coconut", "human"]

TABELAS = ["Food.csv", "Compound.csv", "Content.csv", "Nutrient.csv"]
TAMANHO_BLOCO = 500_000  # linhas lidas por vez do Content.csv
HOJE = date.today().isoformat()


# ---------------------------------------------------------------- funções
def achar_pacote():
    candidatos = glob.glob(os.path.join(PASTA_FOODB, "*foodb*.tar*"))
    if not candidatos:
        raise FileNotFoundError(
            "Não achei o pacote do FooDB (.tar.gz) em data/raw/foodb/. "
            "Baixe em https://foodb.ca/downloads e coloque o arquivo nessa pasta.")
    return candidatos[0]


def extrair_tabelas(pacote):
    """Extrai do pacote apenas as tabelas necessárias (se ainda não foram extraídas)."""
    os.makedirs(PASTA_TABELAS, exist_ok=True)
    faltando = [t for t in TABELAS if not os.path.exists(os.path.join(PASTA_TABELAS, t))]
    if not faltando:
        print("Tabelas já extraídas anteriormente; pulando a extração.")
        return
    print(f"Abrindo {os.path.basename(pacote)} (pode levar alguns minutos)...")
    with tarfile.open(pacote, "r:*") as tar:
        for membro in tar:
            nome = os.path.basename(membro.name)
            if nome in faltando and membro.isfile():  # ignora metadados que começam com "._"
                print(f"  extraindo {nome}...")
                origem = tar.extractfile(membro)
                with open(os.path.join(PASTA_TABELAS, nome), "wb") as destino:
                    while True:
                        bloco = origem.read(1024 * 1024)
                        if not bloco:
                            break
                        destino.write(bloco)
                faltando.remove(nome)
                if not faltando:
                    break
    if faltando:
        raise FileNotFoundError(f"Não encontrei no pacote: {', '.join(faltando)}")


def ler(nome, **kwargs):
    return pd.read_csv(os.path.join(PASTA_TABELAS, nome), encoding="utf-8",
                       encoding_errors="replace", low_memory=False, **kwargs)


def colunas_existentes(desejadas, disponiveis):
    return [c for c in desejadas if c in disponiveis]


def limpar_para_excel(df):
    """Remove caracteres de controle que o formato .xlsx não aceita."""
    df = df.copy()
    for col in df.columns:
        if not pd.api.types.is_numeric_dtype(df[col]):
            df[col] = df[col].map(
                lambda v: ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v)
    return df


def main():
    os.makedirs(PASTA_SAIDA, exist_ok=True)
    extrair_tabelas(achar_pacote())
    resumo = [f"Extração em {HOJE}", ""]

    # 1. Alimentos
    alimentos = ler("Food.csv")
    nomes = alimentos["name"].fillna("").str.lower()
    filtro = pd.Series(False, index=alimentos.index)
    for termo in ALIMENTOS:
        filtro |= nomes.str.contains(r"\b" + re.escape(termo.lower()) + r"\b", regex=True)
    for termo in EXCLUIR:
        filtro &= ~nomes.str.contains(re.escape(termo.lower()), regex=True)
    selecionados = alimentos[filtro]
    cols_alim = colunas_existentes(
        ["id", "public_id", "name", "name_scientific", "food_group", "food_subgroup"],
        alimentos.columns)
    selecionados[cols_alim].to_csv(os.path.join(PASTA_SAIDA, "alimentos_encontrados.csv"),
                                   sep=";", index=False, encoding="utf-8-sig")
    resumo.append(f"Total de alimentos no FooDB: {len(alimentos)}")
    resumo.append(f"Alimentos encontrados para {ALIMENTOS}: {len(selecionados)}")
    resumo += [f"  - {n}" for n in selecionados["name"]] + [""]
    print(f"{len(selecionados)} alimentos encontrados.")
    if selecionados.empty:
        print("Nenhum alimento encontrado. Revise os termos da lista ALIMENTOS.")
        return
    ids = set(selecionados["id"])

    # 2. Concentrações (Content.csv em blocos)
    cabecalho = ler("Content.csv", nrows=0).columns
    cols_cont = colunas_existentes(
        ["food_id", "source_id", "source_type", "orig_food_part", "orig_content", "orig_min",
         "orig_max", "orig_unit", "standard_content", "orig_method", "preparation_type",
         "citation", "citation_type", "orig_source_name", "orig_citation",
         "orig_food_common_name", "orig_food_id"], cabecalho)
    partes, lidas = [], 0
    print("Lendo Content.csv em blocos...")
    for bloco in ler("Content.csv", usecols=cols_cont, chunksize=TAMANHO_BLOCO):
        lidas += len(bloco)
        partes.append(bloco[bloco["food_id"].isin(ids)])
        print(f"  {lidas:,} linhas lidas...")
    conteudo = pd.concat(partes, ignore_index=True)
    resumo.append(f"Linhas totais em Content.csv: {lidas:,}")
    resumo.append(f"Linhas dos alimentos selecionados: {len(conteudo):,}")

    # 3. Nomes: compostos e nutrientes ficam em tabelas diferentes, com ids que se repetem
    conteudo["source_id"] = pd.to_numeric(conteudo["source_id"], errors="coerce")

    cab_comp = ler("Compound.csv", nrows=0).columns
    col_smiles = next((c for c in cab_comp if "smiles" in c.lower()), None)
    col_inchikey = next((c for c in cab_comp if "inchikey" in c.lower()), None)
    resumo += ["", f"Colunas de identificação usadas: smiles={col_smiles}, inchikey={col_inchikey}"]
    desejadas = {"id", "public_id", "name", "superklass", "klass", col_smiles, col_inchikey}
    compostos = ler("Compound.csv", usecols=lambda c: c in desejadas).rename(columns={
        "id": "source_id", "public_id": "composto_id_foodb", "name": "composto",
        "superklass": "superclasse", "klass": "classe",
        col_smiles: "smiles", col_inchikey: "inchikey"})

    nutrientes = ler("Nutrient.csv", usecols=lambda c: c in {"id", "public_id", "name"})
    nutrientes = nutrientes.rename(columns={
        "id": "source_id", "public_id": "composto_id_foodb", "name": "composto"})
    nutrientes["superclasse"] = "Nutriente"

    for tabela in (compostos, nutrientes):
        tabela["source_id"] = pd.to_numeric(tabela["source_id"], errors="coerce")

    antes = len(conteudo)
    resumo += ["", "Registros por source_type:"]
    resumo += [f"  {k}: {v:,}" for k, v in conteudo["source_type"].value_counts(dropna=False).items()]
    parte_c = conteudo[conteudo["source_type"].eq("Compound")].merge(
        compostos, on="source_id", how="left", indicator=True)
    parte_n = conteudo[conteudo["source_type"].eq("Nutrient")].merge(
        nutrientes, on="source_id", how="left", indicator=True)
    resumo += ["", "Junção (both = achou o nome; left_only = não achou):",
               f"  Compound: {parte_c['_merge'].value_counts().to_dict()}",
               f"  Nutrient: {parte_n['_merge'].value_counts().to_dict()}"]
    conteudo = pd.concat([parte_c, parte_n], ignore_index=True).drop(columns="_merge")
    resumo.append(f"Linhas antes da junção: {antes:,}; depois: {len(conteudo):,}")

    conteudo = conteudo.merge(
        selecionados[["id", "name"]].rename(columns={"id": "food_id", "name": "alimento"}),
        on="food_id", how="left")
    conteudo["fonte"] = "FooDB (foodb.ca), versão 2020"
    conteudo["data_extracao"] = HOJE

    ordem = ["alimento", "composto", "source_type", "source_id", "superclasse", "classe",
             "smiles", "inchikey", "orig_food_part", "orig_content", "orig_min", "orig_max",
             "orig_unit", "standard_content", "orig_method", "preparation_type", "citation",
             "citation_type", "orig_source_name", "orig_citation", "orig_food_common_name",
             "orig_food_id", "composto_id_foodb", "food_id", "fonte", "data_extracao"]
    conteudo = conteudo[[c for c in ordem if c in conteudo.columns]]
    conteudo.to_csv(os.path.join(PASTA_SAIDA, "conteudo_amostra.csv"),
                    sep=";", index=False, encoding="utf-8-sig")

    # 4. Indicadores de qualidade
    com_valor = conteudo["orig_content"].notna().sum() if "orig_content" in conteudo else 0
    resumo += [
        f"Registros alimento x composto: {len(conteudo):,}",
        f"  com concentração informada: {com_valor:,} "
        f"({100 * com_valor / max(len(conteudo), 1):.0f}%)",
        "", "Registros por alimento:",
    ] + [f"  {k}: {v:,}" for k, v in conteudo["alimento"].value_counts().items()]
    if "orig_unit" in conteudo:
        resumo += ["", "Unidades encontradas (mostram a necessidade de padronização):"]
        resumo += [f"  {k}: {v:,}" for k, v in conteudo["orig_unit"].value_counts().head(15).items()]
    if "superclasse" in conteudo:
        resumo += ["", "Classes químicas mais frequentes:"]
        resumo += [f"  {k}: {v:,}" for k, v in conteudo["superclasse"].value_counts().head(10).items()]
    if "citation_type" in conteudo:
        tab = pd.crosstab(conteudo["citation_type"].fillna("vazio"), conteudo["orig_content"].notna())
        tab = tab.reindex(columns=[True, False], fill_value=0)
        tab.columns = ["com_valor", "sem_valor"]
        resumo += ["", "Registros por citation_type (com e sem concentração):"]
        resumo += [f"  {k}: {r.com_valor:,} com valor, {r.sem_valor:,} sem valor"
                   for k, r in tab.iterrows()]
    eh_comp = conteudo["source_type"].eq("Compound")
    for campo in ["smiles", "inchikey"]:
        if campo in conteudo:
            n = conteudo.loc[eh_comp, campo].notna().sum()
            resumo.append(f"Registros de compostos com {campo}: {n:,} de {eh_comp.sum():,}")
    if len(conteudo) > 1_000_000:
        resumo.append("ATENÇÃO: a aba 'conteudo' do Excel foi cortada em 1.000.000 linhas; "
                      "o CSV tem todas.")

    with open(os.path.join(PASTA_SAIDA, "resumo.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(resumo))

    # 5. Planilha única (o Excel aceita até 1.048.576 linhas por aba)
    with pd.ExcelWriter(os.path.join(PASTA_SAIDA, "foodb_amostra.xlsx")) as planilha:
        limpar_para_excel(selecionados[cols_alim]).to_excel(planilha, sheet_name="alimentos", index=False)
        limpar_para_excel(conteudo.head(1_000_000)).to_excel(planilha, sheet_name="conteudo", index=False)
        pd.DataFrame({"resumo": resumo}).to_excel(planilha, sheet_name="resumo", index=False)

    print("\n".join(resumo))
    print(f"\nArquivos salvos em: {PASTA_SAIDA}")


if __name__ == "__main__":
    main()
