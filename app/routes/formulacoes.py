"""Formulações: produtos comerciais (Open Food Facts e FDC Branded) e artigos científicos."""

from collections import defaultdict

from fastapi import APIRouter, HTTPException, Query

from app.dados import FORMULACOES, contem, simplificar

router = APIRouter(tags=["Formulações"])


@router.get("/formulacoes", summary="Listar formulações")
def listar_formulacoes(
    tipo_fonte: str | None = Query(None, description="produto comercial ou artigo científico"),
    base: str | None = Query(None, description="Ex.: Open Food Facts, FoodData Central"),
    nivel_detalhe: str | None = Query(None, description="qualitativo, parcial, quantitativo "
                                                        "ou sem lista de ingredientes"),
    nome: str | None = Query(None, description="Parte do nome ou da marca. Ex.: pudim, Vigor"),
    tipo_produto: str | None = Query(None, description="Categoria legal ou subtipo. Ex.: "
                                                       "sobremesa láctea, leite fermentado, bebida "
                                                       "láctea, gelado comestível, iogurte, pudim"),
    aditivo: str | None = Query(None, description="Nome ou código do aditivo. Ex.: carragena, E407"),
    funcao: str | None = Query(None, description="Função de algum aditivo ou ingrediente. "
                                                 "Ex.: espessante, edulcorante, prebiótico"),
    ingrediente: str | None = Query(None, description="Texto em algum ingrediente. Ex.: inulina"),
    limite: int = Query(50, ge=1, le=500, description="Máximo de formulações na resposta"),
):
    """Lista as formulações das três origens, com filtros que podem ser combinados."""
    r = FORMULACOES
    if tipo_fonte:
        r = [f for f in r if contem(tipo_fonte, f["tipo_fonte"])]
    if base:
        r = [f for f in r if contem(base, f.get("base"))]
    if nivel_detalhe:
        r = [f for f in r if simplificar(nivel_detalhe) == simplificar(f["nivel_detalhe"])]
    if nome:
        r = [f for f in r if contem(nome, f.get("nome"), f.get("marca"))]
    if tipo_produto:
        r = [f for f in r if contem(tipo_produto, f.get("tipo_produto"), f.get("subtipo_produto"))]
    if aditivo:
        r = [f for f in r if any(contem(aditivo, a.get("codigo"), a.get("nome"))
                                 for a in f["aditivos"])]
    if funcao:
        r = [f for f in r
             if any(contem(funcao, a.get("funcao")) for a in f["aditivos"])
             or any(contem(funcao, i.get("funcao_no_produto")) for i in f["ingredientes"])]
    if ingrediente:
        r = [f for f in r if any(contem(ingrediente, i.get("texto")) for i in f["ingredientes"])]
    return {"total": len(r), "mostrando": min(limite, len(r)), "formulacoes": r[:limite]}


@router.get("/formulacoes/{id_formulacao}", summary="Obter formulação")
def obter_formulacao(id_formulacao: str):
    """Uma formulação pelo código. Ex.: FORM-OFF-7891025124177, FORM-FDC-123456"""
    for f in FORMULACOES:
        if f["id"].lower() == id_formulacao.lower():
            return f
    raise HTTPException(status_code=404, detail=f"Formulação {id_formulacao} não encontrada")


@router.get("/aditivos", summary="Resumo dos aditivos")
def resumo_aditivos(
    funcao: str | None = Query(None, description="Filtrar por função. Ex.: espessante"),
):
    """Em quantas formulações aparece cada aditivo, por base. Só conta formulações com
    lista de ingredientes. Os nomes do OFF (pelo código INS) e do FDC Branded (por
    palavra-chave no rótulo) ainda não estão totalmente padronizados entre si."""
    com_lista = [f for f in FORMULACOES if f["ingredientes"]]
    uso = defaultdict(lambda: defaultdict(set))
    info = {}
    for f in com_lista:
        for a in f["aditivos"]:
            nome = a.get("nome") or a.get("codigo")
            chave = simplificar(nome)  # "Carragena" (OFF) e "carragena" (FDC) contam juntos
            uso[chave][f.get("base") or f["tipo_fonte"]].add(f["id"])
            info.setdefault(chave, (nome, a.get("funcao")))
    itens = [{"aditivo": info[k][0], "funcao": info[k][1],
              "formulacoes": sum(len(v) for v in por_base.values()),
              "por_base": {b: len(v) for b, v in por_base.items()}}
             for k, por_base in uso.items()]
    if funcao:
        itens = [i for i in itens if contem(funcao, i["funcao"])]
    itens.sort(key=lambda i: -i["formulacoes"])
    return {"formulacoes_consideradas": len(com_lista), "total_aditivos": len(itens),
            "aditivos": itens}
