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
- permite montar uma **cadeia de filtros por sensor**, reordenável, com Butterworth, Chebyshev I
  e II, média móvel, mediana e EMA;
- calcula a **equação de diferença**, a **resposta ao impulso** (com veredito de estabilidade) e a
  **resposta em frequência** da cadeia;
- exporta/importa bases e conjuntos de filtros em JSON.

**Stack:** Python 3.14 + PySide6 + Qt Charts + numpy/scipy/sympy + JSON/SQLite.
**Interface:** PT-BR. **SO:** Linux e Windows. **Entrega:** código Python (sem empacotamento).

## 2. Estado atual

| Etapa | Situação |
|---|---|
| Requisitos e mocks | prontos (`plan/main.md`, `plan/mocap/`) |
| Perguntas de fechamento | respondidas pelo usuário em 2026-12-06 (rodadas 1 e 2) |
| Especificações técnicas | **concluídas** nesta rodada (`plan/specs/`) |
| Código | **implementado** em `src/` — ver `AGENTS.md` e `plan/docs.md` |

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
- **Filtros:** cascata em série por sensor (Butterworth, Chebyshev I/II, média móvel, mediana e
  EMA); IIR em SOS; processamento **só de amostras novas**; editar/reordenar reseta o estado.
  Não persistem na base — só via exportação JSON.
- **Mediana:** é não linear; a resposta ao impulso e a equação de diferença são calculadas **sem**
  ela, com aviso (a resposta em frequência também usa apenas a parte linear).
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

## 6. Decisões de fechamento (confirmadas em 2026-12-06)

Todas as pendências das rodadas anteriores foram resolvidas. **Não há pontos em aberto.**

| Tema | Decisão |
|---|---|
| Mediana | continua filtrando o sinal; resposta ao impulso e equação de diferença calculadas **sem** a mediana, com aviso; a resposta em frequência também considera só a parte linear |
| Chebyshev | suportar **I e II** (ripple na passante / atenuação na rejeição), como algoritmos distintos no catálogo |
| Cartões de média móvel e mediana | **esconder** os campos de frequência mín/máx (mostram a janela); o cartão de EMA mostra frequência de corte/alfa |
| Queda de conexão | perguntar ao usuário se mantém (finaliza a base) ou descarta os dados |
| Navegação em bases salvas | slider de posição + filtragem por janela com aquecimento de 2048 amostras |
| Limite de 2 GiB | aviso em 90% e parada da coleta em 100% |
| Limite de 6 painéis | salvaguarda de substituição mantida (com 6 tipos é inalcançável) |
| Mediana em janela par | cartão vermelho (apenas janela ímpar) |
| Fatoração da equação | forma inicial de soma; botão **Fatorar** usa `sympy` |
| Python/scipy | alvo 3.14.10; fallback 3.13 se necessário |
| "Domínio Z" | espectro + mapa de polos/zeros como segunda aba do painel `\|H(f)\|` |
| Processamento | recorrência própria da equação de diferença; scipy só projeta coeficientes |

Qualquer mudança futura deve ser registrada no histórico do documento afetado e refletida aqui.

## 7. Como o trabalho será validado

- `pytest` no núcleo (sem Qt): framing, protocolo, cabeçalho, SQLite, exportação/importação,
  projeto de filtros, cascata, equação, estabilidade, streaming, regra de divisão dos painéis.
- `pytest-qt` para fumaça de UI.
- Roteiro manual: conectar em uma fonte de teste, coletar, desconectar, reabrir, exportar,
  importar, aplicar filtros, reordenar, gerar impulso/equação/resposta em frequência.
- Comparações numéricas com `scipy.signal` como referência de aceitação.

## 8. Próximos passos

> **Nota (2026-12-06):** o código já foi implementado em `src/` e os testes estão em
> `tests/`. Os passos abaixo permanecem como roteiro de validação e evolução; consulte
> `AGENTS.md` (estado atual e problemas conhecidos) e `plan/docs.md` (leitura do código).

1. Você revisa esta visão geral (opcional); não há pontos pendentes.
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
| 2026-12-06 | Rodada 2: mediana sem efeito nos cálculos lineares; Chebyshev I e II; campos ocultos em MA/mediana; queda de conexão pergunta manter/descartar | novas decisões do usuário |
