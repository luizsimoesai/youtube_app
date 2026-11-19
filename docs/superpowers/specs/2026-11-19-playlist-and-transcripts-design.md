# Playlists, vídeo único e transcrições — Design

Data: 2026-11-19 · Estende `2026-07-21-youtube-channel-scraper-webapp-design.md`

## Intenção

O usuário quer estudar o conteúdo de vídeos do YouTube. Hoje o app só lista metadados de canais. Passa a aceitar também **playlists** e **vídeos únicos**, e opcionalmente extrai a **transcrição**, gravando tudo numa pasta organizada no disco, pronta para abrir no editor ou em ferramentas de notas.

## Objetivos

- A mesma caixa de entrada aceita canal, playlist ou vídeo; o tipo é detectado pela URL.
- Filtro de período vale para canal e playlist.
- Transcrição opcional (checkbox, desligada por padrão), para vídeo único ou todos os vídeos da playlist/canal.
- Saída organizada em `outputs/<fonte>_<data>/`.
- Continua sem API do Google, sem chave e sem custo (só `yt-dlp`).

## Não objetivos

- Timestamps na transcrição (decidido: texto corrido).
- Tradução de legendas ou transcrição por áudio (Whisper etc.).
- Download de vídeo.
- Suporte a deploy remoto (a gravação em disco assume app local).
- Mexer nos arquivos antigos soltos em `outputs/`.

## Anti-objetivos

- Alterar o comportamento atual quando a transcrição está desligada (nenhuma pasta é criada, respostas e CSV iguais aos de hoje, salvo campos opcionais novos).
- Enfraquecer as proteções existentes: validação de host YouTube (SSRF) e neutralização de fórmulas no CSV, que passa a cobrir a transcrição.

## Abordagens consideradas

Saída dos arquivos:
- **A. Gravar em pasta do projeto (escolhida).** Combina com estudo (busca no editor); simples.
- B. Zip baixado pelo navegador. Mais portátil, mas exige descompactar.
- C. Ambos. Mais código; pode virar evolução futura.

Obtenção da transcrição:
- **Legendas do próprio `yt-dlp` (escolhida).** Mesma biblioteca, sem custo, reaproveita o `extract_info` que já é feito por vídeo.
- Biblioteca extra de transcrição: mais uma dependência, mesma fonte de dados.
- Whisper: custo e tempo altos, fora do escopo.

## Design

### Detecção do tipo de entrada
`normalize_channel_url` vira um classificador que retorna `(kind, url)` com `kind` em `channel | playlist | video`, mantendo a validação de host.
- Caminho `/playlist` com `list=` → playlist.
- `watch?v=`, `youtu.be/<id>`, `/shorts/<id>` → vídeo (se a URL tiver `v=` e `list=`, trata como vídeo; decisão minha, é o que o usuário colou).
- Qualquer outra coisa, `@handle` ou nome → canal, como hoje (anexa `/videos`).

### Listagem e filtro de período
- Canal: igual a hoje, incluindo o `break` no primeiro vídeo mais antigo que o início.
- Playlist: lista via `extract_flat`; **sem `break`** (ordem arbitrária), cada vídeo é filtrado individualmente com `continue`.
- Vídeo único: lista de um item; o filtro de período é ignorado (decisão minha).

### Transcrição
No `extract_info` de cada vídeo (já executado para pegar os detalhes), quando `include_transcript` está ligado:
1. Descobrir o idioma original: campo `language` do vídeo ou chave de `automatic_captions` terminada em `-orig`.
2. Escolher a legenda **manual** nesse idioma; se não houver, a **automática** no mesmo idioma. Nunca traduzir; inglês permanece inglês.
3. Baixar o formato `json3` pela própria sessão do `yt-dlp` e converter em texto corrido (junta eventos, remove quebras e duplicações, sem timestamps).
4. Sem legenda → `transcript_status = "unavailable"`; o vídeo continua no resultado.

Cada item ganha `transcript` (texto ou nulo), `transcript_status` (`ok` | `unavailable`) e `transcript_language`.

### Pasta de saída
Gravada pelo worker ao final do job, só quando a transcrição está ligada:
```
outputs/<nome-da-fonte>_<YYYY-MM-DD>/
  index.md            lista dos vídeos com links para os arquivos
  videos.json
  videos.csv
  2026-03-14_titulo-do-video_<id>.md   título, data, URL, idioma, descrição, transcrição
```
- Nome da fonte = título do canal/playlist/vídeo, higienizado (`[a-z0-9-]`, tamanho limitado). Nomes de arquivo higienizados do mesmo jeito (sem `/`, `..`, nada vindo cru do YouTube).
- Colisão de pasta → sufixo `-2`, `-3`.
- Raiz configurável pela variável de ambiente `OUTPUTS_DIR` (padrão: `outputs/` do projeto). `outputs/` entra no `.gitignore`.
- O status do job devolve `output_dir` e a tela mostra o caminho.

### API e modelos
- `ExtractRequest`: mantém `channel` (compatibilidade) e ganha `include_transcript: bool = False`.
- `VideoItem`: campos opcionais novos acima. O CSV só inclui a coluna `transcript` quando ligada; o neutralizador de fórmulas passa a cobri-la.
- `JobStatusResponse`: ganha `output_dir` opcional e `source_kind`.

### Interface
- Rótulo do campo vira "Canal, playlist ou vídeo (URL, @handle ou nome)".
- Checkbox "Incluir transcrição".
- A tabela ganha coluna de transcrição (status + prévia); mostra o caminho da pasta no fim.
- A seção de período fica visível para canal/playlist; para vídeo único o filtro é ignorado e a tela avisa.

### Erros
- Playlist privada, inexistente ou vazia → erro claro, como o `ChannelNotFoundError` de hoje.
- Falha de transcrição de um vídeo não derruba o job: esse vídeo fica `unavailable`.
- Falha ao gravar arquivos → job termina em erro com mensagem, mas os resultados em memória continuam acessíveis.

## Restrições

- O limite de um job por vez continua (fila FIFO), por causa do rate-limit do YouTube. Cada vídeo ganha uma requisição extra com transcrição.
- Resultados em memória expiram em 1 h; a pasta no disco não expira.

## Testes (TDD, `yt_dlp` simulado)

Classificação de URL (canal, playlist, vídeo, host inválido), filtro de período em playlist sem `break`, escolha de legenda (manual > automática, idioma original, sem legenda), conversão json3 → texto, higienização de nomes, estrutura da pasta e colisões, CSV com transcrição e fórmulas neutralizadas, e o comportamento inalterado com transcrição desligada.

## Fica para quem constrói

Detalhes do formato do `.md` e do `index.md`, limite de tamanho dos nomes, pequena pausa entre requisições de legenda, e como a tela exibe prévias longas.
