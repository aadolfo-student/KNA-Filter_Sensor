# KNA Filter Sensor

## 1. Sobre o projeto

O **KNA Filter Sensor** é um aplicativo desktop para **análise e projeto de filtros
digitais** aplicados a leituras de sensores eletrônicos. Ele recebe dados de um
embarcado ou simulador **externo** por TCP, armazena cada coleta em uma base local e
permite visualizar e processar os sinais.

Principais recursos:

- leitura em tempo real de uma fonte TCP (um embarcado ou um simulador externo);
- armazenamento local em `arquivos/<nome>/cabecalho.json` + `dados.sqlite`;
- gráficos do sinal de entrada e da saída filtrada no domínio do tempo;
- espectros (Transformada Z na circunferência unitária, via FFT);
- cadeia de filtros por sensor, reordenável, com Butterworth, Chebyshev I, Chebyshev II,
  média móvel, mediana e EMA;
- equação de diferença da cadeia, resposta ao impulso, veredito de estabilidade (BIBO),
  resposta em frequência e mapa de polos/zeros;
- exportação/importação de bases em JSON colunar e de conjuntos de filtros em JSON.

**Stack:** Python 3.13+ (alvo recomendado: 3.14), PySide6 + Qt Charts, `numpy`, `scipy`,
`sympy`, JSON e SQLite. A interface está em **português do Brasil**. O projeto foi
planejado para Linux e Windows.

**Fora de escopo desta versão:** simulador embutido, mais de uma fonte simultânea,
edição dos dados coletados, persistência automática das cadeias de filtros na base,
empacotamento executável e internacionalização.

O planejamento completo está em `plan/`. As especificações técnicas em `plan/specs/`
prevalecem em caso de divergência. Para uma leitura guiada do código, consulte
`plan/docs.md`; para orientações a agentes, `AGENTS.md`.

## 2. Como executar

### Pré-requisitos

- Python **3.13 ou superior** (`pyproject.toml` exige `>=3.13`; o plano usa 3.14).
- Um ambiente com Qt/PySide6 disponível. Em Linux, dependências gráficas do Qt podem
  ser necessárias; em Windows, o PySide6 já traz as DLLs usuais.
- `arquivos/` e `logs/` são criados automaticamente na primeira execução.

### Instalação recomendada

Na raiz do repositório:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

O extra `dev` instala `pytest` e `pytest-qt`.

### Executar

Com o ambiente ativado e o pacote instalado em modo editável:

```bash
kna-filter-sensor
```

Alternativas sem usar o console script:

```bash
PYTHONPATH=src python -m app       # Linux/macOS
python src/__main__.py             # a partir da raiz do repositório
```

> **Atenção:** o comando `python -m kna_filter_sensor` citado em
> `plan/specs/arquitetura.md` **não existe** nesta implementação: o código está em
> `src/app.py` e nos pacotes `core`, `infra`, `servicos` e `ui` dentro de `src/`.
> Use uma das formas acima.

### Executar os testes

```bash
pytest -q
# ou um arquivo específico
pytest -q tests/test_framing.py
```

Os testes de UI usam `pytest-qt`. Em ambientes sem tela, o `tests/conftest.py` já define
`QT_QPA_PLATFORM=offscreen`.

### Onde ficam os arquivos

| Caminho | Conteúdo |
|---|---|
| `arquivos/<nome>/cabecalho.json` | metadados da base (sensores, fs, unidades, origem) |
| `arquivos/<nome>/dados.sqlite` | dados da base finalizada |
| `arquivos/<nome>/dados.sqlite.tmp` | dados durante a coleta; removido/renomeado ao finalizar |
| `arquivos/.temporarios/<uuid>/` | base importada ainda não salva |
| `logs/app.log` | log rotativo (5 MB × 3 arquivos) |

A raiz do projeto é o diretório que contém `pyproject.toml`. O aplicativo não usa
diretórios XDG/AppData nesta versão.

### Problemas comuns

- **Erro ao abrir a janela / plugin Qt:** verifique a instalação do PySide6 e as
  bibliotecas gráficas do sistema. Para testes sem tela, use `QT_QPA_PLATFORM=offscreen`.
- **Nenhuma base aparece:** confirme que `arquivos/<nome>/` contém `cabecalho.json` e
  `dados.sqlite` válidos. Bases com apenas `dados.sqlite.tmp` são consideradas
  incompletas e removidas na inicialização.
- **Erro inesperado:** consulte `logs/app.log`; os diálogos de erro também oferecem o
  botão **Abrir log**.

## 3. Protocolo de comunicação

Esta seção é destinada a quem for implementar o **embarcado** ou o **simulador** que
fornecerá dados ao aplicativo. O aplicativo é sempre o **cliente TCP**; a fonte é o
**servidor** que escuta em um IP/porta.

### 3.1 Transporte e papéis

- TCP/IP, IPv4 ou IPv6, em porta escolhida pela fonte.
- O usuário informa IP e porta na barra de ferramentas e clica em **Conectar**.
- O fluxo é contínuo, codificado em **UTF-8**.
- Apenas **uma fonte** pode estar conectada por vez.
- Não há simulador embutido: a fonte é responsabilidade do usuário.

### 3.2 Enquadramento (framing)

Toda mensagem — o cabeçalho e cada lote — termina com o delimitador:

```text
\n\n
```

Ou seja, dois bytes `0x0A 0x0A`. Não há prefixo de tamanho, número de versão nem campo
`tipo`.

Regras:

- O JSON pode ser compacto ou indentado; espaços e quebras de linha simples são aceitos.
- Evite linhas em branco **dentro** do JSON. Se um `\n\n` acidental aparecer no meio de
  um JSON ainda incompleto, o aplicativo não descarta o trecho: ele espera mais bytes e
  tenta novamente até o JSON ficar válido.
- Limites: cabeçalho até **1 MiB**; cada lote até **64 MiB**. Ultrapassar o limite
  encerra a conexão com erro de protocolo.
- Mensagens não são numeradas e não há confirmação (ACK). A ordem dos lotes é a ordem
  dos dados.

### 3.3 Sequência da conexão

1. A fonte aceita a conexão TCP.
2. A fonte envia **um único cabeçalho JSON**, terminado em `\n\n`.
3. A fonte passa a enviar **lotes JSON**, cada um terminado em `\n\n`.
4. A coleta termina quando a fonte fecha o socket ou quando o usuário clica em
   **Desconectar**. Não existe mensagem de fim de coleta.
5. Se a fonte reconectar, ela deve enviar o cabeçalho novamente. Cada conexão é uma
   nova sessão/base.

O aplicativo aguarda o cabeçalho por no máximo **10 segundos**. Se ele não chegar, a
conexão é encerrada com erro.

### 3.4 Cabeçalho

Exemplo:

```json
{
  "taxa_amostragem_hz": 1000.0,
  "sensores": [
    {"nome": "accel_x", "min": -16.0, "max": 16.0, "exemplo": -0.021},
    {"nome": "adc_bruto", "min": 0, "max": 4095, "exemplo": 2048}
  ]
}
```

Campos:

| Campo | Regra |
|---|---|
| `taxa_amostragem_hz` | número finito `> 0` e `<= 2000`. Acima de 2000 Hz a conexão é recusada. |
| `sensores` | lista não vazia de objetos. |
| `sensores[].nome` | string não vazia, até 64 caracteres, sem caracteres de controle e única no cabeçalho. |
| `sensores[].min` / `max` | números finitos com `min < max`; usados como referência do eixo Y. |
| `sensores[].exemplo` | número (não booleano) que define o tipo do sensor. |

O **tipo do sensor** é inferido do `exemplo`:

- exemplo inteiro JSON, sem parte fracionária → `INTEGER` (ex.: ADC);
- exemplo com parte fracionária → `REAL` (ponto flutuante).

Não existe campo textual de tipo. A unidade de medida também não vem da fonte: o
usuário a informa (opcionalmente) no diálogo de criação da base.

Erros de cabeçalho encerram a conexão, não criam base e são registrados no log.

### 3.5 Lotes de amostras

Depois do cabeçalho, cada mensagem é uma **lista JSON de objetos**, em ordem
cronológica:

```json
[
  {"accel_x": -0.021, "adc_bruto": 2048},
  {"accel_x": 0.004, "adc_bruto": 2050},
  {"accel_x": 0.011, "adc_bruto": 2051}
]
```

Regras:

- Cada objeto deve conter **exatamente** as chaves do cabeçalho: nem faltando, nem
  sobrando.
- `INTEGER` aceita inteiro; um float com parte fracionária é rejeitado. Um float sem
  parte fracionária (ex.: `2.0`) é convertido para inteiro.
- `REAL` aceita inteiro ou float; o valor é convertido para float.
- `null`, string, lista, objeto ou booleano como valor de amostra são erro de protocolo.
- A lista pode ter qualquer tamanho `>= 1`, respeitando o limite de 64 MiB por mensagem.
- A ordem das chaves no objeto é irrelevante; a ordem dos objetos é a ordem das amostras.
- Não há contador de sequência, carimbo de tempo, número de lacunas nem confirmação. A
  fonte deve garantir que a ordem enviada é a ordem coletada.
- A quantidade de amostras por lote pode variar livremente.

### 3.6 Tempo das amostras

O aplicativo não usa relógio de parede. Para cada base:

- `n` é o índice global da amostra, começando em **0** na primeira amostra recebida
  após o cabeçalho;
- o tempo é `t(n) = n / taxa_amostragem_hz` (segundos);
- o instante `t = 0` corresponde à recepção do cabeçalho.

Enquanto o usuário escolhe unidades e nome da base, as amostras ficam em memória. Esse
buffer é descartado a cada **30 segundos**; somente o trecho desde o último descarte é
aproveitado. O diálogo informa esse comportamento.

### 3.7 Erros e encerramento

| Situação | Comportamento |
|---|---|
| Cabeçalho inválido | diálogo de erro, conexão encerrada, nenhuma base criada |
| Segundo cabeçalho na mesma conexão | erro de protocolo e encerramento |
| Lote inválido | erro de protocolo; o aplicativo pergunta se mantém ou descarta os dados já coletados |
| Sensores divergentes no meio da coleta | tratado como outra fonte; pergunta manter/descartar |
| Queda de conexão | pergunta ao usuário se mantém (finaliza a base) ou descarta |
| Base atinge 90% de 2 GiB | aviso ao usuário |
| Base atinge 2 GiB | coleta interrompida e base finalizada |
| Fonte fecha o socket | fim normal da coleta, com a pergunta manter/descartar |

Se o processo do aplicativo cair durante a coleta, a base em construção
(`dados.sqlite.tmp`) é descartada na próxima inicialização.

### 3.8 Exemplo mínimo de fonte em Python

O exemplo abaixo é apenas ilustrativo; ele não faz parte do aplicativo.

```python
import json
import socket
import time

HOST = "0.0.0.0"
PORTA = 5000
FS = 100.0

cabecalho = {
    "taxa_amostragem_hz": FS,
    "sensores": [
        {"nome": "accel_x", "min": -16.0, "max": 16.0, "exemplo": -0.021},
        {"nome": "adc_bruto", "min": 0, "max": 4095, "exemplo": 2048},
    ],
}

def enviar(conexao, objeto):
    conexao.sendall((json.dumps(objeto) + "\n\n").encode("utf-8"))

with socket.create_server((HOST, PORTA)) as servidor:
    print(f"aguardando conexão em {HOST}:{PORTA}")
    conexao, endereco = servidor.accept()
    print("conectado:", endereco)
    with conexao:
        enviar(conexao, cabecalho)
        for inicio in range(0, 10_000, 10):
            lote = [
                {"accel_x": 0.01 * i, "adc_bruto": 2000 + i % 100}
                for i in range(inicio, inicio + 10)
            ]
            enviar(conexao, lote)
            time.sleep(10 / FS)  # cadência aproximada da taxa de amostragem
```

