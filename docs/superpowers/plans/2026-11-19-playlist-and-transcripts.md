# Playlists, Vídeo Único e Transcrições Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** O app aceita canal, playlist ou vídeo único, extrai opcionalmente a transcrição (idioma original, sem timestamps), grava uma pasta organizada em `outputs/` e ganha um visual claro com azuis, cinzas e destaques vermelhos.

**Architecture:** `extractor.py` classifica a entrada e extrai vídeos (com transcrição via legendas do `yt-dlp`); um módulo novo `exports.py` concentra CSV/JSON (hoje em `main.py`) e `output.py` grava a pasta; `jobs.py` orquestra e `main.py` expõe tudo na API. O frontend continua estático (HTML/CSS/JS puros).

**Tech Stack:** Python 3.12, FastAPI, yt-dlp, pytest (com `unittest.mock` para `yt_dlp.YoutubeDL`), HTML/CSS/JS sem framework.

**Spec:** `docs/superpowers/specs/2026-11-19-playlist-and-transcripts-design.md`

## Global Constraints

- Sem API do Google, sem chave, sem custo: só `yt-dlp`.
- Validação de host YouTube (`ALLOWED_YOUTUBE_HOSTS`) e neutralização de fórmulas no CSV (`=`, `+`, `-`, `@`) continuam valendo, inclusive para `transcript`.
- Transcrição desligada (`include_transcript=False`, o padrão): nenhuma pasta criada, CSV com as mesmas colunas de hoje.
- Transcrição: texto corrido sem timestamps; idioma original do vídeo, legenda manual antes da automática; nunca traduzir.
- Filtro de período: canal mantém o `break` no primeiro vídeo mais antigo; playlist usa `continue`; vídeo único ignora o filtro.
- Pasta de saída: `outputs/<fonte>_<YYYY-MM-DD>/` (colisão → sufixo `-2`, `-3`), raiz via env `OUTPUTS_DIR`; nomes só `[a-z0-9-]`.
- Um job por vez (fila FIFO); resultados em memória expiram em 1 h.
- Campo da requisição continua `channel` (compatibilidade), mais `include_transcript: bool = False`.
- Frontend: tons claros, cinzas e azuis, destaque vermelho YouTube (`#cc0000` já é o `--accent` atual). Só tema claro (decisão: remover o `prefers-color-scheme: dark`).
- Textos da interface em português.

## Review Focus

- URL com `v=` **e** `list=` → tratada como vídeo (Task 1).
- Playlist com itens privados/removidos (entradas `None` na listagem plana) → pulados sem quebrar o job (Task 2).
- Legenda inexistente, URL de legenda que falha ou resposta que não é JSON → vídeo `unavailable`, job continua (Task 3).
- Transcrição começando com `=`/`+`/`-`/`@` no CSV → neutralizada (Task 5).
- Títulos com `/`, `..`, emoji, vazios, muito longos ou repetidos → nomes de arquivo seguros e únicos, nada escrito fora da pasta (Task 6).

---

### Task 1: Classificar a entrada (canal / playlist / vídeo)

**Files:**
- Modify: `app/extractor.py`
- Test: `tests/test_extractor.py`

**Interfaces:**
- Produces: `classify_source(raw: str) -> tuple[str, str]` retornando `(kind, url)` com `kind` em `"channel" | "playlist" | "video"`. Para canal, `url` é exatamente o que `normalize_channel_url(raw)` devolve (função existente, mantida).

- [ ] **Step 1: Write the failing tests** (`test_classify_*`):
  - `https://www.youtube.com/playlist?list=PL123` → `("playlist", mesma URL)`
  - `https://www.youtube.com/watch?v=abc123` e `https://youtu.be/abc123` e `https://www.youtube.com/shorts/abc123` → `kind == "video"`
  - `https://www.youtube.com/watch?v=abc123&list=PL123` → `kind == "video"` (Review Focus)
  - `@canal`, `canal`, `https://www.youtube.com/@canal/videos` → `kind == "channel"`, url igual a `normalize_channel_url`
  - `https://evil.com/playlist?list=PL1` e string vazia → `ValueError`
