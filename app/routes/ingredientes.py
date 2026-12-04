"""Ingredientes: básicos do FoodData Central e fichas de ingredientes funcionais."""

from fastapi import APIRouter, HTTPException, Query

from app.dados import INGREDIENTES, contem, simplificar

router = APIRouter(prefix="/ingredientes", tags=["Ingredientes"])


@router.get("", summary="Listar ingredientes")
def listar_ingredientes(
    nome: str | None = Query(None, description="Parte do nome, em português ou inglês, sinônimo "
                                               "ou código INS. Ex.: morango, estévia, 407"),
    categoria: str | None = Query(None, description="Ex.: fruta, base láctea, poliol, edulcorante, "
                                                    "gelificante"),
    origem: str | None = Query(None, description="FoodData Central ou ficha de ingrediente "
                                                 "funcional (basta parte: fdc, ficha, funcional)"),
    componente: str | None = Query(None, description="Mostrar só os componentes que contêm "
                                                     "este texto. Ex.: calcium, vitamin c"),
):
    """Lista os ingredientes do FoodData Central e as fichas de ingredientes funcionais
    (polióis, edulcorantes, fibras e gomas), com filtros opcionais."""
    resultado = INGREDIENTES
    if origem:
        alvo = "FoodData Central" if simplificar(origem) in ("fdc", "usda") else origem
        resultado = [i for i in resultado if contem(alvo, i["origem"])]
    if nome:
        resultado = [i for i in resultado
                     if contem(nome, i["nome"], i.get("descricao_original"), i.get("ins"),
                               *i.get("sinonimos", []))]
    if categoria:
        resultado = [i for i in resultado if contem(categoria, i.get("categoria"))]
    if componente:
        # só os ingredientes do FDC têm composição; as fichas passam sem alteração
        resultado = [dict(i, composicao=[c for c in i["composicao"]
                                         if contem(componente, c["componente"])])
                     if "composicao" in i else i
                     for i in resultado]
    return {"total": len(resultado), "ingredientes": resultado}


@router.get("/{id_ingrediente}", summary="Obter ingrediente")
def obter_ingrediente(id_ingrediente: str):
    """Um ingrediente pelo código do DataHub. Ex.: ING-0001 (FDC) ou FUN-001 (ficha)"""
    for i in INGREDIENTES:
        if i["id"].lower() == id_ingrediente.lower():
            return i
    raise HTTPException(status_code=404, detail=f"Ingrediente {id_ingrediente} não encontrado")
