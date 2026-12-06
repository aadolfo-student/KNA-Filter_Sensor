# Filtros digitais — KNA Filter Sensor

> Requisitos de origem: `plan/main.md` (seções "Filtros" e "Análise") e `plan/mocap/specs.md`
> (seção "Filtro e arquivos de filtros"). Visão geral: `plan/plano.md`.

## 1. Modelo conceitual

- Cada **sensor** da base ativa possui uma **cadeia de filtros** independente.
- A cadeia é uma **cascata (série)**, aplicada na ordem em que os cartões aparecem (de cima para
  baixo). Reordenar não muda `H(z)` teórico, mas muda o resultado numérico/transiente.
- `H(z) = H_1(z) · H_2(z) · ... · H_k(z)` (ver seção 7).
- As cadeias existem apenas em memória e não são gravadas na base (exportação manual).

```mermaid
flowchart LR
    X["x[n]"] --> L1["Camada 1"]
    L1 --> L2["Camada 2"]
    L2 --> L3["..."]
    L3 --> Y["y[n]"]
```

## 2. Algoritmos e parâmetros

| Algoritmo (chave JSON) | Tipo LP/HP/BP/BS? | Parâmetros | Default |
|---|---|---|---|
| Butterworth (`butterworth`) | sim | `ordem` (1–12) | ordem 4, passa-baixa, `fs/10` |
| Chebyshev I (`chebyshev1`) | sim | `ordem` (1–12), `ripple_db` (0.01–10) | ordem 4, ripple 1 dB, passa-baixa, `fs/10` |
| Chebyshev II (`chebyshev2`) | sim | `ordem` (1–12), `atenuacao_db` (0.01–200) | ordem 4, atenuação 40 dB, passa-baixa, `fs/10` |
| Média móvel (`media_movel`) | não (seletor desativado) | `janela` (1–100000 amostras) | 16 |
| Mediana (`mediana`) | não (seletor desativado) | `janela` (ímpar, 3–100001) | 5 |
| EMA (`ema`) | não (seletor desativado) | `f_corte_hz`; `alfa` derivado | `fs/10`, alfa = `1 - exp(-2π·fc/fs)` |

Tipos: `passa_baixa`, `passa_alta`, `passa_faixa`, `rejeita_faixa` (`null` para algoritmos sem
tipo).

### 2.1 Ajuste automático de parâmetros

O aplicativo deriva automaticamente o que for possível:

- **Tipo -> `btype` do scipy:** LP -> `lowpass`, HP -> `highpass`, BP -> `bandpass`,
  BS -> `bandstop`.
- **Frequência -> `Wn` normalizada:** `Wn = f / (fs/2)`; para BP/BS, `[f_baixa, f_alta]`.
- **EMA:** `alfa = 1 − exp(−2π·f_corte_hz/fs)`, limitado a `(0, 1)`; o alfa calculado é exibido
  somente leitura no cartão.
- **Média móvel e mediana:** a janela é o parâmetro direto; o cartão exibe também a duração
  equivalente (`janela/fs`) apenas informativa.
- **Ordem, ripple (Chebyshev I) e atenuação (Chebyshev II):** não são inferíveis da faixa;
  permanecem os padrões acima e editáveis.
- Ao trocar o tipo, os campos de frequência não usados ficam desabilitados (LP usa só a baixa;
  HP usa só a alta; BP/BS usam as duas).
- Ao trocar a base (`fs` diferente), os coeficientes são reprojetados; se algum parâmetro ficar
  inválido, o cartão fica vermelho.

### 2.2 Validação e cartão vermelho

O cartão fica **vermelho** e a camada não é aplicada enquanto houver erro:

1. `fs` desconhecida (sem base/sensor ativo).
2. Frequência `<= 0`, `< FREQ_MINIMA_VALIDA_HZ` (0.001 Hz) ou `>= fs/2`.
3. Em passa-faixa/rejeita-faixa: `f_baixa >= f_alta`.
4. Ordem fora de 1–12; `ripple_db` (Chebyshev I) fora de 0.01–10 dB; `atenuacao_db`
   (Chebyshev II) fora de 0.01–200 dB.
5. Janela fora dos limites (e mediana par).
6. Coeficientes não finitos após o projeto (`numpy.isfinite`).

Mensagem do erro aparece no próprio cartão (tooltip/linha de erro). A saída filtrada mantém a
última configuração válida até o cartão ser corrigido (ver seção 6).

## 3. Projeto dos coeficientes

- Biblioteca: `scipy.signal` **apenas para projetar coeficientes** e como referência nos testes.
  O processamento do sinal é implementado no próprio projeto pela recorrência da equação de
  diferença (ver seção 4); não usar `filtfilt` nem aplicar `sosfilt`/`lfilter` sobre o vetor
  inteiro do histórico.
- IIR (Butterworth/Chebyshev I/II): `scipy.signal.butter` / `cheby1` / `cheby2` com
  `output="sos"` e `fs=fs`; a forma SOS é usada no processamento e guardada no arquivo de
  filtros.
- FIR:
  - média móvel: `b = ones(N)/N`, `a = [1]`;
  - mediana: não linear (não tem coeficientes; ver seção 5.2);
  - EMA: IIR de 1ª ordem, `b = [alfa]`, `a = [1, -(1-alfa)]`.
- Coeficientes em ordem decrescente de `z^-1` (convenção do scipy):
  `H(z) = (b0 + b1·z^-1 + ...)/(a0 + a1·z^-1 + ...)`.

## 4. Processamento incremental (streaming)

Requisito: **aplicar somente às amostras novas**; não reprocessar o histórico.

- Implementação própria da recorrência:
  - IIR em SOS: para cada seção biquad, `y = b0·x + b1·x1 + b2·x2 − a1·y1 − a2·y2`, com histórico
    de 2 entradas e 2 saídas por seção;
  - EMA: `y[n] = alfa·x[n] + (1−alfa)·y[n−1]`;
  - média móvel: buffer circular + soma corrente;
  - mediana: `collections.deque` com janela ímpar e mediana recalculada por amostra.
- O processamento pode ser vetorizado por lote, desde que o estado (`zi`/histórico) seja mantido
  exatamente entre lotes. Aceitação: resultado idêntico à referência `scipy.signal.sosfilt` /
  `lfilter` (tolerância `1e-9` relativa), inclusive na junção dos lotes.
- A cada amostra nova, percorrer as camadas na ordem atual.
- Ao **adicionar, remover, editar ou reordenar** um filtro:
  1. resetar os estados da cadeia;
  2. a saída recomeça a partir da próxima amostra (sem recomputar o passado);
  3. o painel de saída mostra apenas o novo trecho.
- Ao navegar por uma base salva (sem coleta), a saída é calculada **por janela** com um prefixo
  de aquecimento (`WARMUP_FILTRO_AMOSTRAS = 2048`) para reduzir o transiente; o prefixo não é
  exibido.
- Cada sensor tem estado independente; não há realimentação entre sensores.

## 5. Linearidade e filtros especiais

### 5.1 Filtros lineares

Butterworth, Chebyshev I/II, média móvel e EMA são LTI: têm `H(z)`, equação de diferença, impulso e
resposta em frequência.

### 5.2 Mediana (não linear)

A mediana **não é um sistema linear**: não possui `H(z)`, equação de diferença nem resposta ao
impulso/frequência.

Regra adotada:

- A mediana continua válida na cadeia para filtrar o sinal (é o uso principal).
- Se a cadeia contiver mediana:
  - os botões de equação de diferença, resposta ao impulso e resposta em frequência exibem aviso
    "a mediana não é linear; o cálculo considera apenas as camadas lineares";
  - os cálculos são feitos somente sobre as camadas lineares, e o resultado é rotulado como
    "cadeia linear equivalente (sem mediana)".