- [ ] **Step 2: Run** `uv run pytest tests/test_extractor.py -k classify -v` → FAIL (`classify_source` não existe).
- [ ] **Step 3: Implement `classify_source`** em `app/extractor.py`; reaproveitar a checagem de host de `normalize_channel_url` (extrair um helper privado para não duplicar).
- [ ] **Step 4: Run** `uv run pytest tests/test_extractor.py -v` → PASS (inclusive os testes antigos de `normalize_channel_url`).
- [ ] **Step 5: Commit** `feat: classify channel, playlist and video inputs`

### Task 2: Listar vídeos da fonte, com título

**Files:**
- Modify: `app/extractor.py`
- Test: `tests/test_extractor.py`

**Interfaces:**
- Consumes: `classify_source` (Task 1).
- Produces: `list_source_videos(url: str, kind: str) -> tuple[str, list[str]]` → `(source_title, video_ids)`. Lança `ChannelNotFoundError` se inacessível ou sem vídeos. Para `kind == "video"` devolve `(título do vídeo, [id])` sem chamar a listagem plana. `get_channel_video_ids` existente continua funcionando (pode virar um wrapper).

- [ ] **Step 1: Write the failing tests** (mock de `yt_dlp.YoutubeDL`, como os testes atuais):
  - `test_list_source_videos_playlist_returns_title_and_ids`: info `{"title": "Minha Lista", "entries": [{"id": "a"}, {"id": "b"}]}` → `("Minha Lista", ["a", "b"])`
  - `test_list_source_videos_playlist_skips_none_entries`: entries `[None, {"id": "a"}, None]` → ids `["a"]` (Review Focus)
  - `test_list_source_videos_channel_uses_uploader_as_title` (campos `channel`/`uploader`/`title`, nessa ordem)
  - `test_list_source_videos_video_kind_returns_single_id` (id extraído da URL `watch?v=`/`youtu.be/`/`shorts/`)
  - `test_list_source_videos_empty_raises_channel_not_found`
- [ ] **Step 2: Run** `-k list_source` → FAIL.
- [ ] **Step 3: Implement** reaproveitando a lógica de achatamento de `get_channel_video_ids`.
- [ ] **Step 4: Run** `uv run pytest tests/test_extractor.py -v` → PASS.
- [ ] **Step 5: Commit** `feat: list videos and title for channel, playlist and video`

### Task 3: Transcrição de um vídeo

**Files:**
- Modify: `app/extractor.py` (`_get_video_details_once`, `get_video_details`)
- Test: `tests/test_extractor.py`

**Interfaces:**
- Produces:
  - `pick_subtitle_track(info: dict) -> Optional[tuple[str, str]]` → `(language, json3_url)`. Idioma original = `info["language"]` ou a chave de `automatic_captions` terminada em `-orig` (sem o sufixo). Prefere `subtitles[lang]` (também `lang-XX` com mesmo prefixo); senão `automatic_captions["<lang>-orig"]`, senão `["<lang>"]`. Só entradas com `ext == "json3"`. Sem idioma ou sem faixa → `None`.
  - `json3_to_text(data: dict) -> str`: concatena `segs[].utf8` de `events`, normaliza espaços/quebras, sem timestamps.
  - `fetch_transcript(ydl, info: dict) -> tuple[Optional[str], Optional[str]]` → `(texto, idioma)`; qualquer exceção, resposta não-JSON ou texto vazio → `(None, None)`. Baixa com `ydl.urlopen(url)`.
  - `get_video_details(video_id, retries=1, backoff_seconds=2.0, include_transcript=False)`: com `True`, o dict ganha `transcript`, `transcript_language`, `transcript_status` (`"ok"` | `"unavailable"`). Com `False`, o dict é idêntico ao de hoje.

- [ ] **Step 1: Write the failing tests:**
  - `test_pick_subtitle_track_prefers_manual_over_automatic` (inglês; manual `en`, auto `en-orig` → devolve a manual)
  - `test_pick_subtitle_track_falls_back_to_automatic_orig`
  - `test_pick_subtitle_track_keeps_original_language_not_translation` (vídeo em `pt`, legenda `en` auto-traduzida existente → devolve `pt`)
  - `test_pick_subtitle_track_none_when_no_tracks`
  - `test_json3_to_text_joins_segments_without_timestamps` (eventos com `segs` e `\n`, resultado `"Hello world. Second line."`)
  - `test_fetch_transcript_returns_none_on_error_or_invalid_json` (Review Focus: `urlopen` lançando exceção; corpo `b"<html>"`)
  - `test_get_video_details_with_transcript_marks_ok` e `..._unavailable` (sem legenda → `transcript is None`, status `unavailable`, vídeo mantido)
  - `test_get_video_details_without_transcript_has_no_transcript_keys`
