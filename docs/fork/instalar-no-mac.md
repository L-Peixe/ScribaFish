# Instalar e testar o ScribaFish no Mac

> **Semântica: GUIA (estado).** O passo a passo para instalar o fork num Mac com chip Apple e conferir se o motor
> novo funciona lá. Escrito em 01/12/2026 para o primeiro teste, o da Giovana (MacBook M1, 8 GB). Quem ajuda com uma
> IA pode entregar este arquivo inteiro a ela.

## O que é

O **ScribaFish** é um fork do [ScribaDev](https://github.com/allanrmartins/ScribaDev), do Allan Martins. Ele grava as
calls (Meet, Teams, Zoom), transcreve no próprio computador e escreve a nota da reunião. O fork troca o **motor**:

- cada palavra vai para a voz de quem falou (o original dava blocos de minutos a uma voz só);
- separa também duas pessoas no **mesmo microfone**;
- a aba **Clientes**: o vocabulário de cada cliente vai ao Whisper só nas calls daquele cliente;
- uma defesa contra o Whisper repetir a mesma frase em laço.

Tudo isso é o "motor novo", ligado de fábrica. No Mac ele roda no **MLX**, a GPU do chip Apple. Ele foi escrito e
testado no Windows, com o MLX simulado: **este teste é a primeira vez que ele roda num Mac de verdade.**

## Antes de começar

| Precisa | Por quê |
|---|---|
| Mac com chip Apple (M1 ou mais novo) | o MLX só existe no chip Apple |
| macOS 14.2 ou mais novo | a gravação do som da call (o outro lado) usa uma API do 14.2 |
| ~8 GB livres em disco | Whisper (~1,6 GB), separação de vozes (torch + pyannote, ~3 GB) e as gravações |
| [Homebrew](https://brew.sh) | instala Python, ffmpeg e git |
| Conta grátis no [Hugging Face](https://huggingface.co) | os modelos de separação de vozes pedem um token |
| [Claude Code](https://docs.claude.com/claude-code) com login | o resumo da reunião é feito pelo `claude` (pode trocar por Ollama, local, nas Configurações) |

## Passo a passo

### 1. Ferramentas

```bash
brew install python@3.12 ffmpeg git
```

### 2. Baixar o fork e instalar

```bash
git clone https://github.com/L-Peixe/ScribaFish.git ~/ScribaFish
cd ~/ScribaFish
./setup.sh
```

O `setup.sh` cria o ambiente em `~/Library/Application Support/ScribaDev/venv`, instala, cria o app
**"ScribaDev Dev"** e termina rodando `scribadev doctor`. Ele **não** mexe em nada fora dessas pastas.

### 3. Token do Hugging Face (separação de vozes)

1. Em [hf.co/settings/tokens](https://huggingface.co/settings/tokens): **Create new token**, tipo **Read**. Copie o `hf_…`.
2. Abra cada página abaixo, logada, e clique em **Agree and access repository** (são três; sem as três a separação de vozes falha):
   - [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) (é o modelo do motor novo)
   - [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1)
   - [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0)

### 4. Abrir o app e o assistente de primeiro uso

```bash
open -a "ScribaDev Dev"
```

Abra **sempre pelo "ScribaDev Dev"** (Launchpad ou Spotlight), nunca por `scribadev-tray` no terminal: só pelo `.app` o
macOS deixa gravar o som do sistema. O assistente mede a máquina e sugere a configuração. No Mac M1 ele escolhe o
`large-v3-turbo` no MLX. Na página de **vozes**, diga **sim** e cole o token. O app baixa o torch e o pyannote (~3 GB).

### 5. Permissões do macOS

Em **Ajustes do Sistema → Privacidade e Segurança**, para o **ScribaDev Dev**:

| Permissão | Sem ela |
|---|---|
| **Microfone** (o pedido aparece na 1ª gravação) | não grava a sua voz |
| **Gravação de Tela e Áudio do Sistema** | o lado de lá da call sai **mudo**: o arquivo existe, mas cheio de zeros |
| **Acessibilidade** | não detecta call no navegador (Meet) nem pega o nome da reunião |

Depois de dar a permissão, feche e abra o app de novo.

### 6. Conferir

```bash
scribadev doctor
```

Tem que aparecer, entre as linhas:

- `Motor novo` → **voz por palavra, clientes e vozes no microfone (mlx)**. Se disser `faster-whisper`, o MLX não
  carregou: funciona, mas na CPU, bem mais lento.
- `GPU (Metal/MLX)` → **transcrição local acelerada no Apple Silicon**
- a separação de vozes **OK**, em **GPU Metal (MPS)**

## O teste

1. **Uma call curta de verdade** (10 a 15 min, no Meet, com pelo menos duas pessoas do outro lado). No fim, a
   janela pergunta quantas pessoas falaram do outro lado, quantas estavam no seu microfone e os clientes da call.
2. **A nota:** cada fala tem o nome (ou "Participante N") certo? A fala de duas pessoas diferentes saiu separada?
3. **Clientes:** Configurações → **Clientes** → "Ler pasta de trabalho…" (ou cadastre um à mão) e marque-o na próxima call.
4. **Duas pessoas no mesmo microfone** (se der): marque 2 em "pessoas no seu microfone".

### O que mandar para o Lucas

Do `process.log` da pasta da reunião (em `~/Library/Application Support/ScribaDev/gravacoes/<ano>/<mês>/<dia>/<hora>/`),
**só estas linhas**, sem o texto da conversa:

- `motor novo: voz por palavra`
- `modelo large-v3-turbo em metal` (ou em `cpu`, se o MLX caiu)
- `diarização em GPU Metal (MPS)` (ou `CPU`)
- qualquer linha com `AVISO` ou `erro`

E mais três números: **a duração da call**, **quanto tempo levou do fim da call até a nota sair** e **o pico de
memória**. O pico se mede assim, reprocessando a mesma reunião, com o app fechado:

```bash
/usr/bin/time -l scribadev process "<pasta da reunião>"
```

No fim, `maximum resident set size` é o pico (em bytes). O esperado é perto de 2 GB: o app solta o Whisper antes de
carregar a separação de vozes, e as vozes rodam em pedaços de 3 minutos.

**Não mande** áudio, transcrição nem a nota: são conteúdo de reunião.

## Mac com 8 GB: se ficar pesado

Nada do motor novo sobe o pico de memória. Se a máquina engasgar ou o processamento demorar demais, mexa nestas
opções, nesta ordem. Elas ficam em **Configurações** e se desfazem do mesmo jeito.

| Onde | O quê | Efeito |
|---|---|---|
| Gravação → Diarização | "Separar vozes só na tomada" **ligado** (padrão) | na bateria a nota sai na hora; as vozes, quando ligar na tomada |
| Gravação → Diarização | "Diarizar em blocos de (min)" **3 → 2** | menos memória na separação de vozes, um pouco menos precisa |
| Transcrição → Modelo | `large-v3-turbo` → `medium` → `small` | menos memória e mais rápido; erra mais palavras |
| Fim da call | "pessoas no seu microfone" = **1** quando só você fala nele | pula a segunda separação de vozes |

## Atualizar

Quando sair coisa nova no ScribaFish, o app avisa ("N mudanças novas no ScribaFish") e o botão **Atualizar** baixa
(é um `git pull`). Pelo terminal:

```bash
cd ~/ScribaFish && git pull
```

O app **não** puxa nada do ScribaDev do Allan.

## Desfazer

- **Só o motor novo:** Configurações → Transcrição → **Vozes e clientes** = **Clássico** (volta ao jeito do ScribaDev).
- **Tudo:** apague `~/ScribaFish` e `~/Library/Application Support/ScribaDev` (essa pasta tem as gravações e as notas:
  copie antes o que quiser guardar).

## Limites conhecidos (01/12/2026)

- O **motor da Apple** (Transcrição → Motor = Apple, macOS 26+) e a **nuvem** não dão a hora das palavras: com eles o
  motor novo desliga sozinho e a aba Clientes some.
- O motor novo no MLX foi testado só com o MLX simulado. Se der erro, o app cai sozinho no Whisper da CPU (mais
  lento) e segue com o motor novo; o `process.log` diz `usando CPU`.
- O cadastro da própria voz ("Eu") ainda é por comando, não pela tela: `scribadev cadastrar-eu <pasta de uma call em
  que só você falou no seu microfone>`.