- Alternativa descartada: bloquear esses cálculos quando houver mediana.
- **Decisão confirmada pelo usuário em 2026-12-06:** calcular a resposta ao impulso e a equação
  de diferença **sem** a mediana, mantendo os cálculos disponíveis e com o aviso. A resposta em
  frequência segue a mesma regra (parte linear apenas).

## 6. Aplicação em tempo real

- O sinal bruto e o sinal filtrado são mantidos em buffers de exibição.
- A saída é recalculada apenas para amostras novas (seção 4).
- Enquanto não houver amostras suficientes, o painel mostra
  `"Sem dados suficientes ainda, aguarde"`.
- Após queda/desconexão, os estados param; reabrir uma base recomeça do zero (não persistidos).

## 7. Cadeia resultante e equação de diferença

Para camadas lineares:

1. Converter cada camada para `(b, a)`:
   - SOS -> `scipy.signal.sos2tf` (ou manter as seções e multiplicar polinômios);
   - média móvel/EMA -> `(b, a)` já conhecidos.
2. Combinar por convolução: `B = b_1 * b_2 * ...` e `A = a_1 * a_2 * ...` (`numpy.polymul`).
3. Normalizar `A` por `A[0]` (deixar `a0 = 1`).

Equação exibida no popup, inicialmente na forma de soma:

```text
y[n] = Σ b_k · x[n-k] − Σ a_k · y[n-k],  a0 = 1
```

- Coeficientes numéricos com 6 dígitos significativos (notação científica quando necessário).
- Botão **Fatorar** (sympy): exibe `H(z) = B(z)/A(z)` na forma fatorada e as raízes (zeros e
  polos), por exemplo `H(z) = g · Π(1 − z_i·z^-1) / Π(1 − p_j·z^-1)`.
- Mistura de camadas FIR e IIR: aviso de que o usuário precisará **compensar o tempo**
  (atraso de grupo) por conta própria. Não é erro.
- Se houver mediana: aviso da seção 5.2.

## 8. Resposta ao impulso e estabilidade

Cálculo sob demanda (botão **R_i** e/ou botão do painel), em thread separada.

### 8.1 Comprimento da janela

- **Somente FIR (média móvel):** comprimento exato `N = Σ len(b_i) − (n_camadas − 1)`.
- **Com IIR:** começa em 64 amostras e cresce até que `|h[k]| < 1e-6 · max|h|` para 32 amostras
  consecutivas; limite máximo `IMPULSO_MAX_AMOSTRAS = 20000`.
- O impulso é obtido alimentando um impulso unitário na **mesma implementação de streaming** da
  seção 4 (estado por camada), não pelos coeficientes combinados — isso evita instabilidade
  numérica de polinômios de ordem alta.
- Se houver mediana, simular apenas as camadas lineares (seção 5.2).
- Se a resposta não decair até o limite: parar no limite, exibir aviso
  `"resposta divergiu: o filtro é instável ou tem decaimento muito lento"` e não plotar valores
  não finitos.

### 8.2 Estabilidade (BIBO)

- Polos = `numpy.roots(A)` (denominador combinado).
- Estável se `max(|polo|) < 1 − 1e-12`; caso contrário, instável.
- Veredito textual exibido junto ao gráfico:
  - `"Estável (BIBO) — maior polo: 0.xxxx"`; ou
  - `"Instável — maior polo: 1.xxxx"`.
- FIR (`A = [1]`) é sempre estável.
- Se houver mediana: ver seção 5.2.

## 9. Resposta em frequência do filtro (`|H(e^{jω})|`)