- [ ] **Step 2: Run** `-k "subtitle or json3 or transcript"` → FAIL.
- [ ] **Step 3: Implement** os quatro itens acima. A falha de transcrição não dispara o retry de `get_video_details` (é tratada dentro de `fetch_transcript`).
- [ ] **Step 4: Run** `uv run pytest tests/test_extractor.py -v` → PASS.
- [ ] **Step 5: Commit** `feat: extract original-language transcripts via yt-dlp subtitles`

### Task 4: Orquestração por tipo de fonte

**Files:**
- Modify: `app/extractor.py`, `app/jobs.py` (só os fakes/assinatura de `_extract_fn` quando necessário nesta task), `tests/test_jobs.py`, `tests/test_main.py` (atualizar fakes de extração)
- Test: `tests/test_extractor.py`

**Interfaces:**
- Consumes: `list_source_videos`, `get_video_details(..., include_transcript)`.
- Produces: `@dataclass ExtractionResult(source_title: str, videos: list[dict])` e `extract_source(url: str, kind: str, start_date: Optional[str], end_date: Optional[str], include_transcript: bool, on_progress: Optional[Callable[[int, int], None]] = None) -> ExtractionResult`. `extract_channel` é removido (migrar seus testes para `extract_source(kind="channel")`).

- [ ] **Step 1: Write the failing tests** (mockar `list_source_videos` e `get_video_details`):
  - Os testes atuais de `extract_channel` portados para `kind="channel"`: mantêm o `break` no primeiro vídeo antigo.
  - `test_extract_source_playlist_does_not_break_on_older_video`: ordem `[2024-03, 2023-01, 2024-02]`, início `2024-01-01` → resultado contém 2024-03 e 2024-02.
  - `test_extract_source_video_ignores_date_range`: vídeo de 2020 com período 2024 → retornado.
  - `test_extract_source_passes_include_transcript_through`.
  - `test_extract_source_returns_source_title`.
- [ ] **Step 2: Run** `uv run pytest tests/test_extractor.py -k extract_source -v` → FAIL.
- [ ] **Step 3: Implement `extract_source`**; atualizar os fakes de `_extract_fn` em `tests/test_jobs.py`/`tests/test_main.py` para a nova assinatura e retorno `ExtractionResult`; ajustar `JobStore._run_job` só o suficiente para chamar a nova função e guardar `result.videos` em `job.results` e `result.source_title` em `job.source_title` (campos novos de `JobRecord`: `kind`, `include_transcript`, `source_title`). `create_job(source_url, kind, start_date, end_date, include_transcript=False) -> str`.
- [ ] **Step 4: Run** `uv run pytest -v` → tudo PASS.
- [ ] **Step 5: Commit** `feat: extract_source with per-kind date filtering`

### Task 5: Módulo de exportação (JSON/CSV) com transcrição

**Files:**
- Create: `app/exports.py`
- Modify: `app/main.py` (passa a usar `exports`), `app/models.py`
- Test: `tests/test_exports.py`, `tests/test_models.py`, `tests/test_main.py`

**Interfaces:**
- Produces: `build_csv(rows: list[dict], include_transcript: bool) -> str` (colunas `id,title,description,upload_date,url` + `transcript_language,transcript_status,transcript` quando `include_transcript`; neutraliza `title`, `description` e `transcript` iniciados por `=`, `+`, `-`, `@`); `sanitize_csv_field(value: str) -> str` (movido de `main.py`).
- `VideoItem` ganha `transcript: Optional[str] = None`, `transcript_language: Optional[str] = None`, `transcript_status: Optional[str] = None`. `ExtractRequest` ganha `include_transcript: bool = False`. `JobStatusResponse` ganha `output_dir: Optional[str] = None` e `source_kind: Optional[str] = None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_build_csv_without_transcript_has_original_columns` (cabeçalho idêntico ao atual)
  - `test_build_csv_with_transcript_adds_columns`
  - `test_build_csv_neutralizes_formula_in_transcript` (`"=HYPERLINK(...)"` → começa com `'`) (Review Focus)
  - Modelos: `VideoItem` aceita item antigo sem os campos novos; `ExtractRequest` default `include_transcript is False`.
  - Teste de `/api/export/{id}?format=csv` existente continua passando.
