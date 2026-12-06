# Interface e experiência — KNA Filter Sensor

> Requisitos de origem: `plan/mocap/specs.md` e imagens em `plan/mocap/`.
> Visão geral: `plan/plano.md`. Idioma da interface: **PT-BR**.

## 1. Layout geral

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ Barra de ferramentas                                                        │
├──────────────────────────────────────────────────┬─────────────────────────┤
│                                                  │                         │
│  Grade de painéis de gráficos                    │  Painel de filtros      │
│  (até 6 painéis, árvore de divisão)              │  (cartões + rodapé)     │
│                                                  │                         │
└──────────────────────────────────────────────────┴─────────────────────────┘
│ Barra de status: estado, fs, sensores, amostras, tamanho da base            │
└────────────────────────────────────────────────────────────────────────────┘
```

## 2. Barra de ferramentas

Itens numerados conforme `Detalhamento_barra_ferramentas.png`:

| Nº | Controle | Comportamento |
|---|---|---|
| 1 | **Dados** (popup) | Abrir base interna, exportar, importar, criar nova base, excluir base |
| 2 | **Filtros** (popup) | Importar/exportar conjunto de filtros da base ativa |
| 3 | **Sensor** (dropdown) | Define o sensor ativo; todos os painéis e a cadeia de filtros seguem essa escolha |
| 4 | **Toggles de gráficos** | `T_e`, `Z_e`, `T_s`, `Z_s`, `h[n]`, `\|H(f)\|` — ver seção 3 |
| 5 | **IP** (texto) | Endereço IPv4/IPv6 da fonte |
| 6 | **Porta** (texto) | Inteiro 1–65535 |
| — | **Conectar** (botão) | Estabelece a conexão com o IP/porta informados; mesmo serviço de "Dados -> Criar nova base" |
| — | **Desconectar** (botão) | Ao lado de IP/porta; encerra a coleta e finaliza a base |
| 7 | **Info** (botão) | Popup com nomes, unidades, tipos, `min`/`max` dos sensores + taxa de amostragem + nº de amostras |
| 8 | **+ Filtro** (botão) | Abre o diálogo de novo filtro (ver seção 5) |
| 9 | **R_i** (botão) | Calcula a resposta ao impulso e exibe (ativa o painel `h[n]` se necessário) |
| 10 | **E_d** (botão) | Calcula a equação de diferença e exibe popup (ver seção 6) |

- **Conectar** acontece pelo botão **Conectar** (ou Enter em IP/porta) ou pelo botão
  **Dados -> Criar nova base** (mesmo serviço). Ver `protocolo.md`, seção 8.
- Enquanto conectado, os campos IP/porta e o botão **Conectar** ficam desabilitados e
  **Desconectar** habilitado; desconectado, o contrário.
- Sem base aberta: sensor, toggles de gráfico, +Filtro, R_i e E_d desabilitados; IP/porta e
  Dados habilitados.

## 3. Painéis de gráficos

### 3.1 Tipos e toggles

| Toggle | Tipo | Conteúdo | Cálculo |
|---|---|---|---|
| `T_e` | `T_E` | sinal de entrada no tempo | contínuo (10 Hz) |
| `Z_e` | `Z_E` | espectro do sinal de entrada | sob demanda |
| `T_s` | `T_S` | sinal filtrado no tempo | contínuo (10 Hz) |
| `Z_s` | `Z_S` | espectro do sinal filtrado | sob demanda |
| `h[n]` | `IMPULSO` | resposta ao impulso da cadeia | sob demanda (R_i / botão do painel) |
| `\|H(f)\|` | `RESPOSTA_FREQ` | resposta em frequência (aba 1) e mapa de polos/zeros (aba 2) da cadeia | sob demanda (botão do painel) |

- Ativar um toggle **adiciona** o painel; desativar **remove**.
- A ordem de inserção é a **ordem de ativação** (não há posições numeradas fixas).
- Cada tipo aparece no máximo uma vez (não há painéis duplicados do mesmo gráfico).
- O botão **R_i** também ativa o painel `h[n]` se ele não estiver visível.

### 3.2 Regra de divisão (formalizada)

Estado: árvore binária de painéis; cada folha é um painel com um tipo de gráfico e um retângulo.

Ao **adicionar** um gráfico `G`:

1. Se `G` já está visível: nada a fazer.
2. Se já existem 6 painéis: substituir o painel do canto superior esquerdo por `G`, **após
   confirmação** do usuário; o toggle do gráfico removido é desativado. (Com 6 tipos, esse caso
   não ocorre na prática; fica como salvaguarda.)
3. Escolher o painel-alvo:
   - a folha de **maior área**;
   - empate: a folha cujo canto superior esquerdo tem menor `y` e, depois, menor `x`.
4. Orientação do corte:
   - se existe **um único** painel: corte **horizontal** (empilha em cima/baixo), conforme mock 1 -> 2;
   - senão, se `largura >= altura`: corte **vertical** (lado a lado);
   - senão: corte **horizontal** (empilhado).
5. Dividir a folha-alvo em duas iguais; `G` ocupa a nova folha.

Ao **remover** `G`: a folha é eliminada e a folha-irmã ocupa toda a área do pai. O toggle é
desativado.

```mermaid
flowchart TD
    A["Ativar toggle G"] --> B{"G ja visivel?"}
    B -- "sim" --> Z["nada a fazer"]
    B -- "nao" --> C{"6 Paineis?"}
    C -- "nao" --> D["Escolher folha de maior area"]
    C -- "sim" --> E["Confirmar substituicao do painel superior esquerdo"]
    E --> F{"confirmou?"}
    F -- "nao" --> Z
    F -- "sim" --> G2["Trocar o grafico do painel e desligar o toggle do antigo"]
    D --> H{"Uma unica folha?"}
    H -- "sim" --> I["Corte horizontal"]
    H -- "nao" --> J{"Largura maior ou igual a altura?"}
    J -- "sim" --> K["Corte vertical"]
    J -- "nao" --> L["Corte horizontal"]
    I --> M["Dividir a folha ao meio e inserir G"]
    K --> M
    L --> M