- Calculada sob demanda (painel `|H(f)|`), sem sinal de entrada.
- `scipy.signal.freqz(b, a, worN=4096, fs=fs)`.
- Magnitude em dB: `20·log10(|H|)`; eixo x de 0 a `fs/2` (Hz); y em dB.
- Se a cadeia tiver mediana: analisar a parte linear equivalente e avisar.
- Não recalcular automaticamente ao editar filtros (somente ao clicar em **Atualizar**/calcular).

### 9.1 Mapa de polos e zeros (segunda aba do painel `|H(f)|`)

- Zeros = `numpy.roots(B)`; polos = `numpy.roots(A)` (coeficientes combinados e normalizados).
- Desenho no plano complexo com círculo unitário, mesma escala nos dois eixos.
- Zeros marcados com `o`, polos com `x`; destaque para |polo| ou |zero| entre `0.99` e `1.01`.
- Anotação: maior |polo| e veredito de estabilidade (mesma regra da seção 8.2).
- Calculado sob demanda junto com a resposta em frequência; não depende do sinal.
- Se a cadeia tiver mediana, ignorar a mediana e rotular "cadeia linear equivalente".

## 10. Arquivo JSON de filtros

### 10.1 Formato

```json
{
  "versao_schema": 1,
  "taxa_amostragem_hz": 1000.0,
  "sensores": [
    {
      "nome": "accel_x",
      "camadas": [
        {
          "algoritmo": "butterworth",
          "tipo": "passa_baixa",
          "parametros": {"ordem": 4, "ripple_db": null,
                          "f_baixa_hz": 100.0, "f_alta_hz": null},
          "coeficientes": {"formato": "sos",
                            "sos": [[0.0201, 0.0402, 0.0201, 1.0, -1.5610, 0.6414]]}
        },
        {
          "algoritmo": "media_movel",
          "tipo": null,
          "parametros": {"janela": 2, "ripple_db": null,
                          "f_baixa_hz": null, "f_alta_hz": null},
          "coeficientes": {"formato": "tf",
                            "b": [0.5, 0.5], "a": [1.0]}
        }
      ]
    }
  ]
}
```

Regras:

- `versao_schema`: 1.
- `taxa_amostragem_hz`: fs com que os coeficientes foram projetados.
- `sensores`: um item por sensor que possua cadeia.
- `algoritmo`: um de `butterworth`, `chebyshev1`, `chebyshev2`, `media_movel`, `mediana`, `ema`.
- `parametros`: objeto por algoritmo, contendo **apenas** os campos pertinentes; os demais podem
  ser omitidos ou `null`.
- `chebyshev1` usa `ripple_db`; `chebyshev2` usa `atenuacao_db` (atenuação mínima da banda de
  rejeição).
- `coeficientes.formato`:
  - `"sos"`: lista de seções de 6 coeficientes (IIR Butterworth/Chebyshev I/II/EMA também pode
    usar `"tf"`);
  - `"tf"`: `b` e `a`;
  - `"sem_coeficientes"` para mediana (não linear).
- Parâmetros **e** coeficientes são salvos: os parâmetros recompõem o cartão; os coeficientes
  garantem reprodutibilidade.
- Exportar/importar pela barra de ferramentas (popup **F**) e pelo rodapé do painel de filtros.
  Ambos os caminhos chamam o mesmo serviço.
- O botão do rodapé exporta/importa as cadeias de **todos os sensores** da base ativa.

### 10.2 Importação em base incompatível

- Abrir diálogo com uma tabela: para cada sensor do arquivo, um seletor com os sensores da base
  ativa (ou "Descartar").
- Sensores excedentes do arquivo serão descartados: avisar em destaque antes de confirmar.
- Sensores da base sem correspondência permanecem sem cadeia (não é erro).
- `fs` diferente da base: aviso de que os coeficientes foram projetados para outra taxa; permitir
  importar (o usuário decide).
- Se a base ativa não tiver sensor compatível: permitir apenas descartar/importar parcial.
- Importação substitui as cadeias atuais dos sensores mapeados (com confirmação).

