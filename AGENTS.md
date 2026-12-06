# AGENTS.md — KNA Filter Sensor

Este arquivo descreve o **estado atual do projeto** para outros agentes. Leia também
`README.md` (uso e protocolo) e `plan/docs.md` (leitura guiada do código). Em caso de
divergência entre código e planejamento, `plan/specs/` é a fonte de verdade; divergências
conhecidas estão listadas na seção 8.

## 1. O que é o projeto

Aplicativo desktop em Python para análise e projeto de filtros digitais sobre leituras de
sensores. O aplicativo:

1. conecta como cliente TCP a um embarcado ou simulador externo;
2. recebe um cabeçalho JSON e lotes de amostras;
3. grava a coleta em `arquivos/<nome>/cabecalho.json` + `dados.sqlite`;
4. mostra sinais no tempo, espectros, resposta ao impulso, resposta em frequência e
   polos/zeros;
5. mantém uma cadeia de filtros por sensor, em memória, com Butterworth, Chebyshev I,
   Chebyshev II, média móvel, mediana e EMA;
6. calcula equação de diferença, impulso, estabilidade e resposta em frequência;
7. exporta/importa bases (JSON colunar) e conjuntos de filtros (JSON).

**Stack:** Python 3.13+ (alvo 3.14), PySide6/Qt Charts, numpy, scipy, sympy, SQLite.
Interface e mensagens em PT-BR. Alvo: Linux e Windows. Sem empacotamento executável.

## 2. Estado atual

O código está implementado no diretório `src/` e a suíte de testes existe em `tests/`.

| Área | Situação |
|---|---|
| Modelo de domínio | implementado (`src/core/modelo.py`, `src/core/erros.py`) |
| Protocolo/framing | implementado (`src/core/protocolo/`) |
| Persistência | implementada (`src/core/persistencia/`) |
| Filtros/DSP | implementado (`src/core/filtros/`) |
| Serviços Qt | implementados (`src/servicos/`) |
| UI | implementada (`src/ui/`) |
| Bootstrap/log | implementados (`src/app.py`, `src/__main__.py`, `src/infra/`) |
| Testes | presentes; **não executados na etapa de documentação** (o container de documentação não tem toolchain) |
| Documentação | `README.md`, `AGENTS.md`, `plan/docs.md` e docstrings no código |

O `logs/app.log` está vazio no repositório; não há evidência de execução recente.

A tabela “Estado atual” de `plan/plano.md` foi atualizada nesta rodada para indicar o
código implementado; o restante do plano continua válido.

## 3. Estrutura real do repositório

A estrutura implementada difere do esqueleto aspiracional de
`plan/specs/arquitetura.md` (que previa `src/kna_filter_sensor/`). A estrutura real é:

```text
KNA-Filter_Sensor/
├── pyproject.toml
├── README.md
├── AGENTS.md
├── .gitignore
├── plan/                  # requisitos, specs, mocks e docs.md
├── src/
│   ├── __main__.py        # python src/__main__.py
│   ├── app.py             # QApplication, logging, excepthook
│   ├── core/              # Python puro, sem Qt
│   │   ├── modelo.py
│   │   ├── erros.py
│   │   ├── protocolo/     # framing.py, mensagens.py
│   │   ├── filtros/       # catalogo.py, projeto.py, cadeia.py, streaming.py
│   │   └── persistencia/  # cabecalho.py, repositorio.py, registro.py,
│   │                      # exportacao.py, importacao.py
│   ├── infra/             # caminhos.py, constantes.py, log.py
│   ├── servicos/          # coleta.py, sessao.py, tarefas.py
│   └── ui/                # janela_principal.py, barra_ferramentas.py,
│                          # grade_paineis.py, painel_grafico.py,
│                          # painel_filtros.py, cartao_filtro.py,
│                          # dialogos/, graficos/
└── tests/
```

