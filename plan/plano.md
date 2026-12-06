# KNA Filter Sensor — visão geral do plano

> Este é o documento para leitura humana. Ele resume o estado do planejamento e indica onde
> encontrar cada detalhe. As especificações completas ficam em `plan/specs/`.
> Documentos originais de requisitos: `plan/main.md` e `plan/mocap/specs.md` (mantidos como
> registro; em caso de conflito, prevalece `plan/specs/`).

## 1. O que é o projeto

Software desktop para **análise e projeto de filtros digitais** aplicados a leituras de sensores:

- recebe dados de um embarcado/simulador **externo** via TCP;
- guarda cada coleta em uma base local (cabeçalho JSON + dados SQLite);
- mostra o sinal no tempo e no domínio Z (espectro e mapa de polos/zeros), antes e depois dos filtros;
- permite montar uma **cadeia de filtros por sensor**, reordenável, com Butterworth, Chebyshev I,
  média móvel, mediana e EMA;
- calcula a **equação de diferença**, a **resposta ao impulso** (com veredito de estabilidade) e a
  **resposta em frequência** da cadeia;
- exporta/importa bases e conjuntos de filtros em JSON.

**Stack:** Python 3.14 + PySide6 + Qt Charts + numpy/scipy/sympy + JSON/SQLite.
**Interface:** PT-BR. **SO:** Linux e Windows. **Entrega:** código Python (sem empacotamento).

## 2. Estado atual

| Etapa | Situação |
|---|---|
| Requisitos e mocks | prontos (`plan/main.md`, `plan/mocap/`) |
| Perguntas de fechamento | respondidas pelo usuário em 2026-12-06 |
| Especificações técnicas | **concluídas** nesta rodada (`plan/specs/`) |
| Código | **não iniciado** — o repositório contém apenas `plan/` |

Nada de código foi criado ou alterado nesta etapa. Quando o código começar, lembrar de criar
`.gitignore` com `arquivos/`, `logs/`, `.venv/`, `__pycache__/`, `.pytest_cache/`.

## 3. Onde está cada detalhe

| Arquivo | Responde |
|---|---|
| `plan/specs/arquitetura.md` | estrutura de pastas, módulos, threads, constantes, logs, testes |
| `plan/specs/protocolo.md` | TCP, delimitador `\n\n`, cabeçalho, lotes, fluxo de conexão, erros |
| `plan/specs/persistencia.md` | pasta por base, `cabecalho.json`, esquema SQLite, exportar/importar, exclusão |
| `plan/specs/filtros.md` | algoritmos, parâmetros, validação, streaming, cascata, impulso, estabilidade, JSON de filtros |
| `plan/specs/ui.md` | barra de ferramentas, toggles, regra de divisão dos painéis, cartões, diálogos |
| `plan/main.md` | requisitos funcionais originais (macro) |
| `plan/mocap/specs.md` + PNGs | requisitos de UI e mocks originais |

## 4. Decisões principais (resumo)

- **Uma base = uma sessão de coleta.** Pasta `arquivos/<nome>/` com `cabecalho.json` +
  `dados.sqlite`. Uma coluna SQLite por sensor (`REAL`/`INTEGER`), índice da amostra como chave.
- **Tempo** é sempre `t = n / fs`, com `n` começando em 0 no primeiro lote após o cabeçalho.
- **Rede:** cabeçalho JSON uma única vez, depois lotes `[...]`, tudo terminado por `\n\n`.
  Sem contador de sequência, sem lacunas, sem simulador embutido.
- **Unidades** são definidas pelo usuário na criação da base e gravadas no cabeçalho (opcionais).
  `min`/`max` vêm da fonte e servem de base para o eixo Y.
- **Coleta:** commit em SQLite a cada ~2 s em `dados.sqlite.tmp`; a base só é válida após o
  encerramento normal. Se o app cair, a coleta é descartada na próxima abertura.
- **Exportação:** JSON colunar (o formato original), agora **com fs, min/max, unidade e tipo**.
  Importação abre uma base efêmera; "Salvar" copia para `arquivos/`.
- **Filtros:** cascata em série por sensor; IIR em SOS; processamento **só de amostras novas**;
  editar/reordenar reseta o estado. Não persistem na base — só via exportação JSON.
- **Equação/impulso/resposta:** calculados **sob demanda**, em thread separada. Impulso com
  comprimento automático, limite de 20 000 amostras e veredito "estável/instável" pelos polos.
- **UI:** 6 toggles de gráfico (T_e, Z_e, T_s, Z_s, h[n], |H(f)|), máximo de 6 painéis, divisão
  conforme a ordem de ativação; atualização a 10 Hz; janela padrão de 256 amostras ajustável.
  O toggle `|H(f)|` abre um painel com duas abas: resposta em frequência e mapa de polos/zeros.
- **Threads:** `core/` sem Qt; socket e SQLite em QThread; FFT/impulso/import/export em pool.

## 5. O que mudou em relação ao plano original

