# YouTube Channel Scraper — Web App

Data: 2026-07-21
Status: Aprovado

## Objetivo

Construir uma aplicação web em Python que extrai título, descrição e data de
publicação de vídeos de um canal do YouTube dentro de um período escolhido
pelo usuário, sem usar a YouTube Data API oficial — usando `yt-dlp`, com a
mesma lógica do script de referência `youtube_channel_scraper.py`, adaptada
para rodar como backend web com FastAPI + frontend estático simples.

## Escopo

**Dentro do escopo:**
- Formulário web para informar canal (URL completa, `@handle`, ou handle sem `@`)
  e período (atalhos rápidos ou datas customizadas).
- Extração em background, com progresso consultável via polling.
- Exibição dos resultados em tabela, com descrição truncada/expansível.
- Exportação dos resultados em JSON e CSV.
- Tratamento amigável de canal inválido, canal sem vídeos no período, e
  rate-limiting do YouTube (retry simples).

**Fora do escopo (explícito no pedido original):**
- Autenticação de usuários.
- Banco de dados persistente (resultados só em memória, com expiração por tempo).
- Download dos vídeos em si (apenas metadados).

## Arquitetura

### Estrutura de projeto

```
app/
  main.py          # FastAPI app, rotas, serve static/ e template inicial
  extractor.py     # lógica de scraping baseada no script de referência
  jobs.py          # job store em memória, fila de execução, TTL sweep
  models.py        # schemas Pydantic (request/response)
  static/
    index.html
    app.js
    style.css
requirements.txt    # dependências para uso com pip puro
README.md           # instruções de instalação/execução
```

O `pyproject.toml` já existente (criado via `uv init`) é atualizado com as
dependências reais do projeto (fastapi, uvicorn, yt-dlp, jinja2, python-multipart
se necessário). O `main.py` da raiz deixa de ser usado — o entrypoint passa a
ser `app/main.py`, rodado via `uvicorn app.main:app --reload`. `requirements.txt`
é gerado/mantido em paralelo para quem preferir pip puro, sem uv.

### Normalização do canal

Dada a entrada do usuário (URL completa, `@handle`, ou nome sem `@`), a função
de normalização em `extractor.py` produz sempre uma URL da aba `/videos`:
- Se já é uma URL `youtube.com/...`: garante que termina em `/videos` (adiciona
  se faltar, remove sufixos como `/streams`, `/shorts` substituindo por `/videos`).
- Se começa com `@`: monta `https://www.youtube.com/@handle/videos`.
- Se é só um nome sem `@`: assume que é um handle e monta
  `https://www.youtube.com/@nome/videos`.

### Fila de jobs e execução em background

- Um único worker assíncrono (task criada no startup do FastAPI) consome uma
  `asyncio.Queue` de jobs. Apenas **um job roda por vez** (decisão explícita,
  para reduzir risco de rate-limit do YouTube); jobs extras aguardam na fila
  com status `pending`.
- `POST /api/extract` cria o registro do job (status `pending`), enfileira e
  retorna o `job_id` imediatamente — não bloqueia a requisição.
- O worker processa jobs em ordem FIFO, atualizando o registro para `running`
  ao começar.
- Todas as chamadas ao `yt-dlp` (bloqueantes por natureza) rodam via
  `asyncio.to_thread(...)` dentro do worker, para nunca travar o event loop
  nem as rotas de status/polling durante a extração.

### Lógica de extração (`extractor.py`)

Baseada diretamente no script de referência:
1. `get_channel_video_ids(channel_url)`: lista rápida via
   `extract_flat="in_playlist"` — retorna todos os IDs de vídeo do canal (e o
   total, usado como "total estimado" no progresso). Erros aqui (canal não
   encontrado, sem entradas) resultam em job `error` com mensagem amigável.
2. Para cada vídeo, na ordem retornada pelo YouTube (cronológica decrescente):
   - `get_video_details(video_id)`: extrai título, descrição, `upload_date`.
   - **Otimização segura:** como a listagem já vem do mais novo para o mais
     velho, ao encontrar o primeiro vídeo com `upload_date < start_date`, o
     loop para de processar os vídeos restantes (eles serão todos mais antigos
     ainda). Isso não compromete corretude — não há salto de vídeos dentro do
     período, apenas corte antecipado da cauda antiga.
   - Vídeos com `upload_date > end_date` são pulados (mas o loop continua,
     pois pode haver vídeos fixados fora de ordem no topo).
   - Vídeos dentro do período são acumulados no resultado.
   - Progresso (`processed`/`total`) é atualizado a cada vídeo processado.