Não existe o pacote `kna_filter_sensor`. O console script (`kna-filter-sensor`) aponta
para `app:main`; alternativas de execução estão no `README.md`, seção 2.

## 4. Como executar e testar (container "programando")

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
kna-filter-sensor
pytest -q
```

Sem instalar o pacote:

```bash
PYTHONPATH=src python -m app
python src/__main__.py
```

O `tests/conftest.py` adiciona `src/` ao `sys.path` e define
`QT_QPA_PLATFORM=offscreen`, então `pytest` funciona a partir da raiz.

**Não rode build/teste no container de documentação** (ele não tem as toolchains do
projeto). A validação de execução é feita no container "programando".

## 5. Arquitetura e invariantes

Regra de dependência:

```text
ui -> servicos -> core -> infra
core nunca importa PySide6, servicos ou ui.
```

Invariantes que não devem ser quebradas:

1. **`core/` é Python puro e testável sem Qt.**
2. **Uma única conexão de escrita SQLite por base**, pertencente ao `ColetaWorker`.
3. **Leitura para gráficos usa conexão separada, somente leitura** (`mode=ro`).
4. **Nunca bloquear a thread da GUI** com rede, SQL longo, FFT, import/export ou
   cálculos pesados. Hoje FFT/impulso/import/export usam `QThreadPool`; o
   processamento incremental dos filtros roda no timer da UI (ver seção 8).
5. **Dados brutos são imutáveis.** Filtros nunca alteram a base.
6. **Uma base = uma sessão de coleta.** Não há anexação/continuação de bases.
7. **A coleta grava em `dados.sqlite.tmp`**; só se torna base válida após `finalizar()`
   renomear para `dados.sqlite`.
8. **Constantes de comportamento ficam em `src/infra/constantes.py`.**
9. **Erros esperados são exceções de domínio** em `src/core/erros.py`; erros
   inesperados são logados com traceback e mostrados ao usuário.

## 6. Mapa de módulos

| Módulo | Responsabilidade |
|---|---|
| `core/modelo.py` | enums e dataclasses (`Sensor`, `Cabecalho`, `Base`, `CamadaFiltro`, `CadeiaFiltros`) |
| `core/erros.py` | hierarquia `ErroKna` e erros de protocolo, base, filtro, importação/exportação |
| `core/protocolo/framing.py` | acumula bytes e separa mensagens por `\n\n` |
| `core/protocolo/mensagens.py` | valida cabeçalho/lote e infere `INTEGER`/`REAL` |
| `core/filtros/catalogo.py` | algoritmos, parâmetros padrão e validação de cartão |
| `core/filtros/projeto.py` | projeta coeficientes com `scipy.signal` (SOS/TF) |
| `core/filtros/streaming.py` | recorrência incremental por camada; estado entre lotes |
| `core/filtros/cadeia.py` | combina H(z), equação, impulso, estabilidade, resposta em frequência, JSON de filtros |
| `core/persistencia/cabecalho.py` | `cabecalho.json`, nomes de coluna, criação/validação |
| `core/persistencia/repositorio.py` | `EscritorSQLite` (única escrita) e `LeitorSQLite` (somente leitura) |
| `core/persistencia/registro.py` | listar/abrir/excluir bases, validar nomes, limpar incompletas |
| `core/persistencia/exportacao.py` | exportação JSON colunar em streaming |
| `core/persistencia/importacao.py` | importação JSON para base efêmera |
| `infra/caminhos.py` | raiz do projeto, `arquivos/`, `logs/`, temporários |
| `infra/constantes.py` | todos os limites e valores de comportamento |
| `infra/log.py` | log rotativo e hooks de exceção |
| `servicos/coleta.py` | `QThread` de socket/framing/parse/escrita/buffer |
| `servicos/sessao.py` | máquina de estados da base/conexão e cadeias |
| `servicos/tarefas.py` | `QRunnable`/`QThreadPool`, FFT, decimação, wrappers |
| `ui/janela_principal.py` | orquestra barra, grade, filtros, base e análise |
| `ui/barra_ferramentas.py` | controles e sinais da barra |
| `ui/grade_paineis.py` | árvore de `QSplitter` dos painéis |
| `ui/painel_grafico.py` | um painel, séries, mensagens, navegação |
| `ui/painel_filtros.py` | cartões da cadeia, drag-and-drop, rodapé |
| `ui/cartao_filtro.py` | edição/validação de uma camada |
| `ui/dialogos/` | dados, abrir, unidades, nome, novo filtro, equação, info, importação, erros, exclusão, progresso |
| `ui/graficos/util.py` | adaptadores QtCharts (série, eixos, zoom/pan) |

## 7. Fluxos essenciais

### Coleta

`SessaoColeta.conectar()` cria `ColetaWorker` -> socket -> `AcumuladorMensagens` ->
`parse_cabecalho` -> sinal `cabecalho_recebido` -> UI pede unidades/nome ->
`configurar_base()` -> worker cria `EscritorSQLite` e grava buffer pendente ->
`parse_lote` -> `EscritorSQLite.inserir()` (commit a cada 2 s ou 200 000 amostras) ->
buffer de exibição -> `buffer_atualizado` -> timer de 10 Hz desenha.

### Persistência

`cabecalho.json` guarda metadados e `n_amostras`; `dados.sqlite` tem uma tabela `dados`
com `amostra INTEGER PRIMARY KEY` e uma coluna por sensor. Durante a coleta o arquivo é
`dados.sqlite.tmp`. `finalizar()` faz commit, atualiza o cabeçalho, renomeia para
`dados.sqlite`; `descartar()` remove o temporário.

### Filtros

`catalogo.criar_camada()` -> `projeto.projetar()` (SOS para IIR; TF para média móvel/EMA;
sem coeficientes para mediana) -> `ProcessadorCadeia` aplica a recorrência por amostra ->
`cadeia.coeficientes_combinados()` multiplica polinômios -> equação/impulso/estabilidade/
resposta em frequência. A mediana é excluída dos cálculos lineares.

### UI

`JanelaPrincipal` mantém `_processadores` por sensor e buffers `_saidas`. O timer `_tick`
chama `_processar_novos()` (apenas amostras novas) e `_atualizar_paineis_tempo()`.
Painéis `Z_*`, `IMPULSO` e `RESPOSTA_FREQ` são calculados sob demanda via `servicos.tarefas`.

## 8. Problemas conhecidos e divergências (reportar, não corrigir sem pedido)

Estes pontos foram identificados na documentação e **não foram alterados**:

| Severidade | Local | Problema |
|---|---|---|
| Alta | `src/core/persistencia/importacao.py:134` | `read_text()` carrega o JSON inteiro em memória; uma importação próxima de 2 GiB pode esgotar a RAM, contrariando o objetivo de baixo uso de memória da exportação/importação. |
| Alta | `src/core/filtros/streaming.py:93,96` | `_ProcessadorTF` usa `list.insert(0, ...)`/`pop()` por amostra (O(N)); janelas FIR grandes ficam muito lentas. |
| Alta | `src/core/filtros/streaming.py:149` | `_ProcessadorMediana` recalcula `statistics.median` a cada amostra (O(N log N)); janelas de até 100 001 amostras podem ser proibitivas. |
| Alta | `src/ui/janela_principal.py:1232` | O processamento incremental dos filtros roda dentro do timer de 10 Hz na thread da UI; cadeias pesadas podem travar a interface. |
| Média | `src/core/protocolo/framing.py:63` | O limite `tamanho_max` só é verificado quando **não** há delimitador. Uma mensagem única maior que o limite, mas terminada em `\n\n`, é aceita. O teste `tests/test_framing.py:54` cobre apenas o caso sem delimitador. |
| Média | `src/servicos/sessao.py:264` | Se `worker.wait(10_000)` expirar, o estado fica em `FINALIZANDO` e o worker continua referenciado; a UI pode ficar presa. |
| Média | `src/servicos/coleta.py:236` | O worker bloqueia aguardando `_decisao` (manter/descartar) sem timeout; se a UI não responder, a thread não termina. |
| Média | `src/servicos/coleta.py:370,440` | O buffer pré-base é descartado a cada 30 s, mas `_proximo_n` começa em `len(pendentes)`; o eixo de tempo pode não corresponder a `t = n/fs` desde o cabeçalho. Confirmar a intenção. |
| Baixa | `src/ui/graficos/util.py:10-11` | Import duplicado de `QChartView` e comentário `# Correto` residual. |
| Baixa | `src/servicos/sessao.py:387` | Nome `"cabecalho.json"` hardcoded em vez de `ARQUIVO_CABECALHO`. |
| Baixa | `src/core/persistencia/registro.py:179` | Tipo de retorno `tuple[Path, object]` deveria ser `tuple[Path, Cabecalho]`. |
| Baixa | `src/ui/grade_paineis.py:107` | Variável `horizontal` tem semântica invertida (o comportamento do splitter está correto). |
| Doc | `plan/specs/arquitetura.md:65,259` | Menciona `python -m kna_filter_sensor` e `src/kna_filter_sensor/`, que não existem. |
| Doc | `src/ui/janela_principal.py:357` | `_saidas.get(..., deque()).clear()` limpa um deque temporário quando a chave não existe (no-op inofensivo). |

Cobertura de testes ausente ou limitada: `servicos/coleta.py`, `servicos/sessao.py`,
`servicos/tarefas.py`, `core/persistencia/registro.py`, cancelamento de exportação/
importação, timeout de cabeçalho, fluxo completo de UI e reconexão.

## 9. Convenções

- Código e nomes de domínio em **português** (`Sensor`, `Cabecalho`, `CadeiaFiltros`,
  `ColetaWorker`, etc.).
- Docstrings e comentários em **português**, no estilo Google (Args/Returns/Raises)
  quando houver detalhe relevante.
- Mensagens de erro de domínio em **PT-BR**, com diálogo na UI e registro no log.
- Não introduzir biblioteca de gráficos alternativa sem atualizar o plano.
- `core/` não pode importar Qt.
- Constantes novas de comportamento devem ir para `src/infra/constantes.py` e ser
  refletidas em `plan/specs/arquitetura.md`, seção 8.

## 10. Próximos passos sugeridos

1. Rodar `pytest -q` no container "programando" e registrar o resultado.
2. Corrigir/avaliar os problemas de severidade alta da seção 8 (importação em memória,
   custo O(N) do TF/mediana e processamento na thread da UI).
3. Adicionar testes de `sessao`/`coleta` (máquina de estados, timeout, queda, decisão).
4. Adicionar o caso de mensagem acima do limite **com** delimitador em
   `tests/test_framing.py`.
5. Atualizar `plan/specs/arquitetura.md` para refletir a estrutura real
   (`src/app.py` + pacotes) e o comando de execução.
6. Revisar a decisão de tempo quando o buffer pré-base é descartado (seção 8).

## 11. Onde ler mais

| Arquivo | Conteúdo |
|---|---|
| `README.md` | visão geral, execução, protocolo para a fonte e funções da aplicação |
| `plan/docs.md` | documentação do código para leitura humana |
| `plan/plano.md` | visão geral do planejamento e decisões |
| `plan/specs/arquitetura.md` | princípios, módulos, threads, constantes |
| `plan/specs/protocolo.md` | TCP, framing, cabeçalho, lotes, erros |
| `plan/specs/persistencia.md` | bases, `cabecalho.json`, SQLite, JSON externo |
| `plan/specs/filtros.md` | algoritmos, projeto, streaming, equação, impulso |
| `plan/specs/ui.md` | barra, painéis, cartões, diálogos |
| `plan/main.md` e `plan/mocap/specs.md` | requisitos originais (registro histórico) |