- [ ] **Step 2: Run** `uv run pytest tests/test_exports.py -v` → FAIL.
- [ ] **Step 3: Implement** movendo a lógica de CSV de `main.py` para `exports.py` (sem duplicar); `main.py` decide `include_transcript` a partir do job.
- [ ] **Step 4: Run** `uv run pytest -v` → PASS.
- [ ] **Step 5: Commit** `refactor: move CSV export to exports module and support transcripts`

### Task 6: Gravar a pasta de saída

**Files:**
- Create: `app/output.py`
- Test: `tests/test_output.py`

**Interfaces:**
- Consumes: `build_csv` (Task 5).
- Produces:
  - `slugify(text: str, max_len: int = 60) -> str` — só `[a-z0-9-]`, remove acentos, nunca vazio (fallback `"sem-titulo"`).
  - `write_output_folder(root: Path, source_title: str, videos: list[dict], today: date) -> Path` — cria `root/<slug>_<YYYY-MM-DD>/` (sufixo `-2`, `-3` em colisão) com `index.md`, `videos.json`, `videos.csv` e `<upload_date YYYY-MM-DD>_<slug-do-título>_<id>.md` por vídeo (título, data, URL, idioma, descrição, transcrição ou aviso "sem transcrição disponível"). Retorna a pasta criada.
  - `get_outputs_root() -> Path` — `OUTPUTS_DIR` se definida, senão `outputs/` na raiz do projeto.

- [ ] **Step 1: Write the failing tests** (usar `tmp_path`):
  - `test_slugify_strips_accents_and_symbols`, `test_slugify_blocks_path_traversal` (`"../../etc/passwd"` → sem `/` nem `.`) , `test_slugify_empty_and_emoji_only_fallback`, `test_slugify_truncates`
  - `test_write_output_folder_creates_expected_files` (nomes, `index.md` linka cada `.md`, `videos.json` válido)
  - `test_write_output_folder_collision_adds_suffix`
  - `test_write_output_folder_same_title_two_videos_distinct_files` (mesma data e título, ids diferentes → 2 arquivos)
  - `test_write_output_folder_never_writes_outside_root` (título hostil; todos os caminhos resolvidos dentro da pasta)
  - `test_get_outputs_root_respects_env` (`monkeypatch.setenv`)
- [ ] **Step 2: Run** `uv run pytest tests/test_output.py -v` → FAIL.
- [ ] **Step 3: Implement** em `app/output.py`; formato exato do `.md` fica a critério do implementador, desde que contenha os campos acima.
- [ ] **Step 4: Run** `uv run pytest tests/test_output.py -v` → PASS.
- [ ] **Step 5: Commit** `feat: write organized output folder for transcripts`

### Task 7: Ligar tudo no job e na API

**Files:**
- Modify: `app/jobs.py`, `app/main.py`, `.gitignore`
- Test: `tests/test_jobs.py`, `tests/test_main.py`

**Interfaces:**
- Consumes: `classify_source`, `extract_source`, `write_output_folder`, `get_outputs_root`.
- Produces: `POST /api/extract` usa `classify_source` (422 em `ValueError`) e passa `kind` e `include_transcript` ao `create_job`; `JobRecord.output_dir: Optional[str]`; `GET /api/status/{id}` devolve `output_dir` e `source_kind`; `/api/results` devolve os campos de transcrição; export CSV usa `build_csv(rows, job.include_transcript)`.

- [ ] **Step 1: Write the failing tests** (com `job_store._extract_fn` fake):
  - `test_extract_playlist_url_is_accepted_and_kind_is_playlist`
  - `test_extract_with_transcript_writes_folder_and_exposes_output_dir` (`OUTPUTS_DIR` → `tmp_path`; status final tem `output_dir` existente)
  - `test_extract_without_transcript_creates_no_folder` (anti-objetivo)
  - `test_folder_write_failure_sets_error_but_keeps_results` (monkeypatch de `write_output_folder` lançando `OSError`: status `error` com mensagem, `/api/results`… ver nota abaixo)
  - `test_extract_rejects_non_youtube_playlist_host_422`
- [ ] **Step 2: Run** `uv run pytest tests/test_main.py tests/test_jobs.py -v` → FAIL.
- [ ] **Step 3: Implement** a escrita da pasta em `_run_job` via `asyncio.to_thread`, só quando `include_transcript`; `outputs/` no `.gitignore`. Nota: a spec pede "resultados em memória continuam acessíveis" mesmo com falha de gravação — como `/api/results` exige `status == "done"`, a falha de gravação deve manter `status="done"` e preencher `error_message` com o aviso (decisão do plano; o teste acima verifica `status == "done"`, `output_dir is None` e `error_message` não vazio).
- [ ] **Step 4: Run** `uv run pytest -v` → PASS.
- [ ] **Step 5: Commit** `feat: wire playlist, video and transcript options through job and API`

### Task 8: Frontend — funcionalidade

**Files:**
- Modify: `app/static/index.html`, `app/static/app.js`

**Interfaces:**
- Consumes: `include_transcript` na requisição; `output_dir`, `source_kind` no status; `transcript*` nos resultados.

- [ ] **Step 1: Implement** no HTML: rótulo "Canal, playlist ou vídeo (URL, @handle ou nome)"; checkbox `#include-transcript` "Incluir transcrição"; título/subtítulo atualizados; coluna "Transcrição" na tabela; elemento `#output-dir` para o caminho da pasta; aviso `#video-note` ("Para vídeo único, o período é ignorado").
- [ ] **Step 2: Implement** no JS: enviar `include_transcript`; ler `source_kind` do status e mostrar/ocultar o aviso e o fieldset de período conforme o tipo; coluna de transcrição com status ("Disponível"/"Sem transcrição") e prévia com "ver mais" (reaproveitar `buildDescriptionCell`, generalizando-o); mostrar `output_dir` ao concluir; mensagens de erro/aviso (`error_message` com job `done`) exibidas sem esconder os resultados. Usar `textContent` (nunca `innerHTML`) para todo texto vindo do YouTube.
- [ ] **Step 3: Verify manualmente** com a skill `run`: subir `uv run uvicorn app.main:app`, colar uma playlist curta com "Incluir transcrição" marcado; esperado: progresso, tabela com coluna de transcrição, caminho da pasta, e a pasta criada com os arquivos. Repetir com um vídeo único e com um `@canal` sem transcrição (nenhuma pasta nova, tabela sem a coluna preenchida).
- [ ] **Step 4: Commit** `feat: frontend support for playlists, videos and transcripts`

### Task 9: Frontend — redesign visual

**Files:**
- Modify: `app/static/style.css`, `app/static/index.html` (apenas classes/estrutura de apoio)

- [ ] **Step 1: Implement** com a skill `frontend-design:frontend-design`: variáveis CSS na raiz — fundo azul-acinzentado muito claro, cartão branco, bordas e textos secundários em cinza, azul para foco/links/estados ativos, vermelho `#cc0000` para o botão principal, destaque do título/ícone e barra de progresso; remover o bloco `prefers-color-scheme: dark`; `color-scheme: light`. Atualizar: cabeçalho, formulário como cartão, botões de período (ativo em azul), checkbox, tabela (cabeçalho cinza, linhas com hover azul claro), links de exportação, banner de erro (vermelho suave) e aviso. Responsivo até ~360 px; foco visível e contraste legível (texto ≥ 4.5:1).
- [ ] **Step 2: Verify visualmente** no navegador (skill `run`): estados vazio, progresso, resultados, erro, e largura de celular. Conferir que nenhuma funcionalidade da Task 8 foi quebrada.
- [ ] **Step 3: Commit** `style: light blue/gray theme with YouTube red accents`

### Task 10: Documentação

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Atualizar** o README: novas entradas aceitas, opção de transcrição (idioma original, sem timestamps, vídeos sem legenda), pasta `outputs/<fonte>_<data>/` e `OUTPUTS_DIR`, filtro de período por tipo, limitações (rate-limit, sem tradução, app local).
- [ ] **Step 2: Run** `uv run pytest -v` → tudo PASS (verificação final).
- [ ] **Step 3: Commit** `docs: document playlists, videos and transcripts`
