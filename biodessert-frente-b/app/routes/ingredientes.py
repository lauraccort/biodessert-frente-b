"""Ingredientes básicos do FoodData Central."""

from fastapi import APIRouter, HTTPException, Query

from app.dados import INGREDIENTES, contem

router = APIRouter(prefix="/ingredientes", tags=["Ingredientes"])


@router.get("", summary="Listar ingredientes")
def listar_ingredientes(
    nome: str | None = Query(None, description="Parte do nome, em português ou inglês. Ex.: morango"),
    categoria: str | None = Query(None, description="Ex.: fruta, base láctea, ovo, fibra"),
    componente: str | None = Query(None, description="Mostrar só os componentes que contêm "
                                                     "este texto. Ex.: calcium, vitamin c"),
):
    """Lista os ingredientes básicos, com filtros opcionais."""
    resultado = INGREDIENTES
    if nome:
        resultado = [i for i in resultado if contem(nome, i["nome"], i["descricao_original"])]
    if categoria:
        resultado = [i for i in resultado if contem(categoria, i.get("categoria"))]
    if componente:
        resultado = [dict(i, composicao=[c for c in i["composicao"]
                                         if contem(componente, c["componente"])])
                     for i in resultado]
    return {"total": len(resultado), "ingredientes": resultado}


@router.get("/{id_ingrediente}", summary="Obter ingrediente")
def obter_ingrediente(id_ingrediente: str):
    """Um ingrediente pelo código do DataHub. Ex.: ING-0001"""
    for i in INGREDIENTES:
        if i["id"].lower() == id_ingrediente.lower():
            return i
    raise HTTPException(status_code=404, detail=f"Ingrediente {id_ingrediente} não encontrado")
