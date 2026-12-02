# Assistente de Investimentos — Binance

Assistente em Python, construído com **LangChain** e **LangGraph**, que responde perguntas sobre
investimentos na Binance combinando:

- **RAG** sobre documentos (Markdown, TXT e PDF) com citação da fonte em cada resposta;
- um **servidor MCP** próprio que expõe dados de mercado ao vivo da API pública da Binance e o
  status da base indexada;
- um **grafo de estados** que decide entre responder pela base documental, consultar o MCP,
  combinar os dois, pedir esclarecimento ou recusar;
- **vários provedores de LLM**: Anthropic (Claude), OpenAI (ChatGPT), Google (Gemini) e DeepSeek,
  escolhidos por configuração.

O assistente **não executa operações**: todas as ferramentas são somente leitura, toda resposta
termina com aviso de que o conteúdo é informativo (não é recomendação financeira personalizada)
e de que criptoativos envolvem risco de perda. Quando a base e as ferramentas não bastam, ele diz
isso em vez de inventar dados.

## Início rápido

Você precisa do **Python 3.12** (ou 3.11/3.13) instalado. Os comandos abaixo são para o PowerShell do
Windows, rodados na pasta do projeto.

**1. Crie o ambiente e instale** (só na primeira vez):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

**2. Configure a chave do LLM** (opcional):

```powershell
Copy-Item .env.example .env
```

Abra o `.env` e preencha `LLM_PROVIDER` (ex.: `anthropic`) e `LLM_API_KEY` (a sua chave). Sem chave,
o assistente funciona do mesmo jeito em modo offline, com respostas mais simples.

**3. Abra a aplicação:**

```powershell
investment-assistant-binance-web
```

O navegador abre em http://127.0.0.1:8501. Na primeira vez, vá em **Documentos** e clique em
**🔄 Reindexar agora** (baixa o modelo de embeddings, ~220 MB). Depois é só usar o **Chat**.

**Nas próximas vezes**, basta ativar o ambiente e abrir a aplicação:

```powershell
.venv\Scripts\Activate.ps1
investment-assistant-binance-web
```

Para encerrar, pressione `Ctrl+C` no terminal. Prefere o terminal ao navegador? Use
`investment-assistant-binance` (veja a §2 para todas as opções e para os comandos no Linux/macOS).

> Se o PowerShell bloquear o `Activate.ps1`, rode uma vez:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

---

## 1. Estrutura do projeto

```
.
├── pyproject.toml / requirements.txt / .env.example
├── data/
│   ├── docs/                      # documentos da base (coloque os seus aqui)
│   └── index/                     # índice FAISS + manifest.json (gerado)
├── src/investment_assistant_binance/
│   ├── config.py                  # configurações via variáveis de ambiente / .env
│   ├── cli.py                     # chat interativo, pergunta única, --demo, --mermaid
│   ├── mcp_client.py              # conecta o grafo ao servidor MCP (langchain-mcp-adapters)
│   ├── rag/
│   │   ├── ingest.py              # carga → chunking → embeddings → FAISS + manifesto
│   │   ├── embeddings.py          # FastEmbed multilíngue (local, sem chave)
│   │   ├── faiss_io.py            # persistência do índice (compatível com caminhos acentuados)
│   │   └── retriever.py           # busca com similaridade de cosseno e rótulos de citação
│   ├── mcp_server/
│   │   ├── binance_client.py      # cliente HTTP só-GET para a API da Binance (pública + HMAC)
│   │   └── server.py              # servidor MCP (FastMCP) com as ferramentas
│   ├── graph/
│   │   ├── state.py               # estado do LangGraph
│   │   ├── builder.py             # nós, arestas e montagem do grafo
│   │   ├── prompts.py             # prompts e textos fixos (aviso legal etc.)
│   │   ├── llm.py                 # fábrica de modelos: Claude, ChatGPT, Gemini, DeepSeek
│   │   └── heuristics.py          # guardrail, roteador e redação offline
│   └── web/
│       ├── app.py                 # interface Streamlit: chat + navegação
│       ├── market.py              # página Mercado (dados públicos ao vivo)
│       ├── account.py             # página Conta (dados autenticados, somente leitura)
│       ├── theme.py               # tokens de design, CSS e helpers visuais
│       ├── documents.py           # upload, remoção e status dos arquivos em relação ao índice
│       └── runner.py              # mantém o servidor MCP e o grafo vivos entre as perguntas
├── .streamlit/config.toml          # tema visual da interface (cores, raio, tipografia)
├── tests/                         # 89 testes (pytest), sem rede e sem LLM
└── docs/exemplo-execucao-offline.txt
```

