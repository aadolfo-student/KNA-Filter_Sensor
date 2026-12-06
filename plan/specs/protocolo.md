# Protocolo de dados (TCP) — KNA Filter Sensor

> Requisitos de origem: `plan/main.md` (seção "Leitura dos sensores") e `plan/mocap/specs.md`
> (seção "Fontes de dados"). Visão geral: `plan/plano.md`.

## 1. Papéis

- **Cliente:** o aplicativo (Python).
- **Fonte:** embarcado ou simulador **externo**, fornecido pelo usuário. O aplicativo **não**
  inclui simulador nesta versão.
- Uma única fonte conectada por vez.

## 2. Transporte

- TCP/IP, IPv4 ou IPv6, endereço e porta informados pelo usuário na barra de ferramentas.
- O aplicativo é sempre o cliente: abre a conexão.
- Fluxo de bytes contínuo, codificação **UTF-8**.

## 3. Enquadramento (framing)

Toda mensagem (cabeçalho ou lote) termina com o delimitador `\n\n` (dois caracteres de nova
linha, LF, bytes `0x0A 0x0A`).

- O JSON pode estar identado e conter quebras de linha simples ou espaços; isso é permitido.
- O delimitador é procurado no fluxo acumulado. O trecho anterior deve ser JSON válido.
- Se `json.loads` falhar no trecho delimitado, o acumulador **não** descarta o trecho: espera mais
  bytes e tenta novamente (proteção para `\n\n` acidental dentro de JSON identado). Se o
  acumulador ultrapassar `TAMANHO_MAX_MENSAGEM_BYTES`, a conexão é encerrada com erro.
- Espaços em branco ao redor do JSON são removidos antes do parse.
- Não há prefixo de tamanho, número de versão nem campo `tipo`.

Máximos: cabeçalho 1 MiB; lote 64 MiB. Ultrapassar = erro de protocolo.

## 4. Sequência da conexão

```mermaid
sequenceDiagram
    autonumber
    participant App as Aplicativo
    participant Fonte
    App->>Fonte: SYN / conexão TCP
    Fonte-->>App: cabeçalho JSON + "\n\n"
    Note over App: valida cabeçalho, pergunta unidades e nome da base
    Fonte-->>App: lote JSON + "\n\n"
    Fonte-->>App: lote JSON + "\n\n"
    Note over App,Fonte: lotes continuam até desconectar
```

1. Após o TCP ser estabelecido, a **primeira** mensagem é obrigatoriamente o cabeçalho.
2. Não existe mensagem de "fim de coleta"; o fim é o fechamento da conexão ou o botão
   **Desconectar**.
3. Se a fonte reconectar, ela reenvia o cabeçalho (ela não identifica o cliente). Cada conexão é
   uma nova sessão.
4. O cabeçalho chega **uma única vez por conexão**. Um segundo cabeçalho é erro de protocolo.

## 5. Cabeçalho (enviado pela fonte)

```json
{
  "taxa_amostragem_hz": 1000.0,
  "sensores": [
    {"nome": "accel_x", "min": -16.0, "max": 16.0, "exemplo": -0.021},
    {"nome": "adc_bruto", "min": 0, "max": 4095, "exemplo": 2048}
  ]
}
```

### 5.1 Regras de validação

| Campo | Regra |
|---|---|
| `taxa_amostragem_hz` | número > 0; no máximo `TAXA_AMOSTRAGEM_MAX_HZ` (2000). Acima disso: aviso e recusa da conexão |
| `sensores` | lista não vazia |
| `sensores[].nome` | string não vazia, até 64 caracteres, sem caracteres de controle; única (comparação exata) |
| `sensores[].min`, `max` | números; `min < max` |
| `sensores[].exemplo` | número (int ou float); define o tipo do sensor |

**Tipo do sensor** (informado pela fonte por meio do valor de exemplo):

- `exemplo` inteiro JSON (sem parte fracionária) -> sensor `INTEGER` (ex.: ADC).
- `exemplo` com parte fracionária -> sensor `REAL` (ponto flutuante).
- `bool`, `null`, string, lista e objeto são rejeitados.

**Unidade de medida** não vem da fonte: é definida pelo usuário no momento da criação da base
(pode ficar vazia). Ver `persistencia.md`.

**Não há campo de tipo textual.** O tipo é sempre inferido do exemplo, e o valor de exemplo é
mantido no cabeçalho interno apenas como rastreabilidade.

### 5.2 Erros de cabeçalho

Cabeçalho inválido -> diálogo de erro, conexão encerrada, nenhuma base criada, log com o motivo.

## 6. Lotes de amostras (enviados pela fonte)

Após o cabeçalho, cada mensagem é uma **lista JSON de amostras**, na ordem cronológica:

```json
[
  {"accel_x": -0.021, "adc_bruto": 2048},
  {"accel_x": 0.004, "adc_bruto": 2050},
  {"accel_x": 0.011, "adc_bruto": 2051}
]
```

Regras:

1. Cada objeto deve conter **exatamente** as chaves do cabeçalho (nem faltando, nem sobrando).
2. Cada valor deve ser compatível com o tipo do sensor:
   - `INTEGER`: inteiro; float com parte fracionária é rejeitado;
   - `REAL`: inteiro ou float (convertido para float).
3. A lista pode ter qualquer tamanho ≥ 1 (limitada pelos 64 MiB por mensagem).
4. A ordem dos objetos é a ordem das amostras; a ordem das chaves no objeto é irrelevante.
5. Não há contador de sequência, carimbo de tempo, número de lacunas nem amostras perdidas.
   A fonte garante que a ordem recebida é a ordem coletada (se atrasar, ela descarta a amostra e
   provavelmente reconecta).
