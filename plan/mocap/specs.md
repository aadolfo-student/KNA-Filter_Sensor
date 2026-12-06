> **Nota (2026-12-06):** este é o registro original de requisitos e mocks. As decisões
> consolidadas e os formatos concretos estão em `plan/specs/`; o resumo legível está em
> `plan/plano.md`. Em caso de divergência, prevalece `plan/specs/`.

O layout básico do aplicativo é esse:

![Layout do aplicativo com 1 painel](Layout_1_painel.png)

A ideia é que a área de painéis de divida conforme a quantidade de painéis, então abaixo nós temos os layouts com:

- ![Layout do aplicativo com 2 painéis](Layout_2_painel.png)
- ![Layout do aplicativo com 3 painéis](Layout_3_painel.png)
- ![Layout do aplicativo com 4 painéis](Layout_4_painel.png)

Os painéis mostrarão gráficos, como o gráfico do sinal no domínio do tempo ou do domínio Z. Além disso, ele pode mostrar tanto o sinal de entrada como o de saída (pós filtro). Talvez haja a possibilidade de ser necessário mais painéis, e nesse caso, você segue esse padrão:

1. Dividir o maior painél no sentido em que ele é menor (então se ele for menor na vertical, divir ele verticalmente). A excessão dessa regra é caso haja um único painél, que sempre deve ser dividido horizontalmente.
2. Ajustar o os painéis de forma que todos ocupem o maior espaço possível, após cada divisão.
3. O máximo de painéis abertos deve ser 6, uma vez que para além disso, certamente o gráfico iria ficar muito pequeno, se tornando difícil de enxergar. Então, quando o usuário tentar abrir um painél além disso, o primeiro painel do canto superior a esquerda deve ser substituído pelo novo painél.
4. Caso hajam dois ou mais painéis com tamanho igual, o primeiro painel no canto superior a esquerda deve ser dividido.

Abaixo, está um detalhamento de como deve ser a barra de ferramentas:

![Barra de ferramentas detalhada](Detalhamento_barra_ferramentas.png)

Cada item numerado está descrito mais detalhadamente a seguir:

1. Esse botão é para trabalhar com os dados: ao clicar nele, o usuário pode escolher abrir ou exportar uma base de dados existente, importar uma base de dados externa, criar uma nova base de dados (para poder coletar dados de uma nova fonte) ou excluir uma base de dados. Um popup para todas essas ações deve ser aberto ao clicar nesse botão. Mais detalhes podem vir na fase de planejamento com um agente.
2. Esse botão é para trabalhar com os filtros: ao clicar nele, o usuário pode exportar o conjunto de filtros atuais ou importar um conjunto de filtros de um arquivo. O formato de filtros para importação e exportação será JSON.
3. Dropdown para escolher o sensor com a qual vamos trabalhar agora. Lembrando que um ESP pode ler e enviar dados de mais de um sensor. Ao conectar a um ESP ou carregar uma base de dados existênte, o usuário poderá escolher com qual filtro ele vai querer trabalhar agora. Cada sinal poderá ter um conjunto camadas de filtros diferentes configuradas.
4. É um conjunto de toggle buttons, para selecionar quais painéis se quer ver. São eles:
    - **T_e**: sinal de entrada no domínio do tempo
    - **Z_e**: sinal de entrada no domínio Z
    - **T_s**: sinal de saída (pós filtros) no domínio do tempo
    - **Z_s**: sinal de saída no domínio Z
5. Input text para o usuário inserir o IP do ESP de onde os dados virão
6. Input text para o usuário inserir a porta do ESP
7. Botão para visualizar as informações que o ESP enviou no cabeçalho: os nomes dos sensores (que também podem ser vistos no dropdown), e a taxa de amostragem
8. Botão para adicionar um novo filtro ao sinal que está sendo analisado atualmente
9. Botão para calcular e exibir a resposta ao impulso do conjunto de filtros atuais. A exibição deve ser em um dos painéis
10. Botão para calcular e exibir a equação de diferença do filtro resultante. O resultado pode ser exibido em um popup

Para finalizar, esse será o layout com os filtros adicionados:

![Layout do app com filtros sendo aplicados](Layout_filtros.png)

A ordem em que o sinal passa pelos filtros é de cima para baixo. Deve ser possível reordenar os filtros, arrastando-os da sua posição atual nas camadas, para a posição desejada. Embaixo, um botão mais direto para exportar o filtro. Detalhe: esse botão não deve exportar apenas os filtros do sinal atual, mas os filtros de todos os sinais do ESP/base de dados com a qual estamos trabalhando.

Para detalhar um pouco melhor o layout do card de cada filtro, temos a imagem a seguir:

![Layout de um card de filtro detalhado](Layout_filtros_detalhado.png)

