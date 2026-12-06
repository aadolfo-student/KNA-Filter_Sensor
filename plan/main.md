O KNA Filter Sensor é um software para análise e projeto de filtros digitais para leituras de sensores eletrônicos. O programa oferece os seguintes recursos:

- Leitura em tempo real de dados do sensor
- Visualização dos dados lidos no domínio do tempo
- Visualização dos dados lidos no domínio Z
- Aplicação de filtros digitais
- Calculo da equação de diferença do sinal
- Análise da resposta ao impulso do filtro aplicado
- Exportar e importar um filtro criado

> **Nota (2026-12-06):** este é o registro original dos requisitos. As decisões consolidadas,
> os formatos concretos e a arquitetura estão em `plan/specs/`; o resumo legível está em
> `plan/plano.md`. Em caso de divergência, prevalece `plan/specs/`.

Para visualização e descrição do mocap, os arquivos estão na pasta @plan/mocap

# Leitura dos sensores

A leitura de dados deve se dar por conexão TCP. O programa recebe o endereço IP e a porta do embarcado ou software de simulação que envia os dados, e estabelece conexão. Os dados serão recebidos em pacotes no formato JSON, com cada campo informando a leitura de um sensor. Ao estabelecer a conexão, o embarcado informará primeiro, a lista de sensores, com os valores máximos e mínimos de cada um, e a taxa de amostragem da coleta, que será igual para todos os sensores (imagina-se que os dados estão relacionados, então não faz sentido a taxa de amostragem ser diferente).

É importante notar que o embarcado não necessariamente enviará os dados a cada leitura. Na verdade, ele provavelmente enviará várias leituras em uma lista de uma vez só, uma vez que enviar os dados a cada leitura pode gerar problemas de trafego na rede ou até atraso na coleta. Por esse motivo, o sistema deve inferir em qual momento foi cada leitura, sabendo a taxa de amostragem dos dados, o momento em que a conexão foi estabelecida e que o embarcado começou a leitura a partir do momento que enviou o cabeçalho da leitura (lista de sensores + taxa de amostragem).

A partir dos dados coletados, o programa já deve ser capaz de gerar dois gráficos: um mostrando as funções ao longo do tempo, e outro mostrando a função no domínio Z, utilizando da Transformada Z.

# Filtros

O programa deve permitir que o usuário aplique filtros digitais ao sinal recebido, combinando os filtros e até reordenando-os. Os filtros digitais que o programa oferecerá serão:

- Filtro de Butterworth
- Filtro de Chebyshev (I e II)
- Filtro de Média Móvel (Moving Average)
- Filtro de Mediana (Median Filter)
- Filtro Média Móvel Exponencial (EMA)

Para ambos os casos, os filtros devem ter seus parâmetros ajustáveis, permitindo selecionar a faixa de frequência desejada. Observe também que o usuário deve ser capaz de escolher se aquele filtro será um passa-baixa, passa-alta, passa-faixa ou rejeita-faixa.

# Análise

Após pelo menos um filtro definido, o programa deve permitir ao usuário:

- Encontrar a equação de diferença do filtro resultante (ou seja, da cascata, em série, de todos os filtros)
- Encontrar a resposta ao impulso do filtro, para analisar se o sistema é estável ou BIBO

O software também deve permitir que o usuário visualize, ao mesmo tempo, o sinal antes do filtro e após o filtro, bem como ajustar o filtro para obter o tipo de sinal de saída desejado.