Checklist para a fonte:

1. Escutar em um IP/porta acessível ao aplicativo.
2. Enviar o cabeçalho uma única vez por conexão, terminado em `\n\n`.
3. Enviar lotes com exatamente as chaves declaradas, em ordem cronológica.
4. Fechar o socket para encerrar a coleta; ao reconectar, reenviar o cabeçalho.
5. Não inserir linhas em branco dentro do JSON e respeitar os limites de tamanho.

## 4. Funções básicas da aplicação

### 4.1 Fluxo típico

1. Informe **IP** e **porta** na barra e clique em **Conectar** (ou use
   **Dados → Criar nova base**).
2. Ao receber o cabeçalho, informe as **unidades** dos sensores (opcional) e o **nome da
   base**. O nome precisa ser único e válido.
3. A coleta começa. A barra de status mostra estado, sensor, `fs`, total de amostras e
   tamanho da base.
4. Escolha o sensor no dropdown. Todos os painéis e a cadeia de filtros seguem essa
   escolha.
5. Ative os gráficos pelos toggles e monte a cadeia de filtros no painel lateral.
6. Use **R_i** para a resposta ao impulso e **E_d** para a equação de diferença.
7. Clique em **Desconectar** para finalizar a base. Depois, exporte a base e/ou os
   filtros, se desejar.

### 4.2 Barra de ferramentas

| Controle | Função |
|---|---|
| **Dados** | abrir base interna, exportar, importar, criar nova base, salvar importada ou excluir |
| **Filtros** | importar/exportar o conjunto de filtros de todos os sensores |
| **Sensor** | escolhe o sensor ativo; os painéis e os cartões seguem a escolha |
| **`T_e`** | sinal de entrada no tempo |
| **`Z_e`** | espectro do sinal de entrada |
| **`T_s`** | sinal filtrado no tempo |
| **`Z_s`** | espectro do sinal filtrado |
| **`h[n]`** | resposta ao impulso da cadeia |
| **`\|H(f)\|`** | resposta em frequência e mapa de polos/zeros (duas abas) |
| **IP / porta** | endereço da fonte TCP |
| **Conectar / Desconectar** | inicia/encerra a coleta |
| **Info** | metadados do cabeçalho da base ativa |
| **+ Filtro** | adiciona uma camada à cadeia do sensor ativo |
| **R_i** | calcula e exibe a resposta ao impulso |
| **E_d** | calcula e exibe a equação de diferença |

### 4.3 Bases de dados

- **Criar nova base:** conecta a uma fonte e cria uma pasta em `arquivos/`.
- **Abrir base interna:** carrega uma base já finalizada para análise, sem coletar.
- **Exportar base ativa:** gera um JSON colunar com cabeçalho e dados.
- **Importar base externa:** valida um JSON e o abre como base **efêmera** em
  `arquivos/.temporarios/<uuid>/`.
- **Salvar base importada:** move a base efêmera para `arquivos/<nome>/`.
- **Excluir base:** exige confirmação em duas etapas; a segunda exige digitar o nome
  exato. A base aberta não pode ser excluída.

Uma base é uma sessão de coleta (ou uma importação salva). Os dados brutos são
imutáveis e os filtros **não** são gravados na base.

### 4.4 Gráficos

- Cada toggle adiciona um painel; desativar remove. Cada tipo aparece no máximo uma vez.
- O limite é de 6 painéis. A grade é dividida automaticamente conforme a ordem de
  ativação: o painel de maior área é dividido; com um único painel, o corte é
  horizontal.
- Cada painel tem janela de exibição (padrão 256 amostras, ajustável de 16 a 100 000).
- **Auto** acompanha a amostra mais recente; **Pausar** congela o desenho.
- A roda do mouse dá zoom horizontal e o arrasto desloca o eixo.
- Em bases abertas do disco, um slider navega pela base. A saída filtrada usa um
  aquecimento de 2048 amostras para reduzir o transiente.
- Espectros, impulso e resposta em frequência/polos são calculados **sob demanda**;
  após editar a cadeia, o resultado antigo é marcado como desatualizado.
- Os painéis de tempo atualizam a 10 Hz; acima de 10 000 pontos a atualização cai para
  2 Hz e os dados são decimados para 5 000 pontos desenhados.

### 4.5 Filtros

Cada sensor possui uma cadeia em **cascata (série)**. A ordem dos cartões, de cima para
baixo, é a ordem de processamento. Arraste os cartões para reordenar.

| Algoritmo | Tipo LP/HP/BP/BS | Parâmetros principais |
|---|---|---|
| Butterworth | sim | ordem 1–12, frequências de corte |
| Chebyshev I | sim | ordem, ripple (0,01–10 dB), frequências |
| Chebyshev II | sim | ordem, atenuação (0,01–200 dB), frequências |
| Média móvel | não | janela (1–100 000 amostras) |
| Mediana | não | janela ímpar (3–100 001 amostras) |
| EMA | não | frequência de corte; alfa calculado |

- Cartões inválidos ficam vermelhos e o processamento mantém a última configuração
  válida daquela camada.
- Editar, adicionar, remover ou reordenar reseta o estado da cadeia; a saída recomeça a
  partir das próximas amostras.
- A **mediana é não linear**. Ela continua filtrando o sinal, mas a equação de diferença,
  a resposta ao impulso e a resposta em frequência consideram apenas as camadas
  lineares, com aviso ao usuário.
- Filtros existem apenas em memória. Para guardá-los, exporte o JSON de filtros.

### 4.6 Análise da cadeia

- **E_d / Equação de diferença:** `y[n] = Σ b_k·x[n-k] − Σ a_k·y[n-k]`, com `a0 = 1`.
  O popup permite **Fatorar** com `sympy` e **Copiar** o texto.
- **R_i / Resposta ao impulso:** calculada pela mesma recorrência do processamento em
  streaming. Para cadeias só FIR, usa o comprimento exato; para IIR, cresce até o
  decaimento ou o limite de 20 000 amostras.
- **Estabilidade:** estável (BIBO) quando todos os polos estão dentro do círculo
  unitário. O veredito mostra o maior polo.
- **`|H(f)|`:** magnitude em dB de 0 a `fs/2`, calculada com `scipy.signal.freqz`.
- **Polos e zeros:** segunda aba do painel `|H(f)|`, com círculo unitário, zeros (`o`),
  polos (`x`) e o veredito de estabilidade.

### 4.7 Importação/exportação de filtros

- O JSON de filtros guarda `versao_schema`, a taxa de amostragem de projeto, os sensores
  e, por camada, algoritmo, tipo, parâmetros e coeficientes.
- Na importação, o usuário associa cada sensor do arquivo a um sensor da base ativa ou
  escolhe **Descartar**. Sensores sem correspondência são descartados; a interface
  avisa. Se o `fs` do arquivo diferir do `fs` da base, há um aviso, mas a importação é
  permitida.
- A importação substitui as cadeias atuais dos sensores mapeados, após confirmação.

### 4.8 Atalhos e log

| Atalho | Ação |
|---|---|
| `Ctrl+O` | abrir base interna |
| `Ctrl+E` | exportar base ativa |
| `Ctrl+I` | importar base externa |
| `Espaço` | pausar/retomar o painel em foco |

Erros inesperados são registrados em `logs/app.log` com data/hora, arquivo e linha. O
diálogo de erro oferece o botão **Abrir log**.

### 4.9 Limitações atuais

- A fonte precisa enviar o cabeçalho novamente a cada reconexão.
- A importação lê o JSON inteiro em memória; bases muito grandes podem exigir RAM
  proporcional ao arquivo.
- Cadeias com janelas muito grandes (média móvel/mediana) e taxas altas podem reduzir a
  fluidez da interface, pois o processamento incremental roda no ciclo de 10 Hz.
- Não há suporte a múltiplas fontes simultâneas nem a edição dos dados coletados.