Em cada card, começamos identificando o algorítmo daquele filtro: se ele é um filtro de Butterworth, Chebyshev I, Chebyshev II, Média Móvel, Mediana ou EMA. Depois, identificados o tipo de filtro: se é um passa-baixa, passa-alta, passa-faixa ou rejeita-faixa. Por fim, também tem as opções de ajustar as frequências de filtragem, no caso, a frequência de baixo e a frequência de cima. Caso seja um filtro passa-alta, O usuário poderá ajustar apenas a frequência de mínima, ficando com a frequência máxima desativada. O contrário caso seja passa-baixa. Se for passa-faixa ou rejeita-faixa, ambos estarão ativados. Há também um botão para poder remover o filtro.

# Dados e bases de dados

As bases de dados devem ser salvas internamente pela aplicação. O método de persistência será especificado depois. Para exportação, os dados devem ser exportados em formato JSON. O formato de saída deve ser:

```json
{
  "cabeçalho": {
    "sensores": [
      "sensor_exemplo_1",
      "sensor_exemplo_2",
      "sensor_exemplo_3",
      ...
    ]
  },
  dados: [
    {
      "sensor": "sensor_tal",
      "dados": [
        34,
        565,
        234,
        12,
        ...
      ]
    },
    {
      "sensor": "sensor_tal",
      "dados": [
        34,
        565,
        234,
        12,
        ...
      ]
    },
    {
      "sensor": "sensor_tal",
      "dados": [
        34,
        565,
        234,
        12,
        ...
      ]
    },
    ...
  ]
}
```

O mesmo formato deve ser esperado ao importar dados já existentes. Por outro lado, caso o usuário crie uma nova base de dados, ele deve informar o arquivo ou a porta e o IP do embarcado que fornecerá os dados para popular a nova base de dados que está sendo criada. Observe que, ao importar uma base de dados, o programa não estará criando uma nova base interna em seus arquivos: ele apenas abrirá a base de dados para edição. O usuário terá de especificamente ir na opção de criar uma nova base de dados para isso. Isso porque, em geral, se ele está importando esses dados, o mais provável é que eles já vieram de outra aplicação, e talvez o usuário esteja apenas revisitando a base para avaliar. Observe também que a base de dados de sinais não carrega nenhuma informação sobre os filtros aplicados. Isso porque essa é uma parte separada.

Por fim, antes de apagar uma base de dados, o sistema sempre deve fazer uma verificação de duas etapas ao usuário, para ele confirmar que ele **REALMENTE** quer apagar aquela base, uma vez que aqueles dados certamente se tornarão irrecurperáveis após serem apagados.

# Filtro e arquivos de filtros

Os filtros são um pouco mais simples: um usuário pode exportá-los para um formato JSON, e importá-los de um formato JSON. Como esse formato será, em específico, será decidido depois. O ponto é que, ao importar um conjunto de filtros a uma base de dados não compatível (que não possui os mesmos sensores para o qual ele conjunto de filtros foi preparado), o usuário terá uma janela ou popup para indicar quais camadas de filtro se aplicarão a qual sensor, e descartar os conjuntos de camadas que não serão úteis.

Um esboço de como deverá ser o formato dos conjuntos de filtros:

```json
{
  "sensores": [
    "sensor_exemplo_1",
    "sensor_exemplo_2",
    "sensor_exemplo_3",
    ...
  ],
  "filtros": [
    {
      "sensor": "sensor_tal",
      "camadas": [
        {
          "algorítmo": "algoritmo tal",
          "tipo": "tipo tal",
          // lista de coeficientes do filtro (e isso varia de filtro para filtro)
        },
        {
          "algorítmo": "algoritmo tal",
          "tipo": "tipo tal",
          // lista de coeficientes do filtro (e isso varia de filtro para filtro)
        },
        {
          "algorítmo": "algoritmo tal",
          "tipo": "tipo tal",
          // lista de coeficientes do filtro (e isso varia de filtro para filtro)
        },
        ...
      ]
    },
    ... // cada sensor terá sua camada de filtros
  ]
}
```

# Fontes de dados

Podem haver duas possíveis fontes de dados: um simulador, ou um embarcado de fato pegando dados em tempo real de um conjunto de sensores. De qualquer forma, como já descrito, o padrão é que essa fonte de dados primeiro listará a fonte de sensores que está utilizando, a taxa de amostragem, e depois começará a enviar os dados em lotes.

Não será permitod a adição de mais de uma fonte de dados ao mesmo tempo, por motivos de simplicidade. Por padrão, ao informar uma fonte de dados, o usuário está autorizando que uma nova base de dados seja criada. Então após estabelecer a conexão com a fonte de dados, o programa deve pedir ao usuário para que ele informe qual será o nome da nova base de dados.