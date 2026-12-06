# Documentação do código — KNA Filter Sensor

> Documento para **leitura humana**. Ele explica como o código está organizado, quais são
> os fluxos principais e onde mexer para cada tipo de mudança. Não substitui as
> especificações: em caso de conflito, vale `plan/specs/`.
>
> Para instalar/executar e para o protocolo voltado a quem implementa a fonte, veja
> `README.md`. Para orientações a agentes, veja `AGENTS.md`.

## 1. Como ler este documento

Sugestão de ordem para quem está chegando:

1. esta seção e a visão geral (seções 2 e 3);
2. modelo de domínio (seção 4);
3. protocolo e persistência (seções 5 e 6);
4. filtros (seção 7);
5. serviços e UI (seções 8 e 9);
6. fluxos ponta a ponta (seção 10).

Se você só quer **usar** o programa, leia o `README.md`. Se você quer **alterar** o
programa, leia `plan/specs/` antes de mexer em comportamento.

## 2. Visão em 30 segundos

O aplicativo é dividido em quatro camadas:

```text
┌──────────────────────────────────────────────────────────────┐
│ ui/          widgets, painéis, cartões, diálogos              │
├──────────────────────────────────────────────────────────────┤
│ servicos/    coleta TCP, sessão/base, tarefas assíncronas     │
├──────────────────────────────────────────────────────────────┤
│ core/        modelo, protocolo, filtros/DSP, persistência     │
├──────────────────────────────────────────────────────────────┤
│ infra/       caminhos, constantes, logging                    │
└──────────────────────────────────────────────────────────────┘
```

Regra de ouro: **`core/` é Python puro e não importa Qt**. Tudo que depende de Qt fica em
`servicos/` ou `ui/`. Isso permite testar protocolo, persistência e DSP com `pytest` sem
abrir uma `QApplication`.

O caminho de uma amostra é:

```text
socket TCP
  -> AcumuladorMensagens (framing por "\n\n")
  -> parse_lote / parse_cabecalho
  -> ColetaWorker (thread)
  -> EscritorSQLite (dados.sqlite.tmp)
  -> buffer de exibição
  -> JanelaPrincipal (timer de 10 Hz)
  -> ProcessadorCadeia (filtros)
  -> PainelGrafico (QtCharts)
```

## 3. Mapa de pastas e dependências

```text
src/
├── app.py                 # main(): logging, pastas, QApplication, JanelaPrincipal
├── __main__.py            # python src/__main__.py
├── core/
│   ├── modelo.py          # enums e dataclasses do domínio
│   ├── erros.py           # exceções ErroKna e derivadas
│   ├── protocolo/
│   │   ├── framing.py     # AcumuladorMensagens
│   │   └── mensagens.py   # parse_cabecalho, parse_lote
│   ├── filtros/
│   │   ├── catalogo.py    # ALGORITMOS, parâmetros, validação
│   │   ├── projeto.py     # projeta coeficientes (scipy.signal)
│   │   ├── streaming.py   # ProcessadorCadeia e processadores por camada
│   │   └── cadeia.py      # H(z), equação, impulso, estabilidade, JSON
│   └── persistencia/
│       ├── cabecalho.py   # cabecalho.json, colunas SQLite
│       ├── repositorio.py # EscritorSQLite, LeitorSQLite
│       ├── registro.py    # listar/abrir/excluir bases
│       ├── exportacao.py  # JSON colunar em streaming
│       └── importacao.py  # JSON externo -> base efêmera
├── infra/
│   ├── caminhos.py        # raiz, arquivos/, logs/, .temporarios/
│   ├── constantes.py      # limites e valores de comportamento
│   └── log.py             # RotatingFileHandler + excepthooks
├── servicos/
│   ├── coleta.py          # QThread que lê o socket e escreve SQLite
│   ├── sessao.py          # SessaoColeta: estado, base, cadeias
│   └── tarefas.py         # QRunnable/QThreadPool e cálculos avulsos
└── ui/
    ├── janela_principal.py
    ├── barra_ferramentas.py
    ├── grade_paineis.py
    ├── painel_grafico.py
    ├── painel_filtros.py
    ├── cartao_filtro.py
    ├── dialogos/          # um arquivo por diálogo
    └── graficos/util.py   # adaptadores QtCharts
```

Dependências permitidas:

```text
ui -> servicos -> core -> infra
```

`core/` pode importar `infra/` (constantes e caminhos), mas nunca `servicos/`, `ui/` ou
`PySide6`.

## 4. Modelo de domínio (`core/modelo.py`)

O domínio é feito de enums e dataclasses simples, sem comportamento de UI.

| Tipo | Papel |
|---|---|
| `TipoSensor` | `REAL` ou `INTEGER`, inferido do exemplo do cabeçalho |
| `TipoFiltro` | `passa_baixa`, `passa_alta`, `passa_faixa`, `rejeita_faixa`; traduz para `btype` do scipy |
| `TipoGrafico` | `T_E`, `Z_E`, `T_S`, `Z_S`, `IMPULSO`, `RESPOSTA_FREQ` |
| `EstadoColeta` | estados da sessão (`Desconectado`, `Conectando`, ...) |
| `Sensor` | nome, min/max, tipo, exemplo, unidade, coluna SQLite; imutável (`frozen`) |
| `Cabecalho` | metadados internos da base |
| `Base` | nome, pasta, cabeçalho e indicador `efemera` |
| `CamadaFiltro` | algoritmo, tipo, parâmetros e coeficientes |
| `CadeiaFiltros` | lista ordenada de camadas de um sensor |

Detalhes importantes:

- `Sensor.com(**mudancas)` devolve uma **cópia**; não muta o original. É usado para
  preencher `unidade` e `coluna` sem quebrar a imutabilidade.
- `Cabecalho.sensores_por_nome()` é o índice usado pela UI e pelos parsers.
- `Base.caminho_dados` sempre aponta para `dados.sqlite` (não para `.tmp`).
- `CamadaFiltro.copiar()` faz cópia profunda dos coeficientes; use isso ao importar ou
  duplicar cadeias para não compartilhar listas.
- `CadeiaFiltros` tem `adicionar`, `remover` e `mover`, mas a UI normalmente manipula
  `camadas` diretamente no `PainelFiltros`; os métodos são a API de domínio.

## 5. Protocolo e framing

### 5.1 Framing (`core/protocolo/framing.py`)

`AcumuladorMensagens` recebe bytes do socket e devolve strings JSON completas.

- delimitador: `b"\n\n"`;
- o buffer é um `bytearray`;
- `proxima()` procura o delimitador, tenta decodificar UTF-8 e validar com
  `json.loads`;
- se o trecho não for JSON válido, **não descarta**: continua procurando o próximo
  delimitador. Isso cobre `\n\n` acidental dentro de JSON indentado;
- se não houver delimitador e o buffer passar do limite, levanta `ErroProtocolo`;
- espaços nas pontas são removidos com `strip()`.

O limite é configurável: o worker usa 1 MiB para o cabeçalho e troca para 64 MiB antes
dos lotes (`definir_limite`).

### 5.2 Mensagens (`core/protocolo/mensagens.py`)

`parse_cabecalho(texto)` valida:

- JSON objeto;
- `taxa_amostragem_hz` numérica, finita, `> 0` e `<= 2000`;
- `sensores` lista não vazia;
- cada sensor com `nome`, `min`, `max`, `exemplo`;
- nome texto, não vazio, até 64 caracteres, sem controles e único;
- `min < max`;
- `exemplo` numérico; `bool` é rejeitado.

O tipo é inferido por `_inferir_tipo`: inteiro JSON → `INTEGER`; float com parte
fracionária → `REAL`; float sem parte fracionária (ex.: `2.0`) → `INTEGER`.

`parse_lote(texto, sensores)` valida:

- lista não vazia de objetos;
- chaves exatamente iguais às do cabeçalho;
- valores numéricos e finitos;
- `INTEGER` aceita inteiro (ou float integral convertido); fracionário é erro;
- `REAL` aceita inteiro ou float e converte para float.

O resultado é uma lista de tuplas na ordem dos sensores do cabeçalho.

## 6. Persistência

### 6.1 Layout em disco

```text
arquivos/
├── <nome>/
│   ├── cabecalho.json
│   ├── dados.sqlite.tmp     # durante a coleta
│   └── dados.sqlite         # base finalizada
└── .temporarios/
    └── <uuid>/
        ├── cabecalho.json
        └── dados.sqlite
```

- `.temporarios/` é apagado no início de cada execução.
- Pasta com `dados.sqlite.tmp` e sem `dados.sqlite` é considerada incompleta e apagada.
- O nome da base é validado por `registro.validar_nome_base` (até 80 caracteres;
  letras, dígitos, espaço, `_`, `-`, `.`, parênteses; sem nomes reservados do Windows).

### 6.2 Cabeçalho (`core/persistencia/cabecalho.py`)

`criar_cabecalho`:

1. gera nomes de coluna únicos com `gerar_colunas` (prefixo `s_`, NFKC, minúsculas,
   não alfanumérico → `_`, colapso de `_`, sufixos `_2`, `_3` em colisão);
2. preenche `criado_em`, `versao_schema`, `app` e `n_amostras = 0`;
3. devolve um `Cabecalho` com sensores já contendo `coluna`.

`salvar_cabecalho` grava em arquivo `.tmp` e faz `replace` atômico.
`carregar_cabecalho` valida o JSON e chama `cabecalho_de_dict`; se `coluna` faltar
(importação externa), as colunas são geradas novamente.

### 6.3 SQLite (`core/persistencia/repositorio.py`)

Esquema:

```sql
CREATE TABLE dados (
    amostra INTEGER PRIMARY KEY,
    "s_accel_x" REAL NOT NULL,
    "s_adc_bruto" INTEGER NOT NULL
);
```

`EscritorSQLite`:

- é a **única** conexão de escrita da base;
- `criar()` abre `dados.sqlite.tmp`, aplica `journal_mode=DELETE`,
  `synchronous=NORMAL`, `temp_store=MEMORY`, cria a tabela e grava o cabeçalho;
- `inserir(linhas)` usa `executemany`; cada linha é `(n, valor_sensor_1, ...)`;
- commit automático a cada `INTERVALO_COMMIT_S` (2 s) ou `COMMIT_MAX_AMOSTRAS`
  (200 000);
- `tamanho_bytes()` lê o tamanho do `.tmp`, usado para o limite de 2 GiB;
- `finalizar()` faz commit final, atualiza `n_amostras`, salva o cabeçalho e renomeia
  `.tmp` → `.sqlite`;
- `descartar()` fecha e remove o `.tmp`.

`LeitorSQLite`:

- abre `dados.sqlite` com URI `?mode=ro` e `PRAGMA query_only=ON`;
- `contar()` usa `MAX(amostra)+1`;
- `ler_intervalo(inicio, fim)` devolve `(indices, matriz n×sensores)`;
- `ler_coluna` devolve um vetor `float64`.

### 6.4 Registro (`core/persistencia/registro.py`)

- `listar_bases` varre `arquivos/*/`, ignora `.temporarios` e pastas sem cabeçalho ou
  sem `dados.sqlite`; ordena por `criado_em` decrescente.
- `abrir_base_info` recarrega o cabeçalho e confirma o SQLite.
- `excluir_base` valida o nome e apaga a pasta.
- `limpar_bases_incompletas` e `limpar_temporarios` são chamados na inicialização por
  `SessaoColeta.limpar_na_inicializacao`.
- `mover_base_efemera` promove uma importação não salva para `arquivos/<nome>`.

### 6.5 Exportação (`core/persistencia/exportacao.py`)

Formato externo:

```json
{
  "cabecalho": {
    "versao_schema": 1,
    "nome": "ensaio",
    "criado_em": "...",
    "taxa_amostragem_hz": 1000.0,
    "n_amostras": 3,
    "sensores": [
      {"nome": "accel_x", "min": -16.0, "max": 16.0, "unidade": "g", "tipo": "REAL"},
      {"nome": "adc", "min": 0, "max": 4095, "unidade": null, "tipo": "INTEGER"}
    ]
  },
  "dados": [
    {"sensor": "accel_x", "dados": [-0.021, 0.004, 0.011]},
    {"sensor": "adc", "dados": [2048, 2050, 2051]}
  ]
}
```

- O cabeçalho exportado **não** inclui `coluna`, `app` nem `origem`.
- `exportar_base` escreve direto no arquivo, uma consulta por coluna, em blocos de
  20 000 linhas (`TAMANHO_BLOCO_EXPORTACAO`), com JSON compacto.
- `progresso` recebe uma fração `[0, 1]`; `cancelado` é consultado por sensor e por
  bloco. Ao cancelar ou falhar, o arquivo parcial é removido.

### 6.6 Importação (`core/persistencia/importacao.py`)

- Valida tamanho do arquivo (`<= 2 GiB`), JSON e presença de `cabecalho`/`dados`.
- `cabecalho_de_dict` valida o cabeçalho; `coluna` é regenerada.
- `_extrair_vetores` exige exatamente um vetor por sensor, sem repetição, com
  `n_amostras` elementos e valores compatíveis com o tipo.
- Cria uma base efêmera em `arquivos/.temporarios/<uuid>/` usando `EscritorSQLite`.
- Devolve um `Base(efemera=True)`. A promoção a base interna é feita por
  `SessaoColeta.salvar_base_importada`.

> **Atenção:** a importação usa `caminho.read_text()` e carrega o JSON inteiro em
> memória. Para bases próximas de 2 GiB, isso pode ser um problema (ver seção 14).

## 7. Filtros e DSP

### 7.1 Catálogo (`core/filtros/catalogo.py`)

`ALGORITMOS` é um dicionário `chave -> MetaAlgoritmo`. A `MetaAlgoritmo` diz quais campos
o cartão deve mostrar:

| Chave | Rótulo | Tipo | Ordem | Ripple | Atenuação | Janela | Linear | SOS |
|---|---|---|---|---|---|---|---|---|
| `butterworth` | Butterworth | sim | sim | não | não | não | sim | sim |
| `chebyshev1` | Chebyshev I | sim | sim | sim | não | não | sim | sim |
| `chebyshev2` | Chebyshev II | sim | sim | não | sim | não | sim | sim |
| `media_movel` | Média móvel | não | não | não | não | sim | sim | não |
| `mediana` | Mediana | não | não | não | não | sim (ímpar) | **não** | não |
| `ema` | EMA | não | não | não | não | não | sim | não |

`parametros_padrao(algoritmo, fs)` gera defaults válidos: ordem 4, ripple 1 dB,
atenuação 40 dB, frequência `fs/10`, janela 16 (média móvel) e 5 (mediana).

`criar_camada(algoritmo, fs)` cria uma `CamadaFiltro` sem coeficientes. O cartão projeta
os coeficientes quando o usuário edita.

`validar_camada(camada, fs)` devolve uma lista de mensagens de erro. Regras principais:

- `fs` desconhecida (`None`/`<= 0`);
- frequência `< 0,001 Hz` ou `>= fs/2`;
- em passa-faixa/rejeita-faixa, `f_baixa >= f_alta`;
- ordem fora de 1–12;
- ripple fora de 0,01–10 dB;
- atenuação fora de 0,01–200 dB;
- janela da média móvel fora de 1–100 000;
- janela da mediana fora de 3–100 001 ou par;
- EMA sem frequência de corte válida.

`alfa_ema(fc, fs) = 1 - exp(-2π·fc/fs)`, limitado a `(0, 1)`.

### 7.2 Projeto (`core/filtros/projeto.py`)

`projetar(camada, fs)`:

- valida a camada;
- mediana → `{"formato": "sem_coeficientes"}`;
- média móvel → `b = ones(N)/N`, `a = [1]`, formato `tf`;
- EMA → `b = [alfa]`, `a = [1, -(1-alfa)]`, formato `tf`;
- Butterworth/Chebyshev I/II → `scipy.signal.butter`/`cheby1`/`cheby2` com
  `output="sos"` e `fs=fs`, formato `sos`.

`garantir_coeficientes` projeta só se ainda não houver coeficientes em cache.
`normalizar_b_a` divide `b` e `a` por `a[0]` e valida `a0 != 0` e valores finitos.
`coeficientes_finitos` verifica o formato antes de reutilizar o cache.

### 7.3 Streaming (`core/filtros/streaming.py`)

O processamento é **incremental**: cada camada guarda seu próprio estado e só vê as
amostras novas.

- `_ProcessadorSOS`: para cada seção biquad, mantém `x1/x2/y1/y2` e aplica
  `y = b0·x + b1·x1 + b2·x2 − a1·y1 − a2·y2`;
- `_ProcessadorTF`: recorrência direta de `b`/`a`, com históricos deslizantes;
- `_ProcessadorMediaMovel`: `deque` + soma corrente, O(1) por amostra;
- `_ProcessadorMediana`: `deque` e `statistics.median` recalculada a cada amostra;
- `ProcessadorCadeia`: cria um processador por camada e aplica em ordem;
- `reiniciar()` recria os processadores e zera o estado;
- `processar(dados)` processa um vetor inteiro preservando o estado entre chamadas;
- `processar_com_aquecimento(camadas, dados, n_exibicao)` processa prefixo + janela e
  devolve só a janela final.

Ao adicionar/remover/editar/reordenar uma camada, a UI recria o `ProcessadorCadeia` do
sensor. Isso zera o estado e a saída recomeça nas próximas amostras.

### 7.4 Cadeia (`core/filtros/cadeia.py`)

Conceitos:

- `camadas_lineares` remove a mediana;
- `tf_da_camada` converte SOS para `(b, a)` com `signal.sos2tf`, ou usa `(b, a)` direto;
- `coeficientes_combinados` multiplica os polinômios de todas as camadas lineares
  (`np.polymul`) e normaliza por `a0`;
- `polos_cadeia` = raízes de `A`; `zeros_cadeia` = raízes de `B`;
- `avaliar_estabilidade` considera estável se `max(|polo|) < 1 - 1e-12`;
- `estabilidade_cadeia` é o atalho que combina polos + veredito.

**Equação de diferença** (`equacao_diferenca`):

```text
y[n] = Σ b_k·x[n-k] − Σ a_k·y[n-k],  a0 = 1
```

Coeficientes com 6 dígitos significativos; termos desprezíveis (`< 1e-15`) são omitidos.

**Fatoração** (`fatorar_cadeia`): usa `sympy` para montar
`H(z) = g·Π(1 − z_i·z^-1) / Π(1 − p_j·z^-1)` e lista zeros e polos.

**Resposta ao impulso** (`resposta_impulso`):

- cadeias só FIR: comprimento exato
  `N = Σ len(b_i) − (n_camadas − 1)`;
- cadeias com IIR: parte de 64 amostras e cresce até que
  `|h[k]| < 1e-6 · max|h|` por 32 amostras consecutivas, ou até 20 000 amostras;
- alimenta um impulso unitário na **mesma** `ProcessadorCadeia`, não nos coeficientes
  combinados;
- se a resposta não convergir, devolve `divergiu=True` e uma mensagem.

**Resposta em frequência** (`resposta_frequencia`): `signal.freqz(b, a, worN=4096,
fs=fs)` e `20·log10(|H|)`.

**JSON de filtros** (`salvar_conjunto_filtros` / `carregar_conjunto_filtros`):

- `versao_schema`, `taxa_amostragem_hz`, `sensores`;
- cada sensor tem `nome` e `camadas`;
- cada camada tem `algoritmo`, `tipo`, `parametros` e `coeficientes`;
- `coeficientes.formato` é `sos`, `tf` ou `sem_coeficientes`;
- camadas vazias não são exportadas.

A mediana **não** participa de `coeficientes_combinados`, `resposta_impulso`,
`resposta_frequencia`, `polos_cadeia` ou `zeros_cadeia`; a UI mostra um aviso quando a
cadeia contém mediana.

## 8. Serviços e concorrência

### 8.1 `ColetaWorker` (`servicos/coleta.py`)

É uma `QThread` com os sinais:

| Sinal | Quando |
|---|---|
| `cabecalho_recebido(object)` | cabeçalho da fonte validado |
| `base_iniciada(object)` | cabeçalho interno criado e base pronta |
| `erro(str)` | falha de rede/domínio |
| `erro_protocolo(str)` | violação de protocolo |
| `conexao_perdida(str)` | fonte fechou o socket |
| `falha_configuracao(str)` | não foi possível criar a base |
| `aviso_tamanho(int)` | base em 90% de 2 GiB |
| `limite_atingido()` | base em 100% de 2 GiB |
| `buffer_atualizado()` | há amostras novas para desenhar |
| `finalizado(bool, int)` | coleta encerrada; `(manteve, total)` |

Fluxo de `run()`:

1. `_conectar()` abre o socket com timeout.
2. `_ler_cabecalho()` acumula bytes até `\n\n` e chama `parse_cabecalho`; respeita
   `TIMEOUT_CABECALHO_S` (10 s).
3. Emite `cabecalho_recebido`.
4. `_laco_coleta()`:
   - processa configuração pendente (`_processar_configuracao`);
   - lê bytes do socket (timeout de 200 ms para permitir checar parada);
   - separa mensagens com `AcumuladorMensagens`;
   - `_processar_mensagem` rejeita um segundo cabeçalho e chama `parse_lote`;
   - `_receber_lote` grava no `EscritorSQLite` (ou guarda em `_pendentes` antes da
     base existir), atualiza `_proximo_n`, alimenta o buffer de exibição e verifica o
     limite de 2 GiB;
   - emite `buffer_atualizado` no máximo a cada `ATUALIZACAO_GRAFICOS_MS`.