6. A quantidade de amostras por lote pode variar livremente.
7. Uma amostra cujo valor seja `null`, string, lista ou objeto é erro de protocolo.

### 6.1 Tempo das amostras

- `n` = índice global da amostra dentro da base, começando em **0** na primeira amostra recebida
  após o cabeçalho.
- `t(n) = n / taxa_amostragem_hz` (segundos).
- O instante `t = 0` corresponde à recepção do cabeçalho.
- Não usar relógio de parede para o eixo do tempo.

### 6.2 Sensores divergentes no meio da coleta

Se as chaves de um lote não coincidirem com o cabeçalho, tratar como **outra fonte**:

1. Interromper a leitura.
2. Perguntar ao usuário se deseja **manter** os dados já coletados (finalizar a base) ou
   **descartá-los**.
3. Em seguida, oferecer: criar outra base de dados (reconectar) ou conectar outra fonte.
4. Registrar o ocorrido no log.

## 7. Ciclo de vida da conexão e da base

```mermaid
stateDiagram-v2
    [*] --> Desconectado
    Desconectado --> Conectando: usuário informa IP e porta
    Conectando --> AguardandoCabecalho: TCP estabelecido
    AguardandoCabecalho --> AguardandoNome: cabeçalho válido
    AguardandoCabecalho --> Desconectado: erro, recusa ou timeout
    AguardandoNome --> Coletando: nome e unidades confirmados
    AguardandoNome --> Desconectado: usuário cancela
    Coletando --> Finalizando: botão Desconectar
    Coletando --> Finalizando: conexão encerrada pela fonte
    Coletando --> Finalizando: violação de protocolo
    Finalizando --> Desconectado: base finalizada ou descartada
    Conectando --> Desconectado: erro de conexão
```

Detalhes:

- **Timeout de cabeçalho:** 10 s (`TIMEOUT_CABECALHO_S`) sem cabeçalho -> erro e desconexão.
- **Enquanto o usuário escolhe unidades e nome da base**, as amostras recebidas ficam em memória.
  Esse buffer é **descartado a cada 30 s** (somente o trecho desde o último descarte é
  aproveitado). O diálogo informa esse comportamento ao usuário.
- **Cancelar** no diálogo de nome/unidades: desconecta e descarta tudo.
- **Nome já existente:** pedir outro nome, sem encerrar a conexão.
- **Desconectar (botão):** encerra a leitura, faz o commit final, finaliza a base e a renomeia
  (ver `persistencia.md`).
- **Queda de conexão:** perguntar se mantém a base coletada (finaliza) ou descarta; se o processo
  cair, a base em construção é descartada na próxima inicialização.
- **Nova coleta com uma base aberta:** permitido. Avisar que a base atual será fechada e que as
  cadeias de filtros em memória serão perdidas (oferecer exportar antes).

## 8. Entrada de IP e porta

- Dois campos de texto na barra de ferramentas (IP e porta) e os botões **Conectar** e
  **Desconectar** ao lado.
- IP: validação com `ipaddress.ip_address` (IPv4 ou IPv6).
- Porta: inteiro 1–65535.
- **Conectar por IP/porta** e **Dados -> Criar nova base** executam o mesmo serviço; a ordem das
  perguntas muda apenas na interface:
  - "Criar nova base": pede IP/porta e depois o nome;
  - "Conectar" pela barra: pede o nome ao receber o cabeçalho.
- Se houver base aberta, ao conectar o app pede o nome da nova base (a anterior é fechada).

## 9. Testes de aceitação

| Caso | Resultado esperado |
|---|---|
| Cabeçalho identado, com quebras de linha, terminado em `\n\n` | aceito |
| Dois lotes colados sem `\n\n` | não são interpretados até o delimitador chegar |
| Lote com chave faltando/sobrando | erro de protocolo + diálogo |
| Valor `1.5` em sensor `INTEGER` | erro de protocolo |
| Valor `2` em sensor `REAL` | aceito como `2.0` |
| Sensores com nomes repetidos | cabeçalho recusado |
| `taxa_amostragem_hz = 3000` | conexão recusada com aviso |
| Cabeçalho não chega em 10 s | timeout, erro e desconexão |
| 3 lotes com 2, 5 e 1 amostras | 8 amostras, `n = 0..7`, `t = n/fs` |
| JSON inválido seguido de mais bytes até fechar | mensagem aceita quando completar; nunca descartar silenciosamente |

## 10. Decisões tomadas nesta rodada (revisáveis)

| ID | Decisão | Justificativa |
|---|---|---|
| PRO-1 | Guardar o valor `exemplo` no cabeçalho interno | rastreabilidade do tipo inferido |
| PRO-2 | Rejeitar inteiro fora do tipo declarado, em vez de truncar | evitar corrupção silenciosa |
| PRO-3 | `t = n/fs` a partir do cabeçalho | resposta do usuário (índice, sem lacunas) |
| PRO-4 | 10 s de timeout para o cabeçalho | falha rápida em IP/porta errados |
| PRO-5 | Fonte reconectada = nova sessão/base | cabeçalho não é reenviado na mesma conexão |
| PRO-6 | Na divergência de sensores, manter/descartar é escolha do usuário | evita perda inesperada |
| PRO-7 | Queda de conexão pergunta ao usuário se mantém ou descarta os dados | decisão confirmada pelo usuário em 2026-12-06 |

## 11. Histórico

| Data | Mudança | Motivo |
|---|---|---|
| 2026-12-06 | Criação do documento | consolidação das respostas do usuário |
| 2026-12-06 | Confirmada a política de queda de conexão (perguntar manter/descartar) | decisão da rodada 2 |