```

Exemplo (reproduz os mocks, na ordem de ativação `T_e`, `Z_e`, `T_s`, `Z_s`):

1. `T_e` -> um painel.
2. `Z_e` -> único painel é dividido na horizontal: `T_e` em cima, `Z_e` embaixo.
3. `T_s` -> maior área: `T_e` (empate, canto superior esquerdo); painel largo -> corte vertical:
   `T_e` à esquerda, `T_s` à direita; `Z_e` permanece embaixo ocupando a largura toda.
4. `Z_s` -> maior área: `Z_e` (embaixo); corte vertical -> grade 2x2.

- Implementação sugerida: cada nó de divisão é um `QSplitter` (horizontal ou vertical) com dois
  filhos; `setSizes` iguais ao dividir; remover = substituir o splitter pelo filho restante.
- O usuário pode arrastar os divisores (não é requisito, mas é comportamento natural do splitter).
- O layout **não** persiste entre sessões.

### 3.3 Conteúdo e eixos

| Painel | Eixo X | Eixo Y | Observações |
|---|---|---|---|
| `T_e` | tempo (s) = `n/fs` | valor bruto | faixa inicial `[min, max]` do cabeçalho + 5% de margem; expande se os dados excederem, nunca encolhe durante a sessão |
| `T_s` | tempo (s) | valor filtrado | mesma faixa inicial; expande se necessário |
| `Z_e` | Hz (0 a `fs/2`) | magnitude (dB) | janela Hann; `N_fft` = próxima potência de 2 ≥ `max(W, 256)`; espectro unilateral |
| `Z_s` | Hz (0 a `fs/2`) | magnitude (dB) | idem, sobre o sinal filtrado |
| `h[n]` | índice da amostra | amplitude | veredito de estabilidade sobreposto ou ao lado |
| `\|H(f)\|` | Hz (0 a `fs/2`) | `20·log10(\|H\|)` em dB | resposta do filtro, não do sinal; ver observação abaixo |

Observações:

- O painel `\|H(f)\|` tem **duas abas**, ambas calculadas sob demanda:
  1. **Resposta em frequência** (magnitude em dB x Hz, eixo 0 a `fs/2`);
  2. **Polos e zeros** da cadeia combinada: plano complexo com o círculo unitário, zeros
     marcados com `o` e polos com `x`, eixos com a mesma escala; anotação de estabilidade
     (maior |polo|) e destaque de polos/zeros próximos do círculo.
- O painel `Z_e`/`Z_s` continua sendo o **espectro do sinal** (Transformada Z na circunferência
  unitária, via FFT), não o plano z.
- Sem camadas lineares, a aba "Polos e zeros" mostra `"Adicione ao menos um filtro linear"`.

- `min == max` no cabeçalho: margem de ±1.
- Formatação de tempo: segundos com 3 casas; tempo total em `mm:ss` na barra de status.
- Sem dados: `"Sem dados suficientes ainda, aguarde"` (painéis de tempo com menos de 32 amostras;
  `Z` com menos de 256 amostras); `h[n]`/`|H(f)|` sem cálculo: `"Clique para calcular"`.
- `Z_*`: recalcular **somente** ao ativar o painel ou ao clicar em **Atualizar** no painel
  (nunca no timer).
- `h[n]`: recalcular com **R_i** ou **Calcular** no painel.
- `|H(f)|`: recalcular com **Atualizar** no painel. Sem filtros: mensagem
  `"Adicione ao menos um filtro linear"`.

### 3.4 Atualização, janela e navegação

- Timer de atualização: **10 Hz** (100 ms). Acima de 10 000 pontos na janela: 2 Hz e decimação
  para 5 000 pontos desenhados.
- Janela `W` por painel de tempo/espectro: padrão **256** amostras; ajustável de 16 a 100 000
  (campo numérico no cabeçalho do painel).
- **Auto-scroll** (checkbox por painel): segue a amostra mais recente.
- **Pausar/retomar** (botão por painel): congela o desenho; retomar volta ao ponto mais recente.
- **Zoom/pan**: roda do mouse para zoom, arrastar para deslocar; limites no intervalo da base.
- Base aberta do disco (sem coleta): barra de navegação horizontal (posição da janela de 0 a
  `N − W`), além do zoom. A saída filtrada da janela é calculada com aquecimento de 2048 amostras
  (ver `filtros.md`, seção 4), sem recomputar a base inteira.
- Em coleta, a barra de navegação fica travada no fim enquanto o auto-scroll estiver ligado.

### 3.5 Textos e estados

- `"Sem dados suficientes ainda, aguarde"`.
- `"Coletando"`, `"Pausado"`, `"Base: <nome>"` na barra de status.
- Indicador de amostras: total coletado e tamanho da base em MB.

## 4. Painel de filtros

- Largura fixa sugerida: 320 px; rolagem vertical.
- Cabeçalho: nome do sensor ativo.
- Cartões empilhados de cima para baixo = ordem de processamento.
- Rodapé: **Importar filtros** e **Exportar filtros** (todos os sensores da base ativa).
- Sem sensor ativo: mensagem `"Abra uma base ou conecte uma fonte"`.

### 4.1 Cartão de filtro

| Elemento | Regra |
|---|---|
| Título | Nome do algoritmo (Butterworth, Chebyshev I, Chebyshev II, Média móvel, Mediana, EMA) |
| Seletor de tipo | LP/HP/BP/BS; **desabilitado** para média móvel, mediana e EMA |
| Frequência baixa | Visível e habilitada em LP, BP, BS; **oculta** em média móvel, mediana e EMA |
| Frequência alta | Visível e habilitada em HP, BP, BS; **oculta** em média móvel, mediana e EMA |
| Ordem | Somente Butterworth/Chebyshev I/II (1–12) |
| Ripple (dB) | Somente Chebyshev I (0.01–10) |
| Atenuação (dB) | Somente Chebyshev II (0.01–200) |
| Janela | Somente média móvel (1–100000) e mediana (ímpar, 3–100001) |
| Frequência de corte | Somente EMA; alfa calculado exibido somente leitura |
| Remover | Botão vermelho, remove a camada imediatamente |
| Erro | Linha vermelha no cartão com a mensagem; cartão fica vermelho |

- Valores padrão válidos ao criar (ver `filtros.md`, seção 2).
- Alterações aplicam-se imediatamente às **amostras novas** (reset de estado da cadeia).
- Reordenar (arrastar) mostra indicador de inserção e reseta a saída em tempo real.
- `Ctrl+Z` não é requisito.

### 4.2 Diálogo de novo filtro

- Lista dos seis algoritmos (Butterworth, Chebyshev I, Chebyshev II, Média móvel, Mediana, EMA).
- Ao escolher, cria o cartão com defaults válidos para a base ativa.
- Se não houver base/`fs`: diálogo desabilitado.

## 5. Diálogo "Dados"

| Ação | Comportamento |
|---|---|
| **Abrir** | Lista de bases internas (nome, data, fs, sensores, amostras, tamanho) -> abre em análise |
| **Exportar** | Base ativa -> escolher arquivo JSON; progresso; cancelar remove o parcial |
| **Importar** | Escolher JSON externo -> valida -> base efêmera em análise; botão **Salvar** para incorporar |
| **Criar nova base** | Pede IP/porta, conecta, mostra unidades, pede nome, inicia coleta |
| **Excluir** | Lista -> duas confirmações (a segunda exige digitar o nome exato) |

- "Abrir" (interna) e "Importar" (externa) são distintos.
- Dados nunca são editáveis.
- Ao abrir/conectar com base já aberta: fechar a anterior; avisar sobre perda das cadeias de
  filtros não exportadas.

## 6. Popup da equação de diferença

- Título: `Equação de diferença — cadeia resultante`.
- Texto inicial na forma de soma, coeficientes com 6 dígitos significativos:
  `y[n] = Σ b_k·x[n−k] − Σ a_k·y[n−k]` (com `a0 = 1`).
- Botão **Fatorar** (sympy) alterna para a forma fatorada e mostra zeros/polos.
- Botão **Copiar** copia o texto.
- Avisos:
  - cadeia com FIR+IIR: `"Há FIR e IIR misturados; compense o atraso de grupo por conta própria"`;
  - cadeia com mediana: `"A mediana não é linear; o cálculo considera apenas as camadas lineares"`;
  - cadeia sem filtros lineares: `"Não há filtros lineares na cadeia"`.

## 7. Diálogos auxiliares

| Diálogo | Conteúdo |
|---|---|
| **Unidades de medida** | Tabela sensor/tipo/min/max + campo unidade opcional; aviso do descarte do buffer a cada 30 s |
| **Nome da base** | Campo com validação; erro se existir; mantém a conexão |
| **Info do cabeçalho** | Tabela de sensores (nome, unidade, tipo, min, max) + fs + nº de amostras |
| **Mapeamento de filtros** | Tabela "sensor do arquivo -> sensor da base / Descartar"; aviso sobre excedentes; aviso de `fs` diferente |
| **Exclusão** | 1ª: confirmação com nome; 2ª: digitar o nome exato |
| **Substituição de painel** | Confirmação ao exceder 6 painéis (salvaguarda) |
| **Erro** | Mensagem PT-BR + caminho de `logs/app.log` + botão "Abrir log" |

## 8. Barra de status

- Estado da conexão (`Desconectado`, `Coletando`, `Base aberta: <nome>`).
- `fs`, número de sensores, amostras coletadas, tamanho da base.
- Indicação de pausa.

## 9. Acessibilidade e detalhes

- Atalhos: `Ctrl+O` abrir, `Ctrl+E` exportar base, `Ctrl+I` importar base, `Espaço` pausar painel
  em foco.
- Tooltips em todos os botões.
- Nenhuma janela modal bloqueia a atualização dos gráficos por mais de 100 ms além do próprio
  diálogo (o desenho pode ficar congelado durante diálogos, mas a coleta continua).
- Fechar a janela durante coleta: perguntar se finaliza a base ou descarta.

## 10. Critérios de aceitação

1. Ativar toggles na ordem `T_e`, `Z_e`, `T_s`, `Z_s` reproduz exatamente os mocks 1–4.
2. Desativar um toggle remove o painel e a irmã ocupa o espaço; reativar insere conforme a regra.
3. O limite de 6 painéis é sempre respeitado; se um 7º gráfico fosse solicitado, haveria
   confirmação de substituição do painel superior esquerdo.
4. Todos os painéis mostram apenas o sensor do dropdown.
5. Gráficos atualizam a 10 Hz com 2000 Hz de entrada; janela padrão 256.
6. Pausar congela; retomar volta ao fim; auto-scroll desligado permite navegar.
7. `Z_*` não é recalculado no timer; só ao ativar ou clicar em Atualizar.
8. `h[n]`/`|H(f)|` mostram "Clique para calcular" até o cálculo; após editar filtros, o resultado
   antigo permanece até novo clique (com aviso de "desatualizado").
9. Cartão vermelho em todos os casos de validação da seção 2.2 de `filtros.md`.
10. Exclusão exige o nome digitado corretamente.
11. Textos em PT-BR e layout funcional em janelas a partir de 1024x600.
12. Abrir base de 2 GiB não trava a UI (navegação por janela).
13. A aba "Polos e zeros" desenha zeros (`o`), polos (`x`) e círculo unitário, com o veredito de
    estabilidade; sem camadas lineares, mostra o aviso previsto.
14. Chebyshev I e II aparecem como algoritmos distintos; cartões de média móvel e mediana não
    exibem os campos de frequência mín/máx; o cartão de EMA exibe frequência de corte/alfa.

## 11. Decisões tomadas nesta rodada (revisáveis)

| ID | Decisão | Justificativa |
|---|---|---|
| UI-1 | `h[n]` e `\|H(f)\|` agora são toggles (6 tipos) | resposta do usuário (E1) |
| UI-2 | Ativação define a posição; ordem FIFO implícita na árvore | resposta do usuário (E1) |
| UI-3 | Splitters aninhados para a grade | divisão/remoção natural e redimensionável |
| UI-4 | Botão **Desconectar** ao lado de IP/porta | resposta do usuário (B5) |
| UI-5 | Navegação por janela em bases salvas (slider) | sem isso, bases longas só mostrariam o fim |
| UI-6 | Espectro sob demanda com botão Atualizar | requisito E6 |
| UI-7 | Aviso de resultado desatualizado em `h[n]`/`\|H(f)\|` após editar filtros | requisito E7 (só nos botões) |
| UI-8 | Substituição de painel mantida como salvaguarda | com 6 tipos e máximo 6, é inalcançável |
| UI-9 | Layout não persiste entre sessões | resposta do usuário (E5) |
| UI-10 | Duplicação do import/export de filtros (barra e rodapé) | resposta do usuário (E10) |
| UI-11 | Mapa de polos/zeros como aba do painel `\|H(f)\|` | A1 = "ambos"; mantém 6 painéis |
| UI-12 | Botão **Conectar** ao lado de IP/porta, além do **Desconectar** | é preciso haver um gatilho explícito de conexão |
| UI-13 | Campos de freq. mín/máx ocultos em média móvel, mediana e EMA | decisão do usuário em 2026-12-06 |

## 12. Histórico

| Data | Mudança | Motivo |
|---|---|---|
| 2026-12-06 | Criação do documento; toggles ampliados para 6; desconectar; cartão condicional; navegação | consolidação das respostas do usuário |
| 2026-12-06 | Chebyshev I/II separados; campos de frequência ocultos em MA/mediana/EMA | decisões da rodada 2 |