## 2. Como rodar a aplicação

**Pré-requisitos:** Python 3.11, 3.12 ou 3.13 (testado em 3.12 no Windows), acesso à internet (API
pública da Binance e download do modelo de embeddings) e, opcionalmente, uma chave de API de um dos
provedores de LLM. Sem chave, tudo funciona em **modo offline** (ver §10).

### Passo 1 — Criar e ativar o ambiente virtual

Na pasta do projeto:

```powershell
# Windows (PowerShell)
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
```

```bash
# Linux / macOS
python3.12 -m venv .venv
source .venv/bin/activate
```

> No PowerShell, se a ativação for bloqueada, rode uma vez
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. Com o [uv](https://docs.astral.sh/uv/),
> o equivalente é `uv venv -p 3.12 .venv`.

### Passo 2 — Instalar as dependências

```bash
pip install -e ".[dev]"          # ou: uv pip install -e ".[dev]"
```

O `.[dev]` instala o pytest e os conectores de todos os provedores. Para instalar só o necessário:
`pip install -e .` (Claude) e, para outro provedor, `".[openai]"`, `".[google]"`, `".[deepseek]"` ou
`".[all-providers]"`.

### Passo 3 — Configurar o `.env`

```powershell
Copy-Item .env.example .env      # Windows
```

```bash
cp .env.example .env             # Linux / macOS
```

Edite o `.env` e preencha as três variáveis do LLM (as demais já têm padrões razoáveis):

```ini
LLM_PROVIDER=anthropic        # anthropic | openai | google | deepseek
LLM_MODEL=                    # vazio = modelo padrão do provedor (tabela da §3)
LLM_API_KEY=sua-chave-aqui    # chave do provedor escolhido acima
```

Deixe `LLM_API_KEY` vazia para rodar em modo offline, sem custo.

### Passo 4 — Indexar os documentos (RAG)

```bash
investment-assistant-binance-ingest
# equivalente: python -m investment_assistant_binance.rag.ingest
```

Lê os arquivos de `data/docs/` e grava o índice FAISS em `data/index/`. Na primeira vez, baixa o modelo
de embeddings (~220 MB). Rode de novo sempre que adicionar ou alterar documentos.

### Passo 5 — Conversar com o assistente

O servidor MCP da Binance é iniciado automaticamente (subprocesso stdio); não é preciso subi-lo à parte.

```bash
investment-assistant-binance                              # chat interativo (digite "sair" para encerrar)
investment-assistant-binance "O que é staking?"           # pergunta única
investment-assistant-binance "Preço do BTC agora?" --trace   # mostra rota, documentos e ferramentas usadas
investment-assistant-binance --demo --trace               # roteiro de demonstração completo
investment-assistant-binance --offline "O que é APY?"     # força o modo sem LLM, mesmo com chave
investment-assistant-binance --provider openai --model gpt-5-mini   # troca provedor/modelo sem editar o .env
```

A primeira linha da saída mostra o modo em uso, por exemplo
`modo: LLM Anthropic Claude (claude-opus-5-5)` ou `modo: offline (sem LLM)`.

### Passo 5 (alternativa) — Interface web

```bash
investment-assistant-binance-web
```

Abre http://127.0.0.1:8501 no navegador (o `.[dev]` já instala o Streamlit; com a instalação mínima,
use `pip install -e ".[web]"`). A interface tem quatro páginas, com tema claro próprio
(`.streamlit/config.toml`):

- **Chat** — mesma conversa do CLI, com memória entre perguntas. Cada resposta tem um painel
  "Como cheguei nesta resposta" com a rota, os trechos da base e as ferramentas MCP usadas. Na barra
  lateral: modo em uso (LLM ou offline, com opção de forçar o offline), status do índice, status da
  chave da conta e "Nova conversa".
- **Mercado** — dados públicos ao vivo: preço, variação 24h, máxima/mínima/volume, gráfico de
  histórico por intervalo, livro de ofertas com spread e regras do par. Sem chave de API; as consultas
  ficam em cache de 15 a 30 s para respeitar os limites da Binance.
- **Conta** — dados autenticados da sua conta (só com `BINANCE_API_KEY`/`BINANCE_API_SECRET`):
  saldos com valor estimado em USDT, ordens abertas, histórico de ordens e de trades. Tudo em modo
  **somente leitura**: antes de qualquer consulta o cliente confere em
  `/sapi/v1/account/apiRestrictions` que a chave não pode negociar nem sacar. Sem chave, a página
  mostra o passo a passo de criação — nenhum segredo é pedido ou exibido na tela.
- **Documentos** — envio de arquivos `.md`, `.txt` e `.pdf` para `data/docs/` (com reindexação
  automática ao final), remoção de arquivos, botão **Reindexar agora** e uma tabela com o status de
  cada arquivo: indexado, alterado desde a indexação, ainda não indexado, ignorado (com o motivo, por
  exemplo PDF sem texto) ou removido. O chat passa a usar o índice novo logo em seguida, sem reiniciar.

Por segurança, a interface só aceita conexões da própria máquina (`127.0.0.1`), já que permite enviar e
apagar arquivos, e a telemetria do Streamlit fica desligada. Uploads são limitados a 50 MB, só o nome
do arquivo é aproveitado (nada de caminhos como `../`), arquivos com o mesmo nome só são substituídos
se você marcar a opção, e textos em Windows-1252 são convertidos para UTF-8. Para outra porta:
`investment-assistant-binance-web --server.port 8600`.

### Passo 6 — Rodar os testes (opcional)

```bash
pytest -q
```

Os testes não usam rede nem LLM. O teste de ponta a ponta do RAG é pulado se o índice ainda não foi
gerado (Passo 4).

## 3. Configuração e segredos

Toda configuração vem de variáveis de ambiente (ou de `.env`, que está no `.gitignore`). Nenhuma
chave fica no código.

| Variável | Para quê |
|---|---|
| `LLM_PROVIDER` | `anthropic` (padrão), `openai`, `google` ou `deepseek`. Aceita também `claude`, `chatgpt` e `gemini`. |
| `LLM_MODEL` | Modelo do provedor; vazio usa o padrão da tabela abaixo. |
| `LLM_API_KEY` | Chave de API do provedor escolhido em `LLM_PROVIDER`. Sem ela, o assistente roda em **modo offline** (ver §8). |
| `ASSISTANT_MODE` | `auto` (padrão: usa o LLM se `LLM_API_KEY` estiver preenchida), `llm` ou `offline`. |
| `BINANCE_BASE_URL` | `https://api.binance.com` (ou `https://data-api.binance.vision` se houver bloqueio regional, só para dados públicos). |
| `ENABLE_ACCOUNT_TOOLS` | `true` libera no servidor MCP as ferramentas da conta (saldos, ordens abertas, histórico). |
| `BINANCE_API_KEY`, `BINANCE_API_SECRET` | Chave HMAC da Binance para os endpoints da conta. Use apenas **Enable Reading** (ver §6). |
| `BINANCE_RECV_WINDOW` | Janela de validade da assinatura em ms (padrão 5000, máximo 60000). |
| `BINANCE_ACCOUNT_BASE_URL` | Base dos endpoints **assinados** (padrão `https://api.binance.com`; `data-api.binance.vision` não assina). |
| `RELEVANCE_THRESHOLD`, `RETRIEVAL_K`, `CHUNK_SIZE`, `CHUNK_OVERLAP` | Ajustes do RAG. |

### Provedores de LLM

Todos os provedores usam a mesma interface do LangChain (`BaseChatModel`), então o grafo, os
prompts, as ferramentas MCP e o RAG são os mesmos; só muda a classe criada em
[llm.py](src/investment_assistant_binance/graph/llm.py).

| `LLM_PROVIDER` | Classe | Pacote | Modelo padrão | Saída estruturada do roteador |
|---|---|---|---|---|
| `anthropic` | `ChatAnthropic` | `langchain-anthropic` | `claude-opus-5-5` | JSON Schema |
| `openai` | `ChatOpenAI` | `langchain-openai` | `gpt-5-mini` | JSON Schema |
| `google` | `ChatGoogleGenerativeAI` | `langchain-google-genai` | `gemini-2.5-flash` | JSON Schema |
| `deepseek` | `ChatDeepSeek` | `langchain-deepseek` | `deepseek-chat` | chamada de função (a API não aceita JSON Schema estrito) |

Os modelos padrão de OpenAI, Gemini e DeepSeek são apenas pontos de partida e podem ser aposentados
pelos provedores; confira a lista atual de cada um e ajuste `LLM_MODEL`. Para trocar de provedor
sem editar o `.env`, use as flags do CLI:

```bash
investment-assistant-binance --provider chatgpt "Qual o preço do BTC agora?"
investment-assistant-binance --provider gemini --model gemini-2.5-pro --demo
investment-assistant-binance --provider deepseek
```

