# YouTube Channel Scraper

Aplicação web para extrair títulos, descrições e datas de publicação de vídeos
de um canal do YouTube dentro de um período escolhido, usando `yt-dlp` (sem
depender da YouTube Data API oficial).

## Requisitos

- Python 3.12+

## Instalação

Com `uv` (recomendado, já usado neste projeto):

```bash
uv sync
```

Ou com pip puro:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Executando

```bash
uvicorn app.main:app --reload
```

Acesse http://127.0.0.1:8000 no navegador.

## Uso

1. Informe o canal (URL completa, `@handle` ou nome sem `@`).
2. Escolha um atalho de período ou "Personalizado" com datas específicas.
3. Clique em "Buscar vídeos" e acompanhe o progresso.
4. Ao concluir, veja a lista de vídeos e exporte em JSON ou CSV.

## Rodando os testes

```bash
uv run pytest
```

## Limitações conhecidas

- Resultados ficam apenas em memória e expiram 1 hora após a conclusão do job.
- Apenas uma extração roda por vez (fila FIFO) para reduzir risco de
  rate-limiting do YouTube.
- Não baixa vídeos — apenas metadados (título, descrição, data, URL).