| Inconsistência corrigida | Onde foi resolvida |
|---|---|
| Exportação não levava `fs`, `min/max`, unidade e tipo | `persistencia.md`, seção 7 |
| Formato de filtros só com coeficientes não reconstruía o cartão | `filtros.md`, seção 10 (parâmetros + coeficientes) |
| Botão de exportar filtros duplicado e texto "não deve importar" (typo) | `ui.md` (duplicação intencional; importar adicionado ao rodapé) |
| "Criar base" e "informar IP/porta" em dois fluxos concorrentes | `protocolo.md`, seção 8 (mesmo serviço, ordens diferentes) |
| "Importar não cria base" x "criar base a partir de arquivo" | `persistencia.md`, seção 8 (base efêmera + Salvar) |
| Toggles (4) x painéis de impulso | `ui.md` (6 toggles, ordem de ativação) |
| "Soma de todos os filtros" (era cascata) | `filtros.md`, seção 1 |
| Chaves JSON com acento e comentários inválidos | `filtros.md`, seção 10 |
| "Domínio Z" indefinido | `ui.md`, seção 3.3 (espectro por FFT em dB + aba de polos/zeros) |
| Nomes de sensor vindos da rede virarem colunas SQL | `persistencia.md`, seção 5.2 (sanitização + `coluna`) |
| Falta de controle de desconectar | `ui.md`, seção 2 |

## 6. Pontos novos que surgiram e precisam da sua confirmação

Estas decisões foram tomadas para não travar o plano; todas estão marcadas nos documentos
técnicos e podem ser revertidas. Se concordar com todas, não precisa responder.

1. **Mediana não é linear.** Ela não tem `H(z)`, equação de diferença nem resposta ao impulso.
   Decisão adotada: a mediana continua filtrando o sinal, mas os cálculos da cascata ignoram as
   medianas e exibem um aviso ("cálculo apenas das camadas lineares"). Alternativa: bloquear os
   cálculos quando houver mediana. *(Ver `filtros.md`, seção 5.2.)*
2. **Chebyshev I ou II?** O plano dizia só "Chebyshev". Adotei **Chebyshev I** (ripple na banda
   passante, 1 dB por padrão). Se quiser II, é um seletor a mais no cartão.
3. **Navegação em bases salvas.** Sem barra de navegação, uma base de 8 h só mostraria o fim.
   Adicionei um slider de posição para as bases abertas do disco (e filtragem por janela com
   aquecimento de 2048 amostras). Isso não estava nos mocks.
4. **Filtros em cartões de média móvel/mediana/EMA** não usam "freq. mín/máx" (não fazem sentido
   como LP/HP); os cartões mostram janela (MA/mediana) ou frequência de corte/alfa (EMA).
   Confirme se prefere manter os campos de frequência desabilitados em vez de escondê-los.
5. **Queda de conexão no meio da coleta:** o app pergunta se mantém (finaliza a base) ou descarta.
   Só a queda do aplicativo descarta automaticamente.
6. **Limite de 2 GiB:** aviso em 90% e parada da coleta em 100%. Confirma a parada forçada?
7. **Limite de 6 painéis x 6 tipos de gráfico:** a regra de substituição do painel superior
   esquerdo fica inalcançável; mantive como salvaguarda.
8. **Mediana em janela par:** o cartão fica vermelho (só janela ímpar).
9. **Fatoração da equação:** a forma inicial é a soma; o botão **Fatorar** usa `sympy` e mostra
   zeros/polos.
10. **Python 3.14 + scipy:** o alvo é 3.14.10. Se no container de programação o scipy não instalar
    nessa versão, a alternativa é usar 3.13 (mesmo código). Vale testar antes de codar.
11. **"Domínio Z" = espectro + polos/zeros (A1 = "c").** Você respondeu "os dois", mas não há um
    7º toggle (máximo de 6 painéis). Decisão adotada: o mapa de polos e zeros ficou como segunda
    aba do painel `|H(f)|`. Se preferir um painel separado, o limite de 6 precisa ser revisto.
12. **Processamento dos filtros:** o plano diz "o código deve implementar o filtro". Adotei:
    `scipy` projeta os coeficientes e serve de referência nos testes; a filtragem em si é
    implementada pela recorrência da equação de diferença, mantendo estado entre lotes.

## 7. Como o trabalho será validado

- `pytest` no núcleo (sem Qt): framing, protocolo, cabeçalho, SQLite, exportação/importação,
  projeto de filtros, cascata, equação, estabilidade, streaming, regra de divisão dos painéis.
- `pytest-qt` para fumaça de UI.
- Roteiro manual: conectar em uma fonte de teste, coletar, desconectar, reabrir, exportar,
  importar, aplicar filtros, reordenar, gerar impulso/equação/resposta em frequência.
- Comparações numéricas com `scipy.signal` como referência de aceitação.

## 8. Próximos passos

1. Você revisa esta visão geral e os pontos da seção 6 (opcional).
2. Troca para o agente de implementação no container "programando" (aqui não há toolchain) e pede
   o código conforme `plan/specs/`.
3. A ordem sugerida de implementação:
   1. esqueleto do projeto + `core.modelo` + logging;
   2. protocolo (framing/parse) com testes;
   3. persistência (cabeçalho, SQLite, exportar/importar) com testes;
   4. filtros (projeto, cascata, streaming, respostas) com testes;
   5. UI (barra, painéis, cartões, diálogos);
   6. integração coleta -> gráficos -> filtros;
   7. roteiro de aceitação.
4. Ao final de cada bloco, rodar `pytest` e conferir o roteiro manual.

## 9. Histórico

| Data | Mudança | Motivo |
|---|---|---|
| 2026-12-06 | Criação do `plano.md` e de `plan/specs/*` | consolidação das respostas do usuário e fechamento do planejamento |
