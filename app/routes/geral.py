"""Visão geral dos dados e lista de fontes."""

from fastapi import APIRouter, Query

from app.dados import (DADOS_FORM, DADOS_FUN, DADOS_ING, FORMULACOES, FUNCIONAIS, INGREDIENTES,
                       INGREDIENTES_FDC, contem)

router = APIRouter(tags=["Geral"])


@router.get("/", summary="Visão geral")
def inicio():
    """Resumo dos dados disponíveis em cada parte da API."""
    return {
        "ingredientes": {
            "total": len(INGREDIENTES),
            "foodData_central": {
                "fonte": "FoodData Central (USDA), domínio público",
                "total": len(INGREDIENTES_FDC),
                "gerado_em": DADOS_ING.get("gerado_em"),
                "regra_de_juncao": DADOS_ING.get("regra_de_juncao"),
            },
            "fichas_de_ingredientes_funcionais": {
                "total": len(FUNCIONAIS),
                "gerado_em": DADOS_FUN.get("gerado_em"),
                "observacao": DADOS_FUN.get("observacao"),
            },
        },
        "formulacoes": {
            "total": len(FORMULACOES),
            "por_origem_e_nivel_de_detalhe": DADOS_FORM.get("resumo"),
            "niveis_de_detalhe": DADOS_FORM.get("niveis_de_detalhe"),
            "gerado_em": DADOS_FORM.get("gerado_em"),
            "observacao": DADOS_FORM.get("observacao"),
        },
        "endpoints": ["/ingredientes", "/ingredientes/{id}", "/formulacoes",
                      "/formulacoes/{id}", "/aditivos", "/fontes"],
    }


@router.get("/fontes", summary="Listar fontes")
def listar_fontes(base: str | None = Query(None, description="Ex.: FoodData, Open Food Facts, artigo")):
    """Todas as fontes usadas, ligadas ao registro a que pertencem."""
    fontes = []
    for registro in INGREDIENTES + FORMULACOES:
        for f in registro["fontes"]:
            fontes.append({"registro_id": registro["id"], "registro": registro["nome"], **f})
    if base:
        fontes = [f for f in fontes
                  if contem(base, f.get("base"), f.get("tipo"), f.get("referencia"))]
    return {"total": len(fontes), "fontes": fontes}
