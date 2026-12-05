# BioDessert DataHub – Frente B (Ingredientes e Formulações)

Protótipo da Frente B do BioDessert DataHub, projeto de extensão e desenvolvimento tecnológico com a SymbioPlus Biotecnologia sobre sobremesas lácteas funcionais. Extrai dados de bases públicas, organiza-os em JSON com a fonte de cada informação e os disponibiliza por uma API.

O fluxo tem três etapas: **extrair** (`scripts/extracao`), **estruturar** (`scripts/gerar_json`) e **disponibilizar** (`app`).

## Estrutura

```
app/                      API (FastAPI)
  main.py                 cria a aplicação e registra as rotas
  config.py               caminhos dos JSONs (podem vir de variáveis de ambiente)
  dados.py                leitura dos JSONs e funções de busca em texto
  routes/                 rotas: geral, ingredientes e formulações
scripts/
  extracao/               fdc.py, off.py e foodb.py: extraem as bases para data/raw
  gerar_json/             ingredientes_fdc.py, formulacoes.py e ingredientes_funcionais.py: geram os JSONs em data/processed
  analises/               comparacao_fdc_foodb.py: verifica a origem dos valores do FooDB
data/
  raw/                    saídas das extrações (fdc, off, foodb)
  artigos/                planilha de formulações extraídas de artigos
  funcionais/             fichas de ingredientes funcionais fora do FDC (polióis, edulcorantes, fibras, gomas)
  processed/              JSONs lidos pela API
docs/                     materiais de apoio (lista de nutrientes para curadoria)
tests/                    testes automáticos da API
```

## Instalação

Requer Python 3.11 ou mais recente. Na raiz do repositório:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Se o `activate` der erro de permissão no PowerShell, rode antes:
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`

## Rodar a API

Com os JSONs em `data/processed/`:

```powershell
python -m uvicorn app.main:app --reload
```

Abra http://127.0.0.1:8000/docs para testar os endpoints.

Também dá para rodar com `python -m app.main`.

**Interface para apresentação:** http://127.0.0.1:8000/interface mostra os mesmos dados numa página simples, para quem não é da área: busca de ingredientes e formulações, detalhes com a fonte de cada dado, frequência dos aditivos e uma explicação sobre as bases. A página fica em `app/static/interface.html` e só lê a API, sem guardar nada.

| Rota | O que faz |
|---|---|
| `GET /` | Resumo dos dados disponíveis |
| `GET /ingredientes` | Ingredientes básicos, com filtros por nome, categoria e componente |
| `GET /ingredientes/{id}` | Um ingrediente pelo código (ex.: `ING-0001`) |
| `GET /formulacoes` | Formulações de produtos comerciais e de artigos, com filtros por origem, nível de detalhe, tipo de produto, aditivo, função e ingrediente |
| `GET /formulacoes/{id}` | Uma formulação pelo código |
| `GET /aditivos` | Em quantas formulações aparece cada aditivo, por base |
| `GET /fontes` | Fontes de todos os registros |

## Gerar os dados

Todos os comandos são rodados a partir da raiz do repositório.

**1. Extrair as bases**

```powershell
$env:FDC_API_KEY = "sua-chave"          # gratuita em https://fdc.nal.usda.gov/api-key-signup.html
python scripts/extracao/fdc.py

$env:OFF_CONTATO = "email@dominio.com"  # e-mail exigido pela API do Open Food Facts
python scripts/extracao/off.py
```

A API do Open Food Facts é instável; para extrações grandes, a plataforma recomenda o download completo da base. O FooDB (`scripts/extracao/foodb.py`) exige o pacote CSV baixado de https://foodb.ca/downloads em `data/raw/foodb/`.

**2. Gerar os JSONs**

```powershell
python scripts/gerar_json/ingredientes_fdc.py
python scripts/gerar_json/formulacoes.py
python scripts/gerar_json/ingredientes_funcionais.py
```

Depois, reinicie a API.

## Formulações

O arquivo `formulacoes.json` reúne três origens, diferenciadas por `tipo_fonte`, `base` e `nivel_detalhe`:

| Origem | Nível de detalhe típico |
|---|---|
| Open Food Facts (produtos brasileiros) | qualitativo: lista de ingredientes sem quantidades |
| FoodData Central Branded (EUA/Nova Zelândia) | qualitativo |
| Artigos científicos | quantitativo: quantidades, preparo e resultados |

Cada ingrediente informa a origem da sua quantidade. Percentuais estimados pelo Open Food Facts são cálculos da plataforma e não contam como quantidade. As formulações de artigos são preenchidas na planilha `data/artigos/modelo_formulacoes_artigos.xlsx`, que deve ser salva como `data/artigos/formulacoes_artigos.xlsx`.

## Ingredientes básicos

O arquivo `ingredientes_fdc.json` traz cerca de 50 ingredientes do FoodData Central (Foundation e SR Legacy), com composição por 100 g. Foundation e SR Legacy só são unidos quando têm o mesmo `ndb_number`; em caso de divergência prevalece o Foundation, e os componentes que só existem no SR Legacy são acrescentados. Cada valor indica de qual alimento veio.

## Testes

```powershell
pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

Os testes usam dados fictícios mínimos e não dependem das extrações.

## Fontes e licenças dos dados

| Base | Licença | Observação |
|---|---|---|
| FoodData Central (USDA) | Domínio público | Citar a fonte |
| Open Food Facts | Open Database License (ODbL) | Citar “Open Food Facts contributors”; bases derivadas publicadas devem manter a mesma licença |
| FooDB | Uso comercial exige permissão dos autores | Dados do FooDB não são distribuídos neste repositório |

Cada registro dos JSONs guarda a base, o identificador, o link e a data da consulta.
