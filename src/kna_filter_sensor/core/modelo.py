"""Modelo de domínio: enums e dataclasses compartilhados pelo núcleo."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class TipoSensor(str, Enum):
    REAL = "REAL"
    INTEGER = "INTEGER"


class TipoFiltro(str, Enum):
    PASSA_BAIXA = "passa_baixa"
    PASSA_ALTA = "passa_alta"
    PASSA_FAIXA = "passa_faixa"
    REJEITA_FAIXA = "rejeita_faixa"

    @property
    def rotulo(self) -> str:
        return {
            TipoFiltro.PASSA_BAIXA: "Passa-baixa",
            TipoFiltro.PASSA_ALTA: "Passa-alta",
            TipoFiltro.PASSA_FAIXA: "Passa-faixa",
            TipoFiltro.REJEITA_FAIXA: "Rejeita-faixa",
        }[self]

    @property
    def btype(self) -> str:
        return {
            TipoFiltro.PASSA_BAIXA: "lowpass",
            TipoFiltro.PASSA_ALTA: "highpass",
            TipoFiltro.PASSA_FAIXA: "bandpass",
            TipoFiltro.REJEITA_FAIXA: "bandstop",
        }[self]


class TipoGrafico(str, Enum):
    T_E = "T_E"
    Z_E = "Z_E"
    T_S = "T_S"
    Z_S = "Z_S"
    IMPULSO = "IMPULSO"
    RESPOSTA_FREQ = "RESPOSTA_FREQ"

    @property
    def rotulo(self) -> str:
        return {
            TipoGrafico.T_E: "T_e",
            TipoGrafico.Z_E: "Z_e",
            TipoGrafico.T_S: "T_s",
            TipoGrafico.Z_S: "Z_s",
            TipoGrafico.IMPULSO: "h[n]",
            TipoGrafico.RESPOSTA_FREQ: "|H(f)|",
        }[self]


class EstadoColeta(str, Enum):
    DESCONECTADO = "Desconectado"
    CONECTANDO = "Conectando"
    AGUARDANDO_CABECALHO = "Aguardando cabeçalho"
    AGUARDANDO_NOME = "Aguardando nome"
    COLETANDO = "Coletando"
    FINALIZANDO = "Finalizando"


@dataclass(frozen=True)
class Sensor:
    nome: str
    minimo: float
    maximo: float
    tipo: TipoSensor
    exemplo: float | int
    unidade: str | None = None
    coluna: str = ""

    def com(self, **mudancas) -> "Sensor":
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
    nome: str
    taxa_amostragem_hz: float
    sensores: list[Sensor]
    criado_em: str
    n_amostras: int = 0
    versao_schema: int = 1
    app: dict = field(default_factory=dict)
    origem: dict | None = None

    def sensores_por_nome(self) -> dict[str, Sensor]:
        return {sensor.nome: sensor for sensor in self.sensores}


@dataclass
class Base:
    nome: str
    pasta: Path
    cabecalho: Cabecalho
    efemera: bool = False

    @property
    def caminho_dados(self) -> Path:
        return self.pasta / "dados.sqlite"

    @property
    def taxa_amostragem_hz(self) -> float:
        return self.cabecalho.taxa_amostragem_hz


@dataclass
class CamadaFiltro:
    algoritmo: str
    tipo: TipoFiltro | None = None
    parametros: dict = field(default_factory=dict)
    coeficientes: dict | None = None

    def copiar(self) -> "CamadaFiltro":
        return CamadaFiltro(
            algoritmo=self.algoritmo,
            tipo=self.tipo,
            parametros=dict(self.parametros),
            coeficientes=_copiar_coeficientes(self.coeficientes),
        )


def _copiar_coeficientes(coeficientes: dict | None) -> dict | None:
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
    sensor: str
    camadas: list[CamadaFiltro] = field(default_factory=list)

    def copiar(self) -> "CadeiaFiltros":
        return CadeiaFiltros(self.sensor, [camada.copiar() for camada in self.camadas])

    def adicionar(self, camada: CamadaFiltro) -> None:
        self.camadas.append(camada)

    def remover(self, indice: int) -> None:
        del self.camadas[indice]

    def mover(self, origem: int, destino: int) -> None:
        camada = self.camadas.pop(origem)
        self.camadas.insert(destino, camada)

    def tem_mediana(self) -> bool:
        return any(camada.algoritmo == "mediana" for camada in self.camadas)

    def tem_linear(self) -> bool:
        return any(camada.algoritmo != "mediana" for camada in self.camadas)

    def tem_fir_e_iir(self) -> bool:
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
