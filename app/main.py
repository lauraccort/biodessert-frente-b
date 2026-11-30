"""BioDessert DataHub | Frente B - API de ingredientes e formulações.

Rodar a partir da raiz do repositório:
    python -m uvicorn app.main:app --reload
Documentação interativa: http://127.0.0.1:8000/docs
"""

from fastapi import FastAPI

from app.routes import formulacoes, geral, ingredientes

app = FastAPI(
    title="BioDessert DataHub – Frente B (protótipo)",
    description="Ingredientes básicos (FoodData Central) e formulações de produtos comerciais "
                "(Open Food Facts e FDC Branded) e de artigos científicos, com a fonte e o nível "
                "de detalhe da composição de cada registro.",
    version="0.4",
)

app.include_router(geral.router)
app.include_router(ingredientes.router)
app.include_router(formulacoes.router)