## 11. Critérios de aceitação

1. Butterworth LP, `fs=1000`, `fc=100`, ordem 4: `|H|` e coeficientes batem com
   `scipy.signal.butter(..., output="sos")` (tolerância `1e-12` relativa).
2. Chebyshev I com ripple conhecido: `|H|` na banda passante dentro do ripple.
3. Média móvel com `b = ones(N)/N` aplicada a um degrau: saída esperada exata.
4. EMA: `y[n] = alfa·x[n] + (1−alfa)·y[n−1]`, comparada a implementação de referência.
5. Mediana de janela 3 sobre vetor conhecido: resultado exato.
6. Cascata de duas camadas = `numpy.convolve` dos coeficientes na ordem do cartão.
7. Equação de diferença do filtro combinado reproduz `lfilter`/`sosfilt` na saída (mesma entrada
   e mesmas condições iniciais).
8. Impulso de Butterworth estável converge e o veredito é "Estável"; coeficientes instáveis
   (ex.: `a` com polo fora do círculo) geram "Instável" e aviso de divergência.
9. Fatoração (sympy) reproduz os mesmos polos/zeros de `numpy.roots`, dentro de tolerância.
10. Cartão vermelho para `f_baixa >= f_alta`, `fc >= fs/2`, ripple fora de faixa e janela par na
    mediana.
11. Reordenar camadas reseta os estados e a saída recomeça (sem recomputar o passado).
12. Exportar e importar o mesmo conjunto: parâmetros e coeficientes idênticos; cartões
    reconstruídos.
13. Mapa de polos/zeros: raízes de `B` e `A` coincidem com `numpy.roots`; marcas e círculo
    unitário desenhados; veredito de estabilidade igual ao da seção 8.2.
14. Chebyshev II com `atenuacao_db` conhecida: `|H|` na banda de rejeição abaixo de
    `−atenuacao_db` (tolerância), comparado a `scipy.signal.cheby2(..., output="sos")`.

## 12. Decisões tomadas nesta rodada (revisáveis)

| ID | Decisão | Justificativa |
|---|---|---|
| FIL-1 | Cascata em série | resposta do usuário (D2) |
| FIL-2 | Chebyshev **I e II** (ripple na passante / atenuação na rejeição) | decisão confirmada pelo usuário em 2026-12-06 |
| FIL-3 | IIR em SOS; FIR/EMA em `b`,`a` | estabilidade numérica |
| FIL-4 | Mediana excluída dos cálculos lineares, com aviso | decisão confirmada pelo usuário em 2026-12-06 |
| FIL-5 | Frequência mínima válida 0.001 Hz | requisito de cartão vermelho |
| FIL-6 | Janela do impulso automática com limite de 20000 | requisito D10/D11 |
| FIL-7 | Resposta em frequência adicionada | requisito D12 |
| FIL-8 | Alfa da EMA derivado da frequência de corte | ajuste automático (D3) |
| FIL-9 | Reset de estado ao editar/reordenar | processamento apenas de amostras novas (D6) |
| FIL-10 | Na base salva, filtragem por janela com aquecimento | viabilizar navegação sem reprocessar tudo |
| FIL-11 | Processamento implementado pela recorrência (scipy só projeta) | "o código deve implementar o filtro" (D1) |
| FIL-12 | Mapa de polos/zeros junto da resposta em frequência | A1 = "ambos" |
| FIL-13 | Chebyshev I e II como algoritmos distintos no catálogo | evita estado extra de "variante" no cartão |

## 13. Histórico

| Data | Mudança | Motivo |
|---|---|---|
| 2026-12-06 | Criação do documento | consolidação das respostas do usuário |
| 2026-12-06 | Chebyshev II adicionado; mediana confirmada como excluída dos cálculos lineares | decisões da rodada 2 |
| 2026-12-06 | Registrada a não linearidade da mediana | lacuna não prevista no plano original |
