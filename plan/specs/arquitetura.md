# Arquitetura — KNA Filter Sensor

> Documento de arquitetura da versão 0.1.0 (primeira versão, sem retrocompatibilidade).
> Requisitos originais: `plan/main.md` e `plan/mocap/specs.md`.
> Visão geral legível: `plan/plano.md`.
> Formatos e algoritmos: `protocolo.md`, `persistencia.md`, `filtros.md`, `ui.md`.

## 1. Objetivo e escopo

Aplicativo desktop em Python para:

1. Receber por TCP leituras de um embarcado/simulador externo (o app **não** inclui simulador).
2. Armazenar a coleta em bases locais (cabeçalho em JSON + dados em SQLite).
3. Visualizar entrada/saída no tempo, espectros, resposta ao impulso e resposta em frequência.
4. Montar cadeias de filtros por sensor, com parâmetros ajustáveis e reordenação.
5. Calcular a equação de diferença e a resposta ao impulso da cadeia resultante.
6. Exportar/importar bases (JSON colunar) e conjuntos de filtros (JSON).

Fora de escopo nesta versão: simulador embutido, edição de dados coletados, análise conjunta de
vários sensores ao mesmo tempo, persistência automática das cadeias de filtros, empacotamento
executável, i18n (interface apenas em PT-BR).

## 2. Stack e dependências

| Item | Decisão |
|---|---|
| Linguagem | Python 3.14 (alvo: 3.14.10) |
| GUI | PySide6 |
| Gráficos | `PySide6.QtCharts` (módulo embutido; nenhuma biblioteca externa de gráficos) |
| Processamento numérico | `numpy`, `scipy` |
| Manipulação simbólica | `sympy` (fatoração da equação de diferença) |
| Testes (dev) | `pytest`, `pytest-qt` |
| Gerenciamento | `pyproject.toml` + venv (`uv` ou `pip`) |
| SO alvo | Linux e Windows |
| Dados/logs | pastas `arquivos/` e `logs/` na raiz do projeto |

Proibido introduzir biblioteca de gráficos alternativa (pyqtgraph, matplotlib) sem aprovação.
Se o Qt Charts se mostrar insuficiente, a decisão de troca deve ser registrada aqui antes da
implementação.

## 3. Princípios arquiteturais

1. **`core/` não importa Qt.** Modelo, protocolo, persistência e DSP são Python puro e testáveis
   com `pytest`, sem interface.
2. **UI fina.** Widgets apenas orquestram serviços e desenham estado; nenhuma regra de DSP,
   protocolo ou SQL dentro de widget.
3. **Uma fonte de dados por vez.** A sessão de coleta é exclusiva.
4. **Nunca bloquear a thread da GUI.** Socket, escrita em disco, FFT, respostas e import/export
   rodam fora da thread principal.
5. **Erros sempre logados e apresentados.** Nenhuma exceção silenciosa.
6. **Dados brutos imutáveis.** A base guarda somente as leituras; filtros nunca alteram a base.
7. **Constantes de comportamento centralizadas** em `infra/constantes.py` (tabela na seção 8).

## 4. Estrutura de pastas esperada

