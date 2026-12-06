"""Modelo de domínio: enums e dataclasses compartilhados pelo núcleo."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class TipoSensor(str, Enum):
    """Tipo físico inferido para um sensor a partir do valor de exemplo.

    ``REAL`` aceita inteiros e floats; ``INTEGER`` aceita apenas inteiros
    (floats sem parte fracionária são convertidos).
    """

    REAL = "REAL"
    INTEGER = "INTEGER"


class TipoFiltro(str, Enum):
    """Tipo de resposta em frequência de um filtro digital.

    O valor textual é usado no JSON de filtros; ``btype`` traduz para a
    nomenclatura do ``scipy.signal``.
    """

    PASSA_BAIXA = "passa_baixa"
    PASSA_ALTA = "passa_alta"
    PASSA_FAIXA = "passa_faixa"
    REJEITA_FAIXA = "rejeita_faixa"

    @property
    def rotulo(self) -> str:
        """Rótulo em PT-BR exibido no seletor de tipo do cartão."""
        return {
            TipoFiltro.PASSA_BAIXA: "Passa-baixa",
            TipoFiltro.PASSA_ALTA: "Passa-alta",
            TipoFiltro.PASSA_FAIXA: "Passa-faixa",
            TipoFiltro.REJEITA_FAIXA: "Rejeita-faixa",
        }[self]

    @property
    def btype(self) -> str:
        """Nome do tipo equivalente aceito por ``scipy.signal``."""
        return {
            TipoFiltro.PASSA_BAIXA: "lowpass",
            TipoFiltro.PASSA_ALTA: "highpass",
            TipoFiltro.PASSA_FAIXA: "bandpass",
            TipoFiltro.REJEITA_FAIXA: "bandstop",
        }[self]


class TipoGrafico(str, Enum):
    """Tipos de painel disponíveis na grade de gráficos.

    ``T_E``/``T_S`` são sinais no tempo (entrada/saída), ``Z_E``/``Z_S`` são
    espectros, ``IMPULSO`` é a resposta ao impulso e ``RESPOSTA_FREQ`` agrupa
    a resposta em frequência e o mapa de polos/zeros.
    """

    T_E = "T_E"
    Z_E = "Z_E"
    T_S = "T_S"
    Z_S = "Z_S"
    IMPULSO = "IMPULSO"
    RESPOSTA_FREQ = "RESPOSTA_FREQ"

    @property
    def rotulo(self) -> str:
        """Rótulo curto do toggle correspondente na barra de ferramentas."""
        return {
            TipoGrafico.T_E: "T_e",
            TipoGrafico.Z_E: "Z_e",
            TipoGrafico.T_S: "T_s",
            TipoGrafico.Z_S: "Z_s",
            TipoGrafico.IMPULSO: "h[n]",
            TipoGrafico.RESPOSTA_FREQ: "|H(f)|",
        }[self]


class EstadoColeta(str, Enum):
    """Estados do ciclo de vida de uma sessão de coleta.

    O valor textual é exibido na barra de status. A transição entre estados é
    responsabilidade de :class:`servicos.sessao.SessaoColeta`.
    """

    DESCONECTADO = "Desconectado"
    CONECTANDO = "Conectando"
    AGUARDANDO_CABECALHO = "Aguardando cabeçalho"
    AGUARDANDO_NOME = "Aguardando nome"
    COLETANDO = "Coletando"
    FINALIZANDO = "Finalizando"


@dataclass(frozen=True)
class Sensor:
    """Metadados imutáveis de um sensor declarado pela fonte.

    Attributes:
        nome: Nome original informado pela fonte (chave nas mensagens JSON).
        minimo: Menor valor esperado, usado como referência do eixo Y.
        maximo: Maior valor esperado, usado como referência do eixo Y.
        tipo: Tipo inferido a partir de ``exemplo``.
        exemplo: Valor de exemplo que definiu o tipo; guardado por rastreabilidade.
        unidade: Unidade informada pelo usuário (opcional).
        coluna: Nome físico da coluna no SQLite, gerado por
            :func:`core.persistencia.cabecalho.gerar_colunas`.
    """

    nome: str
    minimo: float
    maximo: float
    tipo: TipoSensor
    exemplo: float | int
    unidade: str | None = None
    coluna: str = ""

    def com(self, **mudancas) -> "Sensor":
        """Devolve uma cópia do sensor com os campos indicados substituídos.

        Args:
            **mudancas: Pares ``campo=valor`` válidos para :class:`Sensor`.

        Returns:
            Um novo :class:`Sensor`; o original permanece inalterado.
        """
        dados = {
            "nome": self.nome,
            "minimo": self.minimo,
            "maximo": self.maximo,
            "tipo": self.tipo,
            "exemplo": self.exemplo,
            "unidade": self.unidade,
            "coluna": self.coluna,
        }
        dados.update(mudancas)
        return Sensor(**dados)


@dataclass
class Cabecalho:
    """Metadados internos de uma base, persistidos em ``cabecalho.json``.

    Attributes:
        nome: Nome exibido e usado como diretório da base.
        taxa_amostragem_hz: Taxa de amostragem comum a todos os sensores.
        sensores: Sensores da base, já com ``coluna`` preenchida.
        criado_em: Data/hora ISO-8601 com fuso.
        n_amostras: Quantidade total de amostras (atualizada ao finalizar).
        versao_schema: Versão do formato; atualmente ``1``.
        app: Nome e versão do aplicativo que criou a base.
        origem: Metadados da fonte (TCP ou importação), quando disponíveis.
    """

    nome: str
    taxa_amostragem_hz: float
    sensores: list[Sensor]
    criado_em: str
    n_amostras: int = 0
    versao_schema: int = 1
    app: dict = field(default_factory=dict)
    origem: dict | None = None

    def sensores_por_nome(self) -> dict[str, Sensor]:
        """Indexa os sensores pelo nome original.

        Returns:
            Dicionário ``nome -> Sensor`` na ordem do cabeçalho.
        """
        return {sensor.nome: sensor for sensor in self.sensores}


@dataclass
class Base:
    """Base de dados ativa: pasta, cabeçalho e indicador de efemeridade.

    Bases efêmeras são importações ainda não salvas, guardadas em
    ``arquivos/.temporarios/<uuid>/`` e descartadas ao fechar.
    """

    nome: str
    pasta: Path
    cabecalho: Cabecalho
    efemera: bool = False

    @property
    def caminho_dados(self) -> Path:
        """Caminho do arquivo SQLite definitivo da base."""
        return self.pasta / "dados.sqlite"

    @property
    def taxa_amostragem_hz(self) -> float:
        """Atalho para a taxa de amostragem do cabeçalho."""
        return self.cabecalho.taxa_amostragem_hz


@dataclass
class CamadaFiltro:
    """Uma camada (filtro) da cadeia em série de um sensor.

    Attributes:
        algoritmo: Chave do algoritmo no catálogo (ex.: ``butterworth``).
        tipo: Tipo de resposta (LP/HP/BP/BS) ou ``None`` para filtros sem tipo.
        parametros: Parâmetros editáveis do cartão.
        coeficientes: Coeficientes projetados no formato ``sos``/``tf`` ou
            ``sem_coeficientes`` para a mediana.
    """

    algoritmo: str
    tipo: TipoFiltro | None = None
    parametros: dict = field(default_factory=dict)
    coeficientes: dict | None = None

    def copiar(self) -> "CamadaFiltro":
        """Cria uma cópia profunda da camada (parâmetros e coeficientes)."""
        return CamadaFiltro(
            algoritmo=self.algoritmo,
            tipo=self.tipo,
            parametros=dict(self.parametros),
            coeficientes=_copiar_coeficientes(self.coeficientes),
        )


def _copiar_coeficientes(coeficientes: dict | None) -> dict | None:
    """Copia recursivamente listas de coeficientes, sem compartilhar arrays."""
    if coeficientes is None:
        return None
    copia: dict = {}
    for chave, valor in coeficientes.items():
        if isinstance(valor, list):
            copia[chave] = [
                (list(item) if isinstance(item, (list, tuple)) else item)
                for item in valor
            ]
        else:
            copia[chave] = valor
    return copia


@dataclass
class CadeiaFiltros:
    """Cascata de filtros (em série) associada a um sensor.

    A ordem de ``camadas`` é a ordem de processamento: índice 0 é aplicado
    primeiro. A cadeia vive apenas em memória e é exportada separadamente.
    """

    sensor: str
    camadas: list[CamadaFiltro] = field(default_factory=list)

    def copiar(self) -> "CadeiaFiltros":
        """Cria uma cópia independente da cadeia e de suas camadas."""
        return CadeiaFiltros(self.sensor, [camada.copiar() for camada in self.camadas])

    def adicionar(self, camada: CamadaFiltro) -> None:
        """Acrescenta uma camada ao final da cascata."""
        self.camadas.append(camada)

    def remover(self, indice: int) -> None:
        """Remove a camada na posição ``indice``."""
        del self.camadas[indice]

    def mover(self, origem: int, destino: int) -> None:
        """Move a camada de ``origem`` para ``destino``, preservando as demais."""
        camada = self.camadas.pop(origem)
        self.camadas.insert(destino, camada)

    def tem_mediana(self) -> bool:
        """Indica se a cadeia contém a mediana (filtro não linear)."""
        return any(camada.algoritmo == "mediana" for camada in self.camadas)

    def tem_linear(self) -> bool:
        """Indica se há ao menos uma camada linear na cadeia."""
        return any(camada.algoritmo != "mediana" for camada in self.camadas)

    def tem_fir_e_iir(self) -> bool:
        """Indica se a cadeia mistura camadas FIR (média móvel) e IIR."""
        tem_iir = False
        tem_fir = False
        for camada in self.camadas:
            if camada.algoritmo == "mediana":
                continue
            if camada.algoritmo in {"media_movel"}:
                tem_fir = True
            else:
                tem_iir = True
        return tem_fir and tem_iir