5. No `finally`, finaliza ou descarta a base conforme a decisão do usuário e emite
   `finalizado`.

Threads e travas:

- `_lock` (`RLock`) protege estado compartilhado com a UI (`_buffer`, `_pendentes`,
  `_decisao`, `_escritor`, etc.);
- `ler_ultimas()` copia blocos do buffer sob trava;
- a escrita SQLite acontece **somente** nesta thread;
- se a conexão cair ou houver erro de protocolo depois de a base existir, o worker
  espera `_decisao` (manter/descartar). A UI responde com `definir_decisao`.

### 8.2 `SessaoColeta` (`servicos/sessao.py`)

É um `QObject` que mantém:

- `_estado`: `EstadoColeta`;
- `_worker`: `ColetaWorker` ativo;
- `_base`: `Base` ativa;
- `_leitor`: `LeitorSQLite` da base ativa;
- `_cadeias`: `dict[sensor, CadeiaFiltros]`.

Sinais: `estado_alterado`, `base_alterada`, `cadeias_alteradas`, `erro`, `aviso`,
`aviso_tamanho`, `decisao_solicitada`, `cabecalho_fonte_recebido`,
`coleta_finalizada`.

Transições principais:

```text
Desconectado
  -> conectar() -> Conectando
  -> TCP ok -> Aguardando cabeçalho
  -> cabeçalho válido -> Aguardando nome
  -> configurar_base()/base_iniciada -> Coletando
  -> Desconectar/queda/limite -> Finalizando
  -> finalizado -> Desconectado
```

A sessão também:

- valida IP/porta (`validar_endereco`) com `ipaddress` e faixa 1–65535;
- abre bases internas/importadas e fecha a base anterior;
- promove base importada a interna (`salvar_base_importada`);
- exclui bases (não permite excluir a aberta);
- aplica um `ConjuntoFiltros` importado com mapeamento de sensores;
- limpa temporários e bases incompletas na inicialização.

### 8.3 `servicos/tarefas.py`

- `SinaisTarefa` emite `concluida`, `falhou`, `progresso` e `cancelada`;
- `Tarefa` é um `QRunnable` que executa uma função e converte exceções em `falhou`;
- `executar(funcao, *args)` agenda no `QThreadPool.globalInstance()`;
- `executar_com_progresso` devolve também um `threading.Event` de cancelamento;
- `calcular_espectro` aplica janela Hann e FFT unilateral; exige pelo menos 256
  amostras;
- `decimar` reduz para no máximo 5 000 pontos;
- `tarefa_impulso`, `tarefa_resposta_frequencia` e `tarefa_fatorar` são wrappers.

Hoje a UI usa `executar`/`Tarefa` diretamente para FFT, impulso, resposta em frequência,
fatoração, exportação e importação.

## 9. Interface

### 9.1 Janela principal (`ui/janela_principal.py`)

É a orquestradora da UI. Estado relevante:

- `_sensor_ativo`: nome do sensor selecionado;
- `_processado`: quantas amostras já passaram pelo processador;
- `_saidas`: buffers de saída filtrada por sensor;
- `_processadores`: `ProcessadorCadeia` por sensor;
- `_posicao_nav`: posição da janela em bases abertas do disco;
- `_forcar_desenho`: força redesenho mesmo sem amostras novas.

O timer `_tick` roda a 10 Hz:

1. `_processar_novos()`: lê as amostras novas do worker e aplica a cadeia de cada
   sensor;
2. `_atualizar_paineis_tempo()`: desenha `T_E` e `T_S` (com decimação se a janela for
   grande);
3. `_atualizar_status()`.

`_janela_bruta` lê do buffer do worker durante a coleta ou do `LeitorSQLite` quando a
base é do disco. `_janela_filtrada` faz o mesmo para a saída filtrada; em base do disco,
processa um prefixo de 2048 amostras (`WARMUP_FILTRO_AMOSTRAS`) e devolve só a janela.

### 9.2 Barra de ferramentas (`ui/barra_ferramentas.py`)

Emite sinais; não contém regra de negócio. Controla:

- botões **Dados** e **Filtros**;
- dropdown de sensor;
- seis toggles de gráfico;
- IP/porta;
- **Conectar**/**Desconectar**;
- **Info**, **+ Filtro**, **R_i**, **E_d**.

`definir_sem_base`, `definir_sensores`, `definir_conectado` e `definir_toggle` ajustam
estado visual sem emitir sinais indevidos (`blockSignals`).

### 9.3 Grade de painéis (`ui/grade_paineis.py`)

A grade é uma árvore binária:

- `_Folha` contém um `PainelGrafico`;
- `_Divisao` contém um `QSplitter` e dois filhos;
- `adicionar` escolhe a folha de maior área (empate por `y`, depois `x`) e a divide;
- com um único painel, o corte é vertical no `QSplitter` (empilha);
- com vários, se o alvo é mais largo que alto, o corte é horizontal no `QSplitter`
  (lado a lado); caso contrário, empilha;
- `remover` substitui o pai pelo irmão;
- `substituir_superior_esquerdo` é a salvaguarda para o limite de 6 painéis;
- `limpar` remove todos.

O layout não é persistido entre sessões.

### 9.4 Painel de gráfico (`ui/painel_grafico.py`)

Um painel pertence a um único `TipoGrafico`. Tem:

- título, campo de janela (`W`), checkbox **Auto**, botão **Pausar/Retomar** e botão
  **Calcular/Atualizar**;
- `QStackedWidget` com uma página de mensagem e uma página de gráfico;
- para `RESPOSTA_FREQ`, um `QTabWidget` com duas abas: resposta em frequência e polos/
  zeros;
- slider de navegação, visível apenas em bases abertas do disco.

Métodos de desenho:

- `atualizar_tempo(x, y, ...)`: série no tempo; eixo Y expande com
  `faixa_expandida` e nunca encolhe durante a sessão;
- `atualizar_espectro(freq, dB)`;
- `atualizar_impulso(valores, veredito)`;
- `atualizar_resposta_freq(freq, dB)`;
- `atualizar_polos_zeros(zeros, polos, estabilidade)`: círculo unitário, zeros com
  `QScatterSeries` e polos desenhados como dois segmentos em `x`.

`marcar_desatualizado` mostra o aviso de resultado antigo após editar a cadeia.

### 9.5 Painel de filtros (`ui/painel_filtros.py`)

- Exibe os cartões do sensor ativo, na ordem da cadeia.
- `adicionar_camada` cria o cartão e emite `cadeia_mudou`.
- `_ContainerCartoes` aceita drop; `receber_solta` calcula o índice de destino a partir
  da posição `y`; `reordenar` move cartão e camada.
- `camadas_para_processamento` devolve as camadas efetivas; cartões inválidos usam a
  última configuração válida.
- `tem_erros`/`mensagens_erro` são usados antes de exportar.

### 9.6 Cartão de filtro (`ui/cartao_filtro.py`)

- Constrói os campos uma vez e mostra/oculta conforme `MetaAlgoritmo` e `TipoFiltro`.
- `_ler_camada` copia os widgets para `CamadaFiltro.tipo` e `.parametros`.
- `_ao_editar` valida, projeta coeficientes (`projetar`) e atualiza a borda:
  - válido: borda cinza;
  - inválido: borda vermelha e mensagem no cartão.
- `camada_para_processamento` devolve `self.camada` se válida, senão
  `_ultima_valida` (cópia).
- O cabeçalho `_CabecalhoArrasto` inicia o `QDrag` com o índice do cartão.

Campos por algoritmo:

- tipo (LP/HP/BP/BS) apenas para Butterworth/Chebyshev;
- ordem/ripple/atenuação conforme o algoritmo;
- frequência baixa/alta conforme o tipo;
- janela para média móvel/mediana;
- frequência de corte e alfa (somente leitura) para EMA;
- duração da janela em segundos para média móvel/mediana.

### 9.7 Diálogos (`ui/dialogos/`)

| Arquivo | Diálogo |
|---|---|
| `dados.py` | popup Dados (abrir/exportar/importar/criar/salvar/excluir) |
| `abrir.py` | tabela de bases internas |
| `unidades.py` | unidades opcionais por sensor |
| `nome.py` | nome da base com validação e repetição |
| `novo_filtro.py` | escolha do algoritmo |
| `equacao.py` | equação, copiar, fatorar |
| `info.py` | metadados do cabeçalho |
| `importacao.py` | mapeamento de sensores do JSON de filtros |
| `erros.py` | erro/aviso/confirmação padrão |
| `exclusao.py` | confirmação em duas etapas |
| `progresso.py` | progresso de importação/exportação |

## 10. Fluxos ponta a ponta

### 10.1 Coleta e criação de base

```text
Usuário informa IP/porta
  -> BarraFerramentas.conectar_solicitado
  -> JanelaPrincipal._conectar
  -> SessaoColeta.conectar
  -> ColetaWorker.start
  -> socket + AcumuladorMensagens
  -> parse_cabecalho
  -> cabecalho_recebido
  -> UnidadesDialog + pedir_nome_base
  -> SessaoColeta.configurar_base
  -> ColetaWorker._criar_base
  -> EscritorSQLite.criar
  -> base_iniciada
  -> estado Coletando
```

### 10.2 Desenho em tempo real

```text
ColetaWorker._receber_lote
  -> EscritorSQLite.inserir
  -> _adicionar_buffer
  -> buffer_atualizado (no máximo 10 Hz)
  -> JanelaPrincipal._tick (QTimer 100 ms)
  -> _processar_novos
  -> ProcessadorCadeia.processar
  -> _adicionar_saida
  -> _atualizar_paineis_tempo
  -> PainelGrafico.atualizar_tempo
```

### 10.3 Finalização

```text
Desconectar / queda / limite
  -> ColetaWorker.solicitar_parada
  -> commit final
  -> salvar cabeçalho com n_amostras
  -> renomear dados.sqlite.tmp -> dados.sqlite
  -> finalizado
  -> SessaoColeta._ao_finalizado
  -> abre LeitorSQLite e publica base_alterada
```

### 10.4 Análise sob demanda

```text
Clique em Calcular/R_i/E_d
  -> JanelaPrincipal._ao_atualizar_painel / _mostrar_equacao / _solicitar_impulso
  -> tarefas.executar/Tarefa no QThreadPool
  -> core.filtros.cadeia
  -> sinal concluida
  -> callback _aplicar_* (verifica se o painel/sensor ainda é o mesmo)
  -> PainelGrafico
```

## 11. Constantes e configuração

Todas as constantes de comportamento estão em `src/infra/constantes.py` e refletem
`plan/specs/arquitetura.md`, seção 8. As mais usadas:

| Constante | Valor | Uso |
|---|---|---|
| `TAXA_AMOSTRAGEM_MAX_HZ` | 2000 | validação do cabeçalho |
| `TAMANHO_MAX_BASE_BYTES` | 2 GiB | aviso/parada da coleta |
| `LIMIAR_AVISO_TAMANHO` | 0.90 | aviso de 90% |
| `INTERVALO_COMMIT_S` | 2.0 | commit SQLite |
| `COMMIT_MAX_AMOSTRAS` | 200 000 | commit forçado |
| `ATUALIZACAO_GRAFICOS_MS` | 100 | timer da UI |
| `JANELA_EXIBICAO_PADRAO` | 256 | janela padrão |
| `JANELA_EXIBICAO_MIN/MAX` | 16 / 100 000 | limites da janela |
| `LIMITE_DECIMACAO` | 10 000 | acima disso, desenho lento |
| `PONTOS_DECIMADOS` | 5 000 | pontos após decimação |
| `DESCARTE_BUFFER_PENDENTE_S` | 30 | buffer antes da base |
| `TIMEOUT_CABECALHO_S` | 10 | espera do cabeçalho |
| `TIMEOUT_SOCKET_S` | 0.2 | timeout de leitura |
| `MAX_PAINEIS` | 6 | limite de painéis |
| `WARMUP_FILTRO_AMOSTRAS` | 2048 | aquecimento em base salva |
| `IMPULSO_MAX_AMOSTRAS` | 20 000 | limite do impulso |
| `FFT_MIN_AMOSTRAS` | 256 | mínimo para espectro |
| `FFT_PONTOS_RESPOSTA` | 4096 | pontos de `freqz` |
| `TAMANHO_MAX_CABECALHO_BYTES` | 1 MiB | framing do cabeçalho |
| `TAMANHO_MAX_MENSAGEM_BYTES` | 64 MiB | framing dos lotes |
| `TOLERANCIA_ESTABILIDADE` | 1e-12 | veredito BIBO |

## 12. Erros e logging

- `core/erros.py` define `ErroKna` e derivadas: protocolo, cabeçalho, lote, rede, base,
  nome de base, filtro, importação, exportação, limite.
- Erros esperados carregam mensagem em PT-BR; a UI decide o diálogo.
- `infra/log.py` configura `RotatingFileHandler` em `logs/app.log` (5 MB × 3) e um
  handler de console.
- `instalar_excepthooks` cobre a thread principal e `threading.excepthook`; exceções não
  tratadas são logadas com traceback e mostradas em um `QMessageBox` com o caminho do
  log.
- `ui/dialogos/erros.py` mostra erro com botão **Abrir log**.

## 13. Testes

A suíte atual cobre principalmente o núcleo:

| Arquivo | Cobre |
|---|---|
| `tests/test_framing.py` | delimitador, JSON indentado, mensagens coladas, `\n\n` acidental, limite sem delimitador |
| `tests/test_mensagens.py` | cabeçalho válido/inválido, fs máxima, nomes repetidos, min/max, lotes e tipos |
| `tests/test_cabecalho.py` | colunas únicas, salvar/carregar, roundtrip, cabeçalho inválido |
| `tests/test_repositorio.py` | criação/finalização, leitura por intervalo, descarte, somente leitura |
| `tests/test_exportacao_importacao.py` | exportar/importar, unidades, importação inválida |
| `tests/test_filtros_projeto.py` | Butterworth/Chebyshev contra scipy, média móvel, EMA, validação do cartão |
| `tests/test_streaming.py` | SOS vs `sosfilt`, EMA vs `lfilter`, média móvel, mediana, reset |
| `tests/test_cadeia.py` | coeficientes combinados, equação/fatoração, impulso/estabilidade, resposta em frequência, JSON de filtros |
| `tests/test_grade_paineis.py` | divisão/remoção e substituição do painel superior esquerdo |
| `tests/test_ui_smoke.py` | abertura da janela principal |

Lacunas conhecidas: `servicos/coleta.py`, `servicos/sessao.py`, `servicos/tarefas.py`,
`core/persistencia/registro.py`, cancelamento de exportação/importação, timeout de
cabeçalho, reconexão e fluxo completo de UI.

## 14. Dívidas técnicas e armadilhas

Estas observações são de leitura do código; nenhuma foi corrigida nesta documentação.

1. **Importação carrega o JSON inteiro em memória**
   (`core/persistencia/importacao.py`, `importar_base_json`). Para bases grandes, o pico
   de RAM é proporcional ao arquivo. A exportação é streaming; a importação não é.
2. **`_ProcessadorTF` é O(N) por amostra** (`core/filtros/streaming.py`,
   `_ProcessadorTF.processar_amostra`): `insert(0, ...)`/`pop()` em lista. Janelas FIR
   grandes (até 100 000) ficam caras.
3. **Mediana é O(N log N) por amostra** (`_ProcessadorMediana`): `statistics.median` a
   cada amostra. Janelas ímpares grandes podem ser proibitivas em 2000 Hz.
4. **Processamento na thread da UI** (`ui/janela_principal.py`, `_processar_novos`
   chamado por `_tick`): cadeias pesadas podem travar a interface, contrariando o
   princípio de não bloquear a GUI. FFT/impulso/resposta já usam pool.
5. **Limite de framing** (`core/protocolo/framing.py`, `proxima`): o tamanho máximo só é
   verificado quando não há delimitador. Uma mensagem única maior que o limite, mas
   terminada em `\n\n`, é aceita. O teste cobre só o caso sem delimitador.
6. **Espera de decisão sem timeout** (`servicos/coleta.py`, `run`): se a UI não chamar
   `definir_decisao`, a thread fica bloqueada.
7. **Timeout de parada** (`servicos/sessao.py`, `desconectar`): se o worker não terminar
   em 10 s, o estado fica `FINALIZANDO` e o worker continua referenciado.
8. **Origem do tempo com buffer descartado** (`servicos/coleta.py`,
   `_receber_lote`/`_criar_base`): o buffer pré-base é descartado a cada 30 s, mas
   `_proximo_n` começa em `len(pendentes)`. O eixo pode não corresponder exatamente a
   `t = n/fs` desde o cabeçalho; confirmar a intenção.
9. **Import duplicado** em `ui/graficos/util.py` (linhas 10–11) e comentário residual.
10. **Constante de nome de arquivo** em `servicos/sessao.py` (`"cabecalho.json"` em vez
    de `ARQUIVO_CABECALHO`).
11. **Tipo de retorno impreciso** em `core/persistencia/registro.py`
    (`tuple[Path, object]` em vez de `tuple[Path, Cabecalho]`).
12. **Nome enganoso** em `ui/grade_paineis.py`: a variável `horizontal` corresponde a
    “empilhar” (splitter vertical), embora o comportamento esteja correto.
13. **Documentação desatualizada**: `plan/specs/arquitetura.md` cita
    `src/kna_filter_sensor/` e `python -m kna_filter_sensor`, que não existem. A tabela de
    estado de `plan/plano.md` foi atualizada nesta rodada; o restante do plano continua
    válido.

## 15. Receitas de extensão

### Adicionar um algoritmo de filtro

1. Acrescente uma `MetaAlgoritmo` em `core/filtros/catalogo.py` (`ALGORITMOS`).
2. Defina defaults em `parametros_padrao` e validações em `validar_camada`.
3. Implemente o projeto em `core/filtros/projeto.py` (`projetar`).
4. Implemente o processador em `core/filtros/streaming.py` (`_criar_processador`).
5. Se for linear, ajuste `camadas_lineares`, `tf_da_camada` e os cálculos em
   `core/filtros/cadeia.py`.
6. O cartão em `ui/cartao_filtro.py` usa `MetaAlgoritmo`; normalmente basta adicionar
   campos/visibilidade.
7. Adicione testes em `tests/test_filtros_projeto.py`, `tests/test_streaming.py` e, se
   aplicável, `tests/test_cadeia.py`.
8. Atualize `plan/specs/filtros.md`.

### Adicionar um tipo de gráfico

1. Adicione o valor em `TipoGrafico` (`core/modelo.py`) e o rótulo.
2. Adicione o toggle em `ui/barra_ferramentas.py` (o loop percorre `TipoGrafico`).
3. Crie o painel/conteúdo em `ui/painel_grafico.py`.
4. Trate o novo tipo em `JanelaPrincipal._ao_atualizar_painel`,
   `_inicializar_painel`, `_ao_janela_alterada`, `_atualizar_navegacao` e
   `_atualizar_paineis_tempo`, conforme o caso.
5. Ajuste `MAX_PAINEIS`/regra de grade, se necessário.
6. Atualize `plan/specs/ui.md` e os mocks.

### Alterar o protocolo

1. Comece por `core/protocolo/framing.py` e `core/protocolo/mensagens.py`.
2. Atualize `ColetaWorker` (`servicos/coleta.py`) se a sequência de conexão mudar.
3. Atualize os testes de framing/mensagens.
4. Atualize `plan/specs/protocolo.md` e o `README.md` (seção 3), que é o contrato lido
   por quem implementa a fonte.

### Alterar a persistência

1. `cabecalho.py` para metadados e nomes de coluna.
2. `repositorio.py` para esquema/escrita/leitura.
3. `exportacao.py`/`importacao.py` para o formato externo.
4. `registro.py` para listagem/exclusão.
5. Atualize `plan/specs/persistencia.md` e os testes correspondentes.

## 16. Glossário

| Termo | Significado |
|---|---|
| **base** | uma sessão de coleta ou importação salva; pasta com cabeçalho + SQLite |
| **efêmera** | base importada ainda não salva, em `.temporarios/` |
| **cabeçalho** | metadados da base: nome, fs, sensores, unidades, origem |
| **lote** | lista JSON de amostras enviada pela fonte |
| **framing** | separação de mensagens pelo delimitador `\n\n` |
| **camada** | um filtro da cadeia |
| **cadeia** | cascata em série de camadas de um sensor |
| **SOS** | second-order sections; forma numérica dos IIR |
| **TF** | transfer function `(b, a)` |
| **BIBO** | bounded-input, bounded-output; estabilidade pelos polos |
| **aquecimento** | prefixo processado e descartado para reduzir transiente em base salva |

## 17. Referências

- `README.md` — uso, execução e protocolo para a fonte.
- `AGENTS.md` — estado atual e orientações a agentes.
- `plan/plano.md` — visão geral do planejamento.
- `plan/specs/arquitetura.md` — princípios, módulos, threads, constantes.
- `plan/specs/protocolo.md` — contrato TCP detalhado.
- `plan/specs/persistencia.md` — formatos e ciclo de vida das bases.
- `plan/specs/filtros.md` — algoritmos, projeto, streaming e análises.
- `plan/specs/ui.md` — barra, painéis, cartões e diálogos.
- `plan/main.md` e `plan/mocap/specs.md` — requisitos originais (registro histórico).