3. **Retry:** cada chamada de `get_video_details` tenta até 2 vezes (1 retry)
   com backoff de 2s em exceções do `yt-dlp` (timeouts, erros de rede,
   possível rate-limit). Se as 2 tentativas falharem, aquele vídeo específico
   é pulado (log interno) e a extração continua — não derruba o job inteiro.

### Job store e expiração

- Dict em memória: `job_id -> JobRecord` (status, processed, total, results,
  error_message, created_at, finished_at).
- Status possíveis: `pending`, `running`, `done`, `error`.
- TTL de **1 hora a partir da conclusão** (`done` ou `error`). Uma tarefa
  periódica (a cada poucos minutos) percorre o dict e remove jobs expirados.
  Jobs em `pending`/`running` nunca expiram no meio da execução.
- Acesso a um `job_id` que expirou ou nunca existiu retorna 404 com mensagem
  clara ("job não encontrado ou expirado").

### API

- `POST /api/extract`
  - Request: `{ channel: str, start_date: str | null, end_date: str | null, preset: str | null }`
    (o frontend traduz os atalhos rápidos — "última semana", "último mês" etc.
    — em `start_date`/`end_date` absolutos antes de enviar; "todo o período"
    envia ambos como `null`.)
  - Response: `{ job_id: str }` (imediato, sem bloquear).
- `GET /api/status/{job_id}`
  - Response: `{ status, processed, total, error_message }`.
- `GET /api/results/{job_id}`
  - Response: lista de vídeos já filtrados: `{ id, title, description, upload_date, url }[]`.
  - Se `status != done`, retorna 409 com mensagem indicando que o job ainda
    não terminou.
- `GET /api/export/{job_id}?format=json|csv`
  - Retorna arquivo para download (`Content-Disposition: attachment`).
  - 409 se o job não estiver `done`; 404 se não existir/expirou.

### Frontend

- `index.html` (servido via Jinja2 ou estático simples) com:
  - Campo de texto para o canal.
  - Atalhos rápidos (botões): Última semana, Último mês, Últimos 3 meses,
    Últimos 6 meses, Este ano, Todo o período.
  - Toggle "Personalizado" que habilita dois `<input type="date">`.
  - Botão "Buscar vídeos".
- `app.js`:
  - Calcula datas absolutas para os atalhos rápidos no client-side.
  - `POST /api/extract`, recebe `job_id`.
  - Faz polling em `GET /api/status/{job_id}` a cada ~1.5s, atualizando uma
    barra/contador "X de Y vídeos processados".
  - Ao `status == done`, busca `GET /api/results/{job_id}` e renderiza tabela
    (Título, Data, Descrição truncada com toggle "ver mais"/"ver menos"
    client-side, Link).
  - Botões "Exportar JSON"/"Exportar CSV" apontam para
    `/api/export/{job_id}?format=...` via link de download direto.
  - Em `status == error`, ou em falhas de rede/HTTP, mostra banner de erro
    com a mensagem amigável (sem tela em branco).
- `style.css`: estilização simples, sem framework.

## Tratamento de erros

- Canal inválido/inexistente: erro do `yt-dlp` na listagem inicial é
  capturado, job vai para `error` com mensagem tipo "Canal não encontrado.
  Verifique o nome/handle e tente novamente."
- Sem vídeos no período: job termina `done` com lista vazia; frontend mostra
  mensagem "Nenhum vídeo encontrado nesse período." em vez de tabela vazia.
- Rate limiting do YouTube: retry (2 tentativas, backoff 2s) por vídeo; se
  persistir globalmente (ex: listagem inicial falha por rate-limit), mensagem
  clara sugerindo tentar novamente mais tarde.
- Nenhuma exceção não tratada deve chegar a um 500 genérico nas rotas —
  handlers específicos traduzem erros esperados em respostas JSON com
  mensagem e status HTTP apropriado (404/409/422).

## Fora de escopo / não implementado agora

- Autenticação de usuários.
- Banco de dados persistente.
- Download dos vídeos (apenas metadados: título, descrição, data, URL).
- Concorrência de múltiplos jobs simultâneos (fila serializada, 1 por vez).
- Server-Sent Events (polling escolhido por simplicidade).
