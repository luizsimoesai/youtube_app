# YouTube Scraper

Aplicação web para extrair títulos, descrições, datas de publicação e,
opcionalmente, transcrições de vídeos do YouTube. A entrada pode ser um canal,
uma playlist ou um vídeo único, e a extração usa `yt-dlp` (sem depender da
YouTube Data API oficial, então não há chave de API nem custo).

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

1. Informe a fonte no campo "Canal, playlist ou vídeo". Aceita:
   - **Canal**: URL completa do canal, `@handle` ou nome sem `@`.
   - **Playlist**: URL no formato `https://www.youtube.com/playlist?list=...`.
   - **Vídeo único**: URL `youtube.com/watch?v=...`, `youtu.be/...` ou
     `youtube.com/shorts/...`.
2. Escolha um atalho de período ou "Personalizado" com datas específicas.
   O filtro vale para canais e playlists; para vídeo único ele é ignorado.
3. Opcionalmente marque "Incluir transcrição" (veja a seção abaixo).
4. Clique em "Buscar vídeos" e acompanhe o progresso.
5. Ao concluir, veja a lista de vídeos e exporte em JSON ou CSV.

## Transcrições

Com "Incluir transcrição" marcado, o app busca a legenda de cada vídeo:

- Usa o **idioma original** do vídeo. Não há tradução.
- Prefere legendas **manuais**; se não houver, usa as **automáticas**.
- O texto é um bloco contínuo, **sem timestamps**.
- Vídeos sem legenda disponível ficam marcados como **"Sem transcrição"** na
  tela e não interrompem a extração.

Nas exportações JSON e CSV, os campos de transcrição (`transcript`,
`transcript_language`, `transcript_status`) só aparecem quando a opção estava
marcada.

## Pasta de saída

Quando a transcrição está marcada, o app grava também uma pasta local com o
resultado completo:

```
outputs/<fonte>_<YYYY-MM-DD>/
├── index.md        # lista de vídeos com links para cada arquivo
├── videos.json     # mesmo conteúdo da exportação JSON
├── videos.csv      # mesmo conteúdo da exportação CSV
└── 2026-01-15_titulo-do-video_ID.md   # um arquivo por vídeo
```

- `<fonte>` é o nome do canal, da playlist ou do vídeo, em slug. Se a pasta
  já existir no mesmo dia, é criada uma nova com sufixo (`-2`, `-3`, ...).
- Cada `.md` traz título, data, URL, idioma da transcrição, descrição e
  transcrição (ou um aviso de que ela não está disponível).
- A raiz pode ser alterada pela variável de ambiente `OUTPUTS_DIR`. Sem ela,
  usa a pasta `outputs/` na raiz do projeto. A pasta `outputs/` está no
  `.gitignore`. Um `OUTPUTS_DIR` relativo é resolvido a partir do diretório
  em que o servidor foi iniciado.
- Se a gravação da pasta falhar, o job termina mesmo assim, com os resultados
  disponíveis e um aviso na tela (a pasta não é criada).
- A pasta é gravada apenas no disco da máquina onde o app roda.

## Rodando os testes

```bash
uv run pytest
```

## Limitações conhecidas

- **Rate-limit**: o `yt-dlp` lê páginas públicas do YouTube, sem API oficial.
  Extrair canais grandes ou usar a transcrição em muitos vídeos faz várias
  requisições por vídeo, e o YouTube pode limitar ou recusar o acesso
  temporariamente. Use com moderação e em períodos menores quando houver erro.
- **Sem tradução**: a transcrição sai somente no idioma original do vídeo.
- **Sem transcrição**: vídeos sem legenda manual ou automática, ou com legenda
  indisponível para o `yt-dlp`, aparecem como "Sem transcrição".
- **Sem timestamps**: a transcrição é um texto corrido, sem marcações de tempo.
- **Pasta de saída local**: a pasta `outputs/` é gravada apenas no computador
  onde o app roda. Não há upload nem compartilhamento automático.
- **Resultados em memória**: os resultados do job ficam em memória e expiram
  1 hora após a conclusão. Depois disso, a tela e os downloads pelo app deixam
  de funcionar, mas a pasta em `outputs/` continua no disco.
- Apenas uma extração roda por vez (fila FIFO) para reduzir risco de
  rate-limiting.
- Não baixa vídeos nem áudio: apenas metadados (título, descrição, data, URL)
  e, se marcado, a transcrição.