```text
KNA-Filter_Sensor/
├── pyproject.toml
├── README.md
├── arquivos/                     # bases internas (criado em tempo de execução)
├── logs/                         # app.log (criado em tempo de execução)
├── src/
│   └── kna_filter_sensor/
│       ├── __init__.py
│       ├── __main__.py           # python -m kna_filter_sensor
│       ├── app.py                # QApplication, bootstrap, excepthook
│       ├── core/                 # Python puro, sem Qt
│       │   ├── modelo.py         # Sensor, Cabecalho, Base, CamadaFiltro, CadeiaFiltros
│       │   ├── erros.py          # exceções de domínio com mensagens PT-BR
│       │   ├── protocolo/
│       │   │   ├── framing.py    # acumulador de bytes + delimitador "\n\n"
│       │   │   └── mensagens.py  # parse e validação de cabeçalho e lotes
│       │   ├── filtros/
│       │   │   ├── catalogo.py   # algoritmos, tipos, parâmetros e defaults
│       │   │   ├── projeto.py    # projeto dos coeficientes (scipy)
│       │   │   ├── cadeia.py     # cascata, H(z), equação, impulso, estabilidade
│       │   │   └── streaming.py  # processamento incremental com estado
│       │   └── persistencia/
│       │       ├── cabecalho.py  # leitura/escrita do JSON de cabeçalho
│       │       ├── repositorio.py# criação, escrita em lote e leitura por janela
│       │       ├── registro.py   # listagem, abertura e exclusão de bases
│       │       ├── exportacao.py # exportação JSON colunar em streaming
│       │       └── importacao.py # importação JSON externa + base efêmera
│       ├── servicos/
│       │   ├── coleta.py         # QThread: socket -> framing -> parser -> escritor
│       │   ├── sessao.py         # ciclo de vida da base e da conexão
│       │   └── tarefas.py        # QThreadPool: FFT, impulso, resposta, import/export
│       ├── ui/
│       │   ├── janela_principal.py
│       │   ├── barra_ferramentas.py
│       │   ├── grade_paineis.py  # árvore de divisão dos painéis
│       │   ├── painel_grafico.py # QChartView de um gráfico
│       │   ├── painel_filtros.py
│       │   ├── cartao_filtro.py
│       │   ├── dialogos/         # dados, unidades, nome, importação, erros, exclusão
│       │   └── graficos/         # adaptadores QtCharts (série, eixos, tema)
│       └── infra/
│           ├── caminhos.py       # raiz do projeto, arquivos/, logs/
│           ├── constantes.py     # ver seção 8
│           └── log.py            # logging rotativo + excepthook global
└── tests/
    ├── test_framing.py
    ├── test_mensagens.py
    ├── test_cabecalho.py
    ├── test_repositorio.py
    ├── test_exportacao_importacao.py
    ├── test_filtros_projeto.py
    ├── test_cadeia.py
    ├── test_streaming.py
    ├── test_grade_paineis.py
    └── test_ui_smoke.py          # pytest-qt
```

## 5. Módulos e responsabilidades

| Módulo | Responsabilidade | Pode importar |
|---|---|---|
| `core.modelo` | dataclasses do domínio e enums | stdlib |
| `core.protocolo.framing` | acumular bytes e separar mensagens pelo delimitador `\n\n` | stdlib |
| `core.protocolo.mensagens` | validar cabeçalho/lote e inferir tipo do sensor | `core.modelo` |
| `core.filtros.catalogo` | algoritmos suportados, parâmetros, defaults, validação | `core.modelo` |
| `core.filtros.projeto` | gerar `sos`/`b`,`a` via `scipy.signal` | `numpy`, `scipy` |
| `core.filtros.cadeia` | combinar H(z), equação de diferença, impulso, estabilidade | `numpy`, `scipy`, `sympy` |
| `core.filtros.streaming` | estado por camada e processamento incremental | `numpy`, `scipy` |
| `core.persistencia.*` | JSON de cabeçalho, SQLite, exportação, importação, registro | `core.modelo`, `numpy` |
| `servicos.coleta` | socket, framing, parser, buffer e commit periódico | `core`, `PySide6.QtCore` |
| `servicos.sessao` | transições de estado, diálogos e criação/finalização da base | `core`, `servicos`, `ui` indireto |
| `servicos.tarefas` | execução assíncrona de cálculos e import/export | `core`, `PySide6.QtCore` |
| `ui.*` | widgets, cartões, diálogos, gráficos | `PySide6`, `servicos` |
| `infra.*` | caminhos, constantes, logging | stdlib |

Regra de dependência: `ui -> servicos -> core -> infra`; `core` nunca importa `servicos`, `ui` ou
`PySide6`.

## 6. Modelo de execução e concorrência

### 6.1 Threads

| Thread / pool | Executa | Comunicação |
|---|---|---|
| Principal (Qt) | janela, diálogos, timers de 10 Hz, leitura dos buffers de exibição | sinais/slots |
| `ColetaWorker` (QThread) | socket TCP, framing, parser, buffer, escrita SQLite | sinais para a UI; fila para o escritor |
| `QThreadPool` | FFT dos espectros, impulso, resposta em frequência, exportação, importação | sinais + `QFutureWatcher` |

Regras:

- Um único `ColetaWorker` por sessão; encerrado com `quit()`/`wait()` antes de trocar de base.
- Conexão SQLite de escrita pertence ao `ColetaWorker`. Leitura de janelas para os gráficos usa
  uma conexão SQLite **separada, somente leitura**, para não bloquear a escrita.
- Buffers de exibição (`deque`/ring buffer de `numpy`) são atualizados pelo worker por sinal
  coalescido e lidos pela UI no timer.
- Nenhuma chamada de rede ou SQL longa na thread principal.
- Cálculos pesados recebem cópia imutável dos dados (nunca referência compartilhada mutável).

### 6.2 Fluxo de dados

```mermaid
sequenceDiagram
    autonumber
    participant Fonte
    participant Coleta as "Coleta (QThread)"
    participant Core as "core.protocolo"
    participant Writer as "Escritor SQLite"
    participant UI as "UI (thread principal)"
    Fonte->>Coleta: conexão TCP
    Coleta->>Core: ler até delimitador "\n\n"
    Core-->>UI: cabecalho_recebido
    UI->>UI: diálogo de unidades e de nome
    Fonte->>Coleta: lotes JSON + "\n\n"
    Coleta->>Core: framing + parse
    Core-->>Writer: amostras no buffer
    Writer->>Writer: commit a cada 2 s
    Core-->>UI: amostras para os buffers de exibição
    UI->>UI: timer de 10 Hz redesenha os painéis
```

### 6.3 Ciclo de vida da coleta

```mermaid
stateDiagram-v2
    [*] --> Desconectado
    Desconectado --> Conectando: IP e porta informados
    Conectando --> AguardandoCabecalho: TCP estabelecido
    AguardandoCabecalho --> AguardandoNome: cabeçalho válido
    AguardandoCabecalho --> Desconectado: erro ou timeout
    AguardandoNome --> Coletando: nome confirmado
    AguardandoNome --> Desconectado: cancelado
    Coletando --> Finalizando: desconectar
    Coletando --> Finalizando: queda de conexão
    Finalizando --> Desconectado: base finalizada
    Coletando --> Desconectado: violação de protocolo
```

## 7. Caminhos e recursos

- Raiz do projeto = diretório que contém `pyproject.toml` (resolvido por `infra.caminhos`).
- Bases internas: `<raiz>/arquivos/<nome_da_base>/` (ver `persistencia.md`).
- Bases importadas não salvas: `<raiz>/arquivos/.temporarios/<uuid>/`.
- Log: `<raiz>/logs/app.log` (rotativo: 5 MB × 3 arquivos).
- Não usar diretórios do usuário (XDG/AppData) nesta versão.
- Ao iniciar: remover bases incompletas (`dados.sqlite.tmp` sem `dados.sqlite`) e todo
  `arquivos/.temporarios/`.

## 8. Constantes de comportamento

| Constante | Valor | Origem |
|---|---|---|
| `TAXA_AMOSTRAGEM_MAX_HZ` | 2000 | requisito do usuário |
| `TAMANHO_MAX_BASE_BYTES` | 2 GiB | requisito do usuário (aviso em 90%, parada em 100%) |
| `INTERVALO_COMMIT_S` | 2 (aceito 1–3) | requisito do usuário |
| `ATUALIZACAO_GRAFICOS_HZ` | 10 | requisito do usuário |
| `JANELA_EXIBICAO_PADRAO` | 256 amostras | requisito do usuário |
| `JANELA_EXIBICAO_MIN` | 16 | desenho |
| `JANELA_EXIBICAO_MAX` | 100000 | desenho |
| `LIMITE_DECIMACAO` | 10000 pontos -> atualizar a 2 Hz, decimar para 5000 | desempenho |
| `DESCARTE_BUFFER_PENDENTE_S` | 30 | requisito do usuário |
| `TIMEOUT_CABECALHO_S` | 10 | desenho |
| `MAX_PAINEIS` | 6 | requisito do usuário |
| `WARMUP_FILTRO_AMOSTRAS` | 2048 | desenho (navegação em base salva) |
| `IMPULSO_MAX_AMOSTRAS` | 20000 | desenho |
| `FFT_MIN_AMOSTRAS` | 256 | desenho |
| `TAMANHO_MAX_MENSAGEM_BYTES` | 64 MiB | desenho (lote) |
| `TAMANHO_MAX_CABECALHO_BYTES` | 1 MiB | desenho |
| `FREQ_MINIMA_VALIDA_HZ` | 0.001 | desenho (card vermelho abaixo disso) |
| `TOLERANCIA_ESTABILIDADE` | `1e-12` | desenho |

