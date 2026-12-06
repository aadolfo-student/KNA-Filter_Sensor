"""Catálogo de algoritmos de filtro, parâmetros, defaults e validação."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from core.erros import ErroFiltro
from core.modelo import CamadaFiltro, TipoFiltro
from infra.constantes import FREQ_MINIMA_VALIDA_HZ


@dataclass(frozen=True)
class MetaAlgoritmo:
    """Descreve quais parâmetros e comportamentos um algoritmo possui.

    Os sinalizadores controlam quais campos aparecem no cartão e como o
    filtro participa dos cálculos lineares.

    Attributes:
        chave: Identificador usado no JSON e no catálogo.
        rotulo: Nome exibido na interface.
        tem_tipo: Se aceita LP/HP/BP/BS.
        tem_ordem: Se aceita ordem.
        tem_ripple: Se aceita ripple em dB (Chebyshev I).
        tem_atenuacao: Se aceita atenuação em dB (Chebyshev II).
        tem_janela: Se aceita janela em amostras.
        janela_impar: Se a janela deve ser ímpar (mediana).
        linear: Se é um sistema LTI (a mediana não é).
        usa_sos: Se os coeficientes são projetados em seções SOS.
    """

    chave: str
    rotulo: str
    tem_tipo: bool
    tem_ordem: bool
    tem_ripple: bool
    tem_atenuacao: bool
    tem_janela: bool
    janela_impar: bool
    linear: bool
    usa_sos: bool


# Catálogo na ordem em que os algoritmos aparecem no diálogo "Novo filtro".
ALGORITMOS: dict[str, MetaAlgoritmo] = {
    "butterworth": MetaAlgoritmo(
        "butterworth", "Butterworth", True, True, False, False, False, False, True, True
    ),
    "chebyshev1": MetaAlgoritmo(
        "chebyshev1", "Chebyshev I", True, True, True, False, False, False, True, True
    ),
    "chebyshev2": MetaAlgoritmo(
        "chebyshev2", "Chebyshev II", True, True, False, True, False, False, True, True
    ),
    "media_movel": MetaAlgoritmo(
        "media_movel", "Média móvel", False, False, False, False, True, False, True, False
    ),
    "mediana": MetaAlgoritmo(
        "mediana", "Mediana", False, False, False, False, True, True, False, False
    ),
    "ema": MetaAlgoritmo(
        "ema", "EMA", False, False, False, False, False, False, True, False
    ),
}

ALGORITMOS_ORDENADOS: list[str] = list(ALGORITMOS)


def obter_meta(algoritmo: str) -> MetaAlgoritmo:
    """Devolve os metadados do algoritmo ou levanta :class:`ErroFiltro`."""
    try:
        return ALGORITMOS[algoritmo]
    except KeyError as exc:
        raise ErroFiltro(f"Algoritmo de filtro desconhecido: '{algoritmo}'.") from exc


def _parametros_vazios() -> dict:
    return {
        "ordem": None,
        "ripple_db": None,
        "atenuacao_db": None,
        "f_baixa_hz": None,
        "f_alta_hz": None,
        "janela": None,
        "f_corte_hz": None,
    }


def parametros_padrao(algoritmo: str, fs: float) -> dict:
    """Gera parâmetros válidos iniciais para o algoritmo na taxa ``fs``.

    Os padrões seguem o plano: ordem 4, ripple 1 dB, atenuação 40 dB,
    frequência ``fs/10`` e janelas 16 (média móvel) e 5 (mediana).

    Raises:
        ErroFiltro: Se o algoritmo não existe ou ``fs`` é inválida.
    """
    meta = obter_meta(algoritmo)
    if not isinstance(fs, (int, float)) or isinstance(fs, bool) or fs <= 0:
        raise ErroFiltro("Taxa de amostragem inválida para criar o filtro.")
    fs = float(fs)
    parametros = _parametros_vazios()
    frequencia = fs / 10.0
    if meta.tem_ordem:
        parametros["ordem"] = 4
    if meta.tem_ripple:
        parametros["ripple_db"] = 1.0
    if meta.tem_atenuacao:
        parametros["atenuacao_db"] = 40.0
    if algoritmo in {"butterworth", "chebyshev1", "chebyshev2"}:
        parametros["f_baixa_hz"] = frequencia
    elif algoritmo == "ema":
        parametros["f_corte_hz"] = frequencia
    elif algoritmo == "media_movel":
        parametros["janela"] = 16
    elif algoritmo == "mediana":
        parametros["janela"] = 5
    return parametros


def criar_camada(algoritmo: str, fs: float) -> CamadaFiltro:
    """Cria uma camada com parâmetros padrão e sem coeficientes projetados."""
    meta = obter_meta(algoritmo)
    tipo = TipoFiltro.PASSA_BAIXA if meta.tem_tipo else None
    return CamadaFiltro(
        algoritmo=algoritmo,
        tipo=tipo,
        parametros=parametros_padrao(algoritmo, fs),
        coeficientes=None,
    )


def _numero(parametros: dict, chave: str) -> float | None:
    """Lê um parâmetro numérico finito; devolve ``None`` se inválido/ausente."""
    valor = parametros.get(chave)
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    if isinstance(valor, float) and not math.isfinite(valor):
        return None
    return float(valor)


def _inteiro(parametros: dict, chave: str) -> int | None:
    """Lê um parâmetro inteiro (aceita float sem parte fracionária)."""
    valor = parametros.get(chave)
    if valor is None:
        return None
    if isinstance(valor, bool):
        return None
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    if isinstance(valor, int):
        return valor
    return None


def alfa_ema(f_corte_hz: float, fs: float) -> float:
    """Calcula o alfa do EMA: ``1 - exp(-2*pi*fc/fs)``, limitado a (0, 1)."""
    if fs <= 0:
        raise ErroFiltro("Taxa de amostragem inválida para o EMA.")
    alfa = 1.0 - math.exp(-2.0 * math.pi * float(f_corte_hz) / float(fs))
    return min(max(alfa, 1e-12), 1.0 - 1e-12)


def _validar_frequencia(valor: float | None, fs: float, campo: str) -> list[str]:
    """Valida uma frequência de corte contra ``FREQ_MINIMA_VALIDA_HZ`` e fs/2."""
    if valor is None:
        return [f"Informe a {campo}."]
    if valor < FREQ_MINIMA_VALIDA_HZ:
        return [
            f"A {campo} deve ser pelo menos {FREQ_MINIMA_VALIDA_HZ:g} Hz."
        ]
    if valor >= fs / 2.0:
        return [f"A {campo} deve ser menor que fs/2 ({fs / 2.0:g} Hz)."]
    return []


def validar_camada(camada: CamadaFiltro, fs: float | None) -> list[str]:
    """Retorna a lista de erros do cartão (vazia quando válido)."""
    try:
        meta = obter_meta(camada.algoritmo)
    except ErroFiltro as exc:
        return [str(exc)]

    if fs is None or not isinstance(fs, (int, float)) or isinstance(fs, bool) or fs <= 0:
        return ["Taxa de amostragem desconhecida (sem base ativa)."]
    fs = float(fs)

    erros: list[str] = []
    parametros = camada.parametros or {}

    if meta.tem_tipo:
        if camada.tipo not in {
            TipoFiltro.PASSA_BAIXA,
            TipoFiltro.PASSA_ALTA,
            TipoFiltro.PASSA_FAIXA,
            TipoFiltro.REJEITA_FAIXA,
        }:
            erros.append("Selecione um tipo de filtro válido.")

    if meta.tem_ordem:
        ordem = _inteiro(parametros, "ordem")
        if ordem is None or not 1 <= ordem <= 12:
            erros.append("A ordem deve ser um inteiro entre 1 e 12.")

    if meta.tem_ripple:
        ripple = _numero(parametros, "ripple_db")
        if ripple is None or not 0.01 <= ripple <= 10.0:
            erros.append("O ripple deve estar entre 0,01 e 10 dB.")

    if meta.tem_atenuacao:
        atenuacao = _numero(parametros, "atenuacao_db")
        if atenuacao is None or not 0.01 <= atenuacao <= 200.0:
            erros.append("A atenuação deve estar entre 0,01 e 200 dB.")

    if camada.algoritmo in {"butterworth", "chebyshev1", "chebyshev2"}:
        tipo = camada.tipo
        if tipo in {TipoFiltro.PASSA_BAIXA, TipoFiltro.PASSA_FAIXA, TipoFiltro.REJEITA_FAIXA}:
            erros.extend(
                _validar_frequencia(
                    _numero(parametros, "f_baixa_hz"), fs, "frequência baixa"
                )
            )
        if tipo in {TipoFiltro.PASSA_ALTA, TipoFiltro.PASSA_FAIXA, TipoFiltro.REJEITA_FAIXA}:
            erros.extend(
                _validar_frequencia(
                    _numero(parametros, "f_alta_hz"), fs, "frequência alta"
                )
            )
        if tipo in {TipoFiltro.PASSA_FAIXA, TipoFiltro.REJEITA_FAIXA}:
            baixa = _numero(parametros, "f_baixa_hz")
            alta = _numero(parametros, "f_alta_hz")
            if baixa is not None and alta is not None and baixa >= alta:
                erros.append("A frequência baixa deve ser menor que a alta.")

    if camada.algoritmo == "media_movel":
        janela = _inteiro(parametros, "janela")
        if janela is None or not 1 <= janela <= 100_000:
            erros.append("A janela deve ser um inteiro entre 1 e 100000.")

    if camada.algoritmo == "mediana":
        janela = _inteiro(parametros, "janela")
        if janela is None or not 3 <= janela <= 100_001:
            erros.append("A janela deve ser um inteiro entre 3 e 100001.")
        elif janela % 2 == 0:
            erros.append("A janela da mediana deve ser ímpar.")

    if camada.algoritmo == "ema":
        f_corte = _numero(parametros, "f_corte_hz")
        erros.extend(_validar_frequencia(f_corte, fs, "frequência de corte"))

    return erros


def duracao_janela(janela: int, fs: float) -> float:
    """Converte uma janela em amostras para segundos (``janela / fs``)."""
    if fs <= 0:
        return 0.0
    return float(janela) / float(fs)


def frequencias_usadas(camada: CamadaFiltro) -> tuple[str, list[str]]:
    """Campos de frequência visíveis/habilitados no cartão.

    Retorna ``(tipo_de_campo, campos)``; para algoritmos sem tipo, a lista é vazia.
    """
    if not obter_meta(camada.algoritmo).tem_tipo:
        return ("nenhuma", [])
    tipo = camada.tipo
    if tipo is TipoFiltro.PASSA_BAIXA:
        return ("baixa", ["f_baixa_hz"])
    if tipo is TipoFiltro.PASSA_ALTA:
        return ("alta", ["f_alta_hz"])
    if tipo in {TipoFiltro.PASSA_FAIXA, TipoFiltro.REJEITA_FAIXA}:
        return ("ambas", ["f_baixa_hz", "f_alta_hz"])
    return ("ambas", ["f_baixa_hz", "f_alta_hz"])
