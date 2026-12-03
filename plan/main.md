O KND Filter Sensor é um software para análise e projeto de filtros digitais para leituras de sensores eletrônicos. O programa oferece os seguintes recursos:

- Leitura em tempo real de dados do sensor
- Visualização dos dados lidos no domínio do tempo
- Visualização dos dados lidos no domínio Z
- Aplicação de filtros passa-baixa digitais
- Calculo da equação de diferença do sinal
- Análise da resposta ao impulso do filtro aplicado
- Exportar e importar um filtro criado

Para visualização e descrição do mocap, os arquivos estão na pasta @plan/mocap

# Leitura dos sensores

A leitura pode ser realizada de duas formas: ou por meio de um arquivo que contém os valores lidos, e informa também o intervalo de amostragem daquele sinal, ou diretamente acoplada a um microcontrolados, como o ESP, que faz a leitura dos dados em tempo real e envia para o programa. Neste caso, a conexão seria por USB, coletando os dados enviados pelo protocolo UART, no Serial USB. Em ambos os casos, o método de leitura de dados deve informar, primeiramente, o sensor que está lendo os dados, a taxa de amostragem em que a leitura está sendo feita, e os valores mínimos e máximos que os sensores conseguem ler (normalmente, sensores Arduíno lêem no intervalo de 0 a 1023).

A partir dos dados coletados, o programa já deve ser capaz de gerar dois gráficos: um mostrando a função ao longo do tempo, e outro mostrando a função no domínio Z, utilizando da Transformada Z.

# Filtros

O programa deve permitir a aplicação de filtros digitais sobre o sinal, mais especificamente, um filtro passa baixa digital, que devem ser, obrigatoriamente, algum dos filtros a seguir:

- Filtro de Butterworth
- Filtro de Chebyshev

Para ambos os casos, os filtros devem ter seus parâmetros ajustáveis, no caso do filtro de Butterworth, frequência de corte e ganho linear, e no caso do filtro de Chebyshev, a frequência de corte, o coeficiente de ondulação e o polinômio de Chebyshev.

# Análise

A partir de uma determinada quantidade de amostras, e após um filtro ser definido, o programa deve permitir ao usuário:

- Encontrar a equação de diferença de sinal
- Encontrar a resposta ao impulso do filtro, para analisar se o sistema é estável ou BIBO

O software também deve permitir que o usuário visualize, ao mesmo tempo, o sinal antes do filtro e após o filtro, bem como ajustar o filtro para obter o tipo de sinal de saída desejado.