# Persistência e formatos — KNA Filter Sensor

> Requisitos de origem: `plan/mocap/specs.md` (seções "Dados e bases de dados" e "Filtro e
> arquivos de filtros"). Visão geral: `plan/plano.md`.

## 1. Princípios

1. Uma **base** = uma sessão de coleta (ou uma importação salva). Não há concatenação nem
   anexação de dados a uma base existente.
2. **Cabeçalho em JSON** (metadados) + **dados brutos em SQLite** (uma coluna por sensor).
3. Os dados **nunca** podem ser editados pelo usuário. "Editar" significa apenas aplicar filtros
   em memória para visualização.
4. Filtros **não** são gravados na base (persistência manual via exportação de filtros).
5. Uma base não pode receber dados de outra fonte/sessão.

## 2. Layout em disco

```text
arquivos/
├── <nome_da_base>/
│   ├── cabecalho.json
│   ├── dados.sqlite          # base finalizada
│   └── dados.sqlite.tmp      # somente durante a coleta
└── .temporarios/
    └── <uuid>/               # base importada ainda não salva
        ├── cabecalho.json
        └── dados.sqlite
```

- Raiz: pasta do projeto (`<raiz>/arquivos`).
- Nome do diretório = nome informado pelo usuário, sanitizado (seção 3).
- O diretório `.temporarios` é apagado na inicialização do aplicativo.
- Bases incompletas (diretório com `dados.sqlite.tmp` e sem `dados.sqlite`) são apagadas na
  inicialização, inclusive `cabecalho.json`.

## 3. Nome da base

- Tamanho: 1–80 caracteres.
- Permitidos: letras (Unicode), dígitos, espaço, `_`, `-`, `.` e parênteses.
- Proibidos: `<>:"/\|?*`, caracteres de controle e nomes reservados do Windows
  (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`).
- Espaços nas pontas e pontos finais são removidos.
- O nome exibido é o nome sanitizado; o `cabecalho.json` guarda o nome exibido.
- Duplicidade: comparação sem diferenciar maiúsculas/minúsculas no diretório; se existir, pedir
  outro nome ao usuário.

## 4. Cabeçalho interno (`cabecalho.json`)

```json
{
  "versao_schema": 1,
  "nome": "ensaio_motor_01",
  "criado_em": "2026-12-06T14:05:00-03:00",
  "app": {"nome": "KNA Filter Sensor", "versao": "0.1.0"},
  "origem": {"tipo": "tcp", "ip": "192.168.0.10", "porta": 5000},
  "taxa_amostragem_hz": 1000.0,
  "n_amostras": 600000,
  "sensores": [
    {
      "nome": "accel_x",
      "coluna": "s_accel_x",
      "min": -16.0,
      "max": 16.0,
      "unidade": "g",
      "tipo": "REAL",
      "exemplo": -0.021
    },
    {
      "nome": "adc_bruto",
      "coluna": "s_adc_bruto",
      "min": 0,
      "max": 4095,
      "unidade": null,
      "tipo": "INTEGER",
      "exemplo": 2048
    }
  ]
}
```

Regras:

- `versao_schema`: inteiro, começa em `1`.
- `taxa_amostragem_hz`: float > 0 e ≤ 2000.
- `n_amostras`: inteiro ≥ 0; atualizado ao finalizar a coleta.
- `unidade`: string ou `null` (definida pelo usuário; pode ficar vazia).
- `tipo`: `INTEGER` ou `REAL` (inferido do `exemplo` da fonte).
- `coluna`: nome físico da coluna no SQLite (seção 5.1). Não aparece na exportação.
- `min`/`max`: copiados da fonte; usados como base do eixo Y dos gráficos e para validação
  visual. Não são recalculados nem corrigidos.
- `exemplo`: mantido para rastreabilidade do tipo.

## 5. Banco de dados (`dados.sqlite`)

### 5.1 Esquema

```sql
CREATE TABLE dados (
    amostra INTEGER PRIMARY KEY,   -- índice global n (0, 1, 2, ...)
    "s_accel_x" REAL NOT NULL,     -- uma coluna por sensor
    "s_adc_bruto" INTEGER NOT NULL
);
```

- Uma única tabela `dados`, com uma coluna por sensor, exatamente como pedido.
- `amostra` é o índice `n` da amostra (`t = n / fs`); é a chave primária e dá ordem estável.
- Tipos: `INTEGER` ou `REAL` conforme o cabeçalho. `NOT NULL` sempre.
- Sem tabelas auxiliares de dados.
- Sem índice extra (a chave primária já ordena).

### 5.2 Nomes de coluna

- Gerados a partir do nome do sensor: prefixo `s_`, caracteres não alfanuméricos substituídos por
  `_`, colapso de `_` repetidos, minúsculas.
- Garantir unicidade: em colisão, acrescentar `_2`, `_3`, ...
- Nomes sempre entre aspas duplas no SQL; nunca interpolar sem sanitização.
- Limite de colunas do SQLite (2000): se exceder, recusar a conexão com mensagem clara.

### 5.3 PRAGMAs e escrita

| Item | Valor |
|---|---|
| `journal_mode` | `DELETE` (sem WAL) |
| `synchronous` | `NORMAL` |
| `temp_store` | `MEMORY` |
| `foreign_keys` | desnecessário (sem FKs) |

- O worker de coleta mantém a única conexão de escrita.
- `executemany` + transação a cada **2 s** (aceito 1–3 s). Se o buffer passar de 200 000
  amostras, força commit.
- Escrita durante a coleta é feita em `dados.sqlite.tmp`.
- Navegação/leitura usa conexão separada, somente leitura (`file:...?mode=ro`), em janelas
  pequenas; nunca altera nada.

### 5.4 Ciclo de vida do arquivo

```mermaid
flowchart TD
    A["Cabeçalho validado e nome confirmado"] --> B["Criar pasta da base"]
    B --> C["Gravar cabecalho.json com n_amostras = 0"]
    C --> D["Criar dados.sqlite.tmp e a tabela"]
    D --> E["Coletar com commit a cada 2 s"]
    E --> F{"Encerramento normal?"}
    F -- "Sim" --> G["Commit final, atualizar n_amostras, renomear para dados.sqlite"]
    F -- "Não (queda do app)" --> H["Pasta fica com .tmp e sem dados.sqlite"]
    H --> I["Na próxima inicialização: apagar a pasta inteira"]
```

- `Desconectar` e queda de conexão (com o usuário optando por manter) são encerramentos normais.
- A renomeação `.tmp -> .sqlite` é a marca de base válida.
- Testes devem cobrir: matar o processo no meio da coleta e reabrir o app.

## 6. Criação de base

Fluxo único, usado tanto por "Conectar" quanto por "Dados -> Criar nova base":

1. Conectar ao IP/porta e receber o cabeçalho.
2. Mostrar o diálogo de **unidades de medida**: uma linha por sensor, com o nome, o tipo inferido,
   `min`, `max` e um campo de unidade **opcional** (vazio = sem unidade).
3. Pedir o nome da base (validação da seção 3; se já existir, pedir outro).
4. Criar a pasta, gravar `cabecalho.json`, criar `dados.sqlite.tmp`, começar a coletar.
5. Se o usuário cancelar em qualquer passo: desconectar e descartar tudo.
6. Enquanto o diálogo estiver aberto, o buffer de amostras é descartado a cada 30 s; o texto do
   diálogo informa isso.

## 7. Exportação (JSON colunar)

Formato externo único e definitivo (sem retrocompatibilidade). Exporta a **base ativa**.

```json
{
  "cabecalho": {
    "versao_schema": 1,
    "nome": "ensaio_motor_01",
    "criado_em": "2026-12-06T14:05:00-03:00",
    "taxa_amostragem_hz": 1000.0,
    "n_amostras": 600000,
    "sensores": [
      {"nome": "accel_x", "min": -16.0, "max": 16.0, "unidade": "g", "tipo": "REAL"},
      {"nome": "adc_bruto", "min": 0, "max": 4095, "unidade": null, "tipo": "INTEGER"}
    ]
  },
  "dados": [
    {"sensor": "accel_x", "dados": [-0.021, 0.004, 0.011]},
    {"sensor": "adc_bruto", "dados": [2048, 2050, 2051]}
  ]
}
```

Regras:

- `cabecalho` inclui a taxa de amostragem, min/max, unidade e tipo (corrige a ausência no formato
  original).
- Não inclui `coluna` nem dados internos de operação (app/origem podem ser omitidos).
- `dados` é colunar, um objeto por sensor, na ordem do cabeçalho.
- Todos os vetores têm `n_amostras` elementos.
- Escrita em **streaming** para suportar bases de até 2 GiB: uma consulta por coluna
  (`SELECT "s_x" FROM dados ORDER BY amostra`), números escritos diretamente no arquivo, JSON
  compacto (`separators=(",", ":")`, `ensure_ascii=False`), sem indentação.
- Extensão sugerida: `.json`; caminho escolhido pelo usuário via diálogo.
- Mensagem de progresso e cancelamento (cancelar remove o arquivo parcial).

## 8. Importação (JSON externo)

1. Validar o cabeçalho e a consistência dos vetores (mesmo tamanho, tipos compatíveis).
2. Criar uma **base efêmera** em `arquivos/.temporarios/<uuid>/` (SQLite + cabeçalho), sem
   registrá-la como base interna.
3. Abrir em modo de análise (somente leitura).
4. O usuário pode usar **Salvar** para incorporar aos arquivos internos:
   - move a pasta efêmera para `arquivos/<nome>` (nome do cabeçalho, sanitizado);
   - se o nome existir, pedir outro nome (não existe "salvar como");
   - após salvar, a base passa a ser uma base interna normal.
5. Se o usuário não salvar, a base efêmera é removida ao fechar a base ou o app.
6. Importar **nunca** concatena com a base aberta nem inicia coleta.

## 9. Listagem, abertura e exclusão

- **Listar:** varredura de `arquivos/*/` com `cabecalho.json` e `dados.sqlite` válidos. Exibe nome,
  data de criação, fs, quantidade de sensores, nº de amostras e tamanho em disco.
- **Abrir:** carrega cabeçalho e abre conexão de leitura; os gráficos leem janelas sob demanda
  (não carregar 2 GiB na memória).
- **Excluir:** duas etapas.
  1. Diálogo de confirmação com o nome e aviso de irreversibilidade.
  2. Segundo diálogo exigindo que o usuário **digite o nome exato** da base; só então apagar a
     pasta.
- Não é possível excluir a base aberta (fechar antes).
- Após exclusão, registrar no log.

## 10. Filtros

- Não vão para a base nem para `cabecalho.json`.
- Não persistem entre sessões; a única forma de guardar é exportar o JSON de filtros
  (ver `filtros.md`).
- Ao fechar uma base com cadeias configuradas, avisar que elas serão perdidas e oferecer exportar.

## 11. Limites e desempenho

- Tamanho máximo da base: 2 GiB. Aviso em 90% e parada da coleta em 100% com diálogo.
  (O cálculo considera `dados.sqlite` durante a coleta.)
- Taxa máxima: 2000 Hz; acima disso, recusar a conexão (ver `protocolo.md`).
- Estimativa de crescimento: `n_sensores × bytes_por_amostra × fs × segundos`.
- Exportação e importação rodam em thread separada com progresso.
- Importação acima de 2 GiB: recusar com mensagem clara.

## 12. Critérios de aceitação

1. Coletar N amostras e desconectar: existe `arquivos/<nome>/cabecalho.json` + `dados.sqlite`, sem
   `.tmp`; `n_amostras == N`.
2. Matar o processo durante a coleta: na próxima inicialização, a pasta incompleta não existe e
   não aparece na listagem.
3. SQLite contém exatamente uma tabela `dados`, uma coluna `amostra` e uma coluna por sensor, com
   os tipos do cabeçalho.
4. Exportar uma base e importar de volta: mesmos valores, mesmo `fs`, mesmo `min`/`max`, mesmas
   unidades.
5. Importar e usar **Salvar**: a base passa a aparecer na listagem interna e pode ser reaberta sem
   o arquivo original.
6. Excluir exige as duas confirmações e apagar o nome errado não exclui nada.
7. Nome com caractere inválido é rejeitado com mensagem; nome duplicado pede outro.
8. Exportar base de 2 GiB não estoura a memória (streaming; pico de RAM limitado a poucos MB).
9. Abrir base grande mostra os gráficos sem carregar tudo na memória.

## 13. Decisões tomadas nesta rodada (revisáveis)

| ID | Decisão | Justificativa |
|---|---|---|
| PER-1 | Pasta por base com `cabecalho.json` + `dados.sqlite` | resposta do usuário (C1) |
| PER-2 | `coluna` sanitizada guardada no cabeçalho | nomes de sensor vêm da rede |
| PER-3 | Escrita em `.tmp` e renomeação ao finalizar | coleta descartada em queda do app |
| PER-4 | Exportação JSON compacta e em streaming | bases grandes / 2 GiB |
| PER-5 | Base importada é efêmera até "Salvar" | "importar não cria base interna" |
| PER-6 | Sem `origem` na exportação | menor acoplamento; dados internos ficam no app |
| PER-7 | Exclusão com digitação do nome | resposta do usuário (C8) |
| PER-8 | `min`/`max` mantidos, não recalculados | o usuário os quer como referência de exibição |

## 14. Histórico

| Data | Mudança | Motivo |
|---|---|---|
| 2026-12-06 | Criação do documento; formato de exportação ganhou `fs`, `min`/`max`, tipo e unidade | inconsistência I1 do plano original |