Limites de memória:

- Buffer de exibição por sensor: `max(janela escolhida, 1024)` amostras (float64).
- Saída filtrada: mesmo tamanho, com estado por camada.
- Buffer de escrita: no máximo ~2 s de amostras; se exceder 200 000 amostras, força commit.

## 9. Tratamento de erros e logging

- `infra/log.py` configura `RotatingFileHandler` com formato
  `%(asctime)s [%(levelname)s] %(name)s (%(filename)s:%(lineno)d): %(message)s`
  — atende "erro + linha de código + momento".
- `sys.excepthook` e `threading.excepthook` gravam o traceback completo no log e mostram um
  `QMessageBox.critical` com mensagem amigável e o caminho do log.
- Erros esperados (rede, validação, disco, arquivo) são exceções de domínio (`erros.py` em
  `core`) com mensagem PT-BR; a UI decide o diálogo.
- Nunca usar `pass` em `except`; exceções inesperadas sempre logadas com `exc_info=True`.

Casos obrigatórios (todos com diálogo e log):

IP inválido; porta inválida; conexão recusada; timeout de cabeçalho; cabeçalho inválido;
lote inválido; sensores divergentes no meio da coleta; queda de conexão; base corrompida;
nome de base duplicado; nome de base inválido; disco cheio; base acima de 2 GiB; importação
inválida; arquivo de filtros inválido; filtro com parâmetros inválidos; `fs` acima de 2000 Hz.

## 10. Critérios de aceitação da arquitetura

1. `pytest` roda a suíte `core/` sem `QApplication` e sem importar Qt.
2. Nenhum arquivo em `core/` importa `PySide6`.
3. Existe um único ponto de escrita SQLite por base, dentro do worker de coleta.
4. A UI permanece responsiva com 2000 Hz e 8 sensores durante 10 minutos
   (timer de 10 Hz; intervalos entre quadros acima de 100 ms são falha).
5. Toda exceção não tratada gera entrada em `logs/app.log` com data/hora, arquivo e linha.
6. `python -m kna_filter_sensor` abre a janela e cria `arquivos/` e `logs/` se não existirem.
7. Os mesmos caminhos e comportamento funcionam em Linux e Windows (uso de `pathlib`,
   nenhum caractere inválido em nomes de arquivo).

## 11. Decisões tomadas nesta rodada (revisáveis)

| ID | Decisão | Justificativa |
|---|---|---|
| ARQ-1 | `core/` em Python puro, sem Qt | testes e separação de responsabilidades |
| ARQ-2 | protocolo implementado com `socket` em QThread, não `QTcpSocket` | corpo do protocolo independente de Qt e testável |
| ARQ-3 | escrita SQLite em arquivo temporário até finalizar a coleta | "se o app fechar ou cair, a coleta é descartada" |
| ARQ-4 | conexão de leitura separada para navegação | não bloquear o escritor durante a coleta |
| ARQ-5 | Qt Charts mantido; decimação e redução de taxa acima de 10 000 pontos | limite conhecido do Qt Charts |
| ARQ-6 | `QThreadPool` para cálculos sob demanda | evitar travar a UI com FFT/impulso |
| ARQ-7 | logs em `logs/app.log` (não em `arquivos/`) | separar dados de diagnóstico |

## 12. Histórico

| Data | Mudança | Motivo |
|---|---|---|
| 2026-12-06 | Criação do documento | consolidação das respostas do usuário à rodada de perguntas |