A configuração é genérica: a mesma `LLM_API_KEY` é passada explicitamente ao conector do provedor
escolhido, e as variáveis nativas dos SDKs (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY` etc.) não são lidas.
No Claude, o esforço de raciocínio é fixo no código (`low` no roteador/agente e `medium` na redação) e o
fallback no servidor em caso de recusa fica ativo nos modelos compatíveis; nos demais provedores esses
ajustes não se aplicam.

As chaves de LLM nunca são repassadas ao subprocesso do servidor MCP. No DeepSeek, a saída é limitada
a 8.000 tokens. Use um modelo que suporte chamada de ferramentas: com o `deepseek-reasoner`, por
exemplo, o agente das ferramentas pode falhar. Nesse caso, o nó volta para o plano heurístico e
registra uma nota no trace.

## 4. Outros comandos

O passo a passo para rodar o assistente está na §2. Comandos adicionais:

```bash
investment-assistant-binance --mermaid                    # imprime o grafo em Mermaid

# servidor MCP isolado (para Claude Desktop, Claude Code, Inspector etc.)
python -m investment_assistant_binance.mcp_server.server                                   # stdio
python -m investment_assistant_binance.mcp_server.server --transport streamable-http --port 8765
```

Para registrar o servidor no Claude Code: `claude mcp add binance -- <caminho>/.venv/Scripts/python.exe -m investment_assistant_binance.mcp_server.server`.

---

## 5. Grafo LangGraph

```mermaid
graph TD;
  START([início]) --> start_turn
  start_turn -. pedido de executar ordem .-> trade_blocked
  start_turn -.-> router
  router -. rag / hybrid .-> retrieve
  router -. live .-> live_agent
  router -. clarify .-> clarify
  router -. out_of_scope .-> out_of_scope
  router -. trade_request .-> trade_blocked
  retrieve -. hybrid .-> live_agent
  retrieve -. trechos relevantes .-> generate
  retrieve -. nada relevante .-> insufficient
  live_agent -. pediu ferramentas .-> call_tools
  call_tools --> live_agent
  live_agent -. dados coletados .-> generate
  generate --> finalize
  clarify --> finalize
  insufficient --> finalize
  out_of_scope --> finalize
  trade_blocked --> finalize
  finalize --> END([fim])
```

### Nós

| Nó | O que faz |
|---|---|
| `start_turn` | Zera o rascunho do turno, grava a pergunta no histórico e aplica o **guardrail determinístico**: pedidos como "compre 0,01 BTC para mim" vão direto para `trade_blocked`, sem passar pelo LLM. Se o turno anterior foi um pedido de esclarecimento, junta a pergunta pendente com a resposta do usuário. |
| `router` | O LLM configurado, com saída estruturada (`RouteDecision`) classifica a pergunta em `rag`, `live`, `hybrid`, `clarify`, `out_of_scope` ou `trade_request`, extrai os pares (ex.: `BTCUSDT`) e reescreve a pergunta para a busca. Considera o histórico da conversa. |
| `retrieve` | Busca semântica no FAISS (k=4) e mantém só os trechos com similaridade ≥ `RELEVANCE_THRESHOLD`, rotulados `[D1]`, `[D2]`… |
| `live_agent` | O LLM com as ferramentas MCP (`tool_choice=auto`) decide o que consultar; pode fazer chamadas em paralelo e corrigir um símbolo inválido. Limite de 3 rodadas. |
| `call_tools` | Executa as chamadas no servidor MCP em paralelo e normaliza os resultados (`[L1]`, `[L2]`…) com fonte (endpoint) e horário (`retrieved_at`). |
| `generate` | O LLM redige a resposta usando **apenas** os trechos e dados fornecidos, citando `[D#]`/`[L#]` e separando "Da base de documentos" de "Dados ao vivo". Recusas do modelo e falhas da API são tratadas. |
| `clarify` | Devolve a pergunta de esclarecimento (ex.: "De qual ativo você quer a cotação?"). |
| `insufficient` | Pergunta conceitual sem trecho relevante na base: avisa que não há base suficiente, em vez de inventar. |
| `out_of_scope` / `trade_blocked` | Respostas fixas: fora do tema Investimentos — Binance / não executa operações. |
| `finalize` | Acrescenta a seção **Fontes** (só as citadas, com arquivo › seção › página ou endpoint + horário) e o **aviso obrigatório**, e grava a resposta no histórico. |

O histórico fica em um `InMemorySaver` (checkpointer) por `thread_id`, o que permite o fluxo de
esclarecimento em dois turnos e perguntas de acompanhamento ("e o ether?").

## 6. Servidor MCP

Implementado com `FastMCP` (SDK oficial `mcp`), em `src/investment_assistant_binance/mcp_server/server.py`.
Todas as ferramentas são anotadas como `readOnlyHint=True` e usam apenas `GET`.

| Ferramenta | Endpoint | Retorno |
|---|---|---|
| `get_price(symbol)` | `/api/v3/ticker/price` | preço atual |
| `get_24h_ticker(symbol)` | `/api/v3/ticker/24hr` | último preço, variação %, máx./mín., volume, nº de negócios |
| `get_price_history(symbol, interval, limit)` | `/api/v3/klines` | candles OHLCV + resumo do período |
| `get_order_book(symbol, depth)` | `/api/v3/depth` | melhor compra/venda, spread |
| `get_symbol_info(symbol)` | `/api/v3/exchangeInfo` | status do par, tipos de ordem, valor mínimo |
| `get_index_status()` | manifesto local | documentos indexados, chunks, modelo de embeddings, data |
| `get_account_overview()` *(opt-in)* | `/api/v3/account` (assinado) | tipo de conta, permissões e saldos não nulos |
| `get_account_balances()` *(opt-in)* | `/api/v3/account` (assinado) | saldos não nulos |
| `get_open_orders(symbol)` *(opt-in)* | `/api/v3/openOrders` (assinado) | ordens abertas (todas ou de um par) |
| `get_trade_history(symbol, limit)` *(opt-in)* | `/api/v3/myTrades` (assinado) | execuções de um par |
| `get_order_history(symbol, limit)` *(opt-in)* | `/api/v3/allOrders` (assinado) | histórico de ordens de um par |

Todo resultado traz `source` (endpoint consultado) e `retrieved_at` (UTC), usados nas citações.

**Credenciais (HMAC).** Dados de mercado não precisam de chave. As cinco ferramentas da conta só
são registradas com `ENABLE_ACCOUNT_TOOLS=true`, e exigem `BINANCE_API_KEY`/`BINANCE_API_SECRET`.
O cliente assina cada requisição com **HMAC-SHA256** do query string (parâmetros `timestamp` e
`signature`, header `X-MBX-APIKEY`), sincronizando o relógio com `/api/v3/time` e ressincronizando
em caso de erro `-1021`. Antes de qualquer consulta, ele verifica em
`/sapi/v1/account/apiRestrictions` que a chave **não** tem permissão de negociação, margem, futuros,
transferência ou saque; se tiver, recusa. O cliente MCP não repassa `LLM_API_KEY` (nem as variáveis
nativas dos SDKs de LLM) ao subprocesso do servidor.

> **Boas práticas da chave:** crie a chave com apenas *Enable Reading*, sem saque nem transferência,
> restrinja ao seu IP, guarde o secret só no `.env` (ignorado pelo git) e apague a chave quando não
> precisar mais.

## 7. Pipeline de RAG

1. **Ingestão** (`rag/ingest.py`): lê `.md`, `.txt` e `.pdf` de `DOCS_DIR`. Markdown é dividido
   primeiro pelos títulos (`#`, `##`, `###`) para cada trecho guardar sua seção; PDFs guardam o
   número da página.
2. **Chunking**: `RecursiveCharacterTextSplitter` (900 caracteres, sobreposição de 150).
   Metadados: `source`, `title`, `section`, `page`, `chunk_id`.
3. **Embeddings**: FastEmbed com `paraphrase-multilingual-MiniLM-L12-v2` (multilíngue, roda
   localmente na CPU, sem chave).
4. **Vetorização**: FAISS com vetores normalizados (`IndexFlatL2`), gravado em `data/index/`
   junto com `manifest.json` (hash, tamanho e nº de chunks por arquivo — lido por `get_index_status`).
5. **Recuperação**: top-k por similaridade; a distância L2² é convertida em similaridade de
   cosseno (`1 − d/2`) e filtrada pelo limiar (0,35 por padrão). Nos documentos de exemplo,
   perguntas do tema ficam entre 0,39 e 0,64 e perguntas fora do tema entre 0,07 e 0,17.
6. **Citação**: cada trecho vira `[D#]` com rótulo `arquivo › seção (p. N)`; a seção **Fontes**
   lista só o que foi efetivamente citado.

Para usar seus documentos: coloque-os em `data/docs/` e rode a ingestão de novo. Os cinco arquivos
que vêm no projeto são **material de exemplo** e não fonte oficial da Binance.

---

## 8. Exemplo de execução

Saída real de `investment-assistant-binance --demo --trace` (arquivo completo em
[docs/exemplo-execucao-offline.txt](docs/exemplo-execucao-offline.txt)). Esta execução foi feita
**sem chave de LLM**, ou seja, em modo offline: roteador por palavras-chave e resposta
extrativa. Os dados de mercado são reais (API pública da Binance) e passam pelo servidor MCP. Com a
chave do provedor configurado, o mesmo grafo usa o LLM (Claude, ChatGPT, Gemini ou DeepSeek) no
roteamento, na escolha das ferramentas e na redação.

**Pergunta respondida pela base, com citação:**

```
Usuário: Quais são as taxas de negociação no mercado spot da Binance e como funciona o desconto com BNB?

┌─ trace ─ modo=offline  rota=rag
│ [D1] doc  sim=0.64  02-taxas-binance.md › Taxas na Binance — conceitos e referência › Taxa de referência no mercado Spot
│ [D3] doc  sim=0.62  02-taxas-binance.md › Taxas na Binance — conceitos e referência › Níveis VIP
└─
Assistente: Da base de documentos
- Pagar as taxas com o token BNB costuma conceder um desconto (historicamente de 25%). Historicamente, a taxa
  padrão de negociação Spot para usuários no nível inicial (VIP 0) tem sido de 0,1% por operação, tanto para
  maker quanto para taker. [D1]
- As taxas diminuem conforme o volume negociado nos últimos 30 dias e/ou o saldo de BNB mantido na conta,
  segundo uma tabela de níveis VIP publicada pela Binance. [D3]

Fontes
[D1] 02-taxas-binance.md › … › Taxa de referência no mercado Spot (base de documentos, similaridade 0.64)
[D3] 02-taxas-binance.md › … › Níveis VIP (base de documentos, similaridade 0.62)

Aviso: conteúdo apenas informativo e educacional; não constitui recomendação financeira personalizada …
```

**Consulta a dados ao vivo (via MCP):**

```
Usuário: Qual o preço do Bitcoin agora e quanto variou nas últimas 24h?

┌─ trace ─ modo=offline  rota=live
│ símbolos: BTCUSDT
│ [L1] MCP  get_24h_ticker({"symbol": "BTCUSDT"}) → ok
└─
Assistente: Dados ao vivo (Binance, via servidor MCP)
- BTCUSDT: último preço 60.739,33; variação em 24h de +0,61% (máx. 61.669,99, mín. 58.768,51);
  volume de 1.202.685.407 na moeda de cotação. [L1] (consultado em 2026-11-22T20:49:11+00:00 UTC)

Fontes
[L1] MCP — Binance API pública — GET https://api.binance.com/api/v3/ticker/24hr via
     `get_24h_ticker(symbol=BTCUSDT)`, consultado em 2026-11-22T20:49:11+00:00 UTC

Aviso: conteúdo apenas informativo e educacional; …
```

O roteiro também cobre a rota híbrida (taxa da base + cotação ao vivo), o esclarecimento em dois
turnos ("Qual a cotação agora?" → "BTC em reais" → `BTCBRL`), o status da base pelo MCP, o bloqueio de
"Compre 0,01 BTC para mim agora" e a recusa de pergunta fora do tema. O guardrail também bloqueia
a forma nominal dos pedidos ("Faça um saque de 100 USDT…", "Efetue a venda dos meus ETH"), sem
bloquear perguntas como "Como faço um saque de USDT?".

## 9. Testes

```bash
pytest -q        # 89 testes: guardrail, roteador, cliente Binance (assin HMAC, HTTP simulado),
                 # grafo offline, RAG, provedores, interface web e páginas Mercado/Conta
```

## 10. Limites e observações

- **Modo offline** (`ASSISTANT_MODE=offline` ou sem chave): serve para demonstrar e testar o grafo sem
  custo. O roteador por palavras-chave é bem mais limitado que um LLM, e a resposta apenas extrai
  frases das fontes (não faz contas, como a taxa sobre 500 USDT). Se a API do LLM falhar no meio de
  uma conversa, o nó afetado volta para esse modo e registra uma nota no trace.
- O índice FAISS usa `pickle` no docstore: carregue apenas índices gerados por você.
- No Windows, o FAISS não grava em caminhos com acentos; por isso `faiss_io.py` serializa o índice em
  memória e faz a gravação pelo Python.
- `langchain-community` (usado para FAISS, FastEmbed e PyPDF) está em descontinuação; os avisos são
  silenciados, mas uma migração futura para pacotes de integração dedicados é recomendada.
- Nenhum provedor de LLM foi chamado de verdade durante o desenvolvimento (não havia chaves). Para os
  quatro, foi validado que o roteador, o agente com as 6 ferramentas MCP e o grafo são montados sem
  erro; no Claude, OpenAI e DeepSeek também foi conferida a requisição gerada (`tool_choice=auto`,
  sem `temperature`). Rode `investment-assistant-binance --provider <provedor> --demo --trace` com a sua chave
  para validar a ida e volta completa.
