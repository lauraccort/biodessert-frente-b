"""BioDessert DataHub | Frente B - API de ingredientes e formulações.

Rodar a partir da raiz do repositório:
    python -m app.main
Interface para apresentação: http://127.0.0.1:8000/interface
Documentação interativa:     http://127.0.0.1:8000/docs
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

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


# Interface simples para quem não é da área: uma página que consulta esta mesma API.
INTERFACE = Path(__file__).resolve().parent / "static" / "interface.html"


@app.get("/interface", include_in_schema=False)
def interface():
    return FileResponse(INTERFACE)


# Permite rodar com:  python -m app.main
if __name__ == "__main__":
    import uvicorn
    print("Interface: http://127.0.0.1:8000/interface   |   Documentação: http://127.0.0.1:8000/docs")
    uvicorn.run(app, host="127.0.0.1", port=8000)
