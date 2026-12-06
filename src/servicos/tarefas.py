"""Execução assíncrona de cálculos e importação/exportação no QThreadPool."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from core.filtros.cadeia import (
    RespostaFrequencia,
    RespostaImpulso,
    avaliar_estabilidade,
    fatorar_cadeia,
    polos_cadeia,
    resposta_frequencia,
    resposta_impulso,
    zeros_cadeia,
)
from core.modelo import CadeiaFiltros
from infra.constantes import FFT_MIN_AMOSTRAS, PONTOS_DECIMADOS

log = logging.getLogger(__name__)


class SinaisTarefa(QObject):
    """Sinais emitidos por uma tarefa assíncrona para a thread da UI.

    ``concluida`` entrega o resultado; ``falhou`` entrega a mensagem de erro;
    ``progresso`` é opcional e ``cancelada`` indica cancelamento solicitado.
    """

    concluida = Signal(object)
    falhou = Signal(str)
    progresso = Signal(int)
    cancelada = Signal()


class Tarefa(QRunnable):
    """Executa uma função no ``QThreadPool`` e reporta o resultado por sinais.

    Exceções são logadas e transformadas no sinal ``falhou``; nunca são
    propagadas silenciosamente.
    """

    def __init__(
        self,
        sinais: SinaisTarefa,
        funcao: Callable[..., Any],
        args: tuple,
        kwargs: dict,
        cancelado: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self._sinais = sinais
        self._funcao = funcao
        self._args = args
        self._kwargs = kwargs
        self._cancelado = cancelado or threading.Event()

    def cancelar(self) -> None:
        """Sinaliza cancelamento; a função deve consultar o evento periodicamente."""
        self._cancelado.set()

    def run(self) -> None:
        """Executa a função e emite ``concluida``, ``cancelada`` ou ``falhou``."""
        try:
            if self._cancelado.is_set():
                self._sinais.cancelada.emit()
                return
            resultado = self._funcao(*self._args, **self._kwargs)
            if self._cancelado.is_set():
                self._sinais.cancelada.emit()
            else:
                self._sinais.concluida.emit(resultado)
        except Exception as exc:
            log.exception("Falha na tarefa assíncrona")
            self._sinais.falhou.emit(str(exc))


def executar(funcao: Callable[..., Any], *args, **kwargs) -> tuple[Tarefa, SinaisTarefa]:
    """Agenda ``funcao`` no pool global e devolve a tarefa e seus sinais."""
    sinais = SinaisTarefa()
    tarefa = Tarefa(sinais, funcao, args, kwargs)
    QThreadPool.globalInstance().start(tarefa)
    return tarefa, sinais


def executar_com_progresso(
    funcao: Callable[..., Any], *args, **kwargs
) -> tuple[Tarefa, SinaisTarefa, threading.Event]:
    """Como :func:`executar`, mas devolve também o evento de cancelamento."""
    evento = threading.Event()
    sinais = SinaisTarefa()
    tarefa = Tarefa(sinais, funcao, args, kwargs, cancelado=evento)
    QThreadPool.globalInstance().start(tarefa)
    return tarefa, sinais, evento


# --------------------------------------------------------------- cálculos
def calcular_espectro(dados, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """Calcula o espectro unilateral com janela Hann.

    O número de pontos da FFT é a próxima potência de dois maior ou igual a
    ``max(len(dados), FFT_MIN_AMOSTRAS)``.

    Returns:
        ``(frequencias_hz, magnitude_db)`` com magnitude normalizada pela
        soma da janela.

    Raises:
        ValueError: Se houver menos de ``FFT_MIN_AMOSTRAS`` amostras.
    """
    amostras = np.asarray(dados, dtype=np.float64).ravel()
    if amostras.size < FFT_MIN_AMOSTRAS:
        raise ValueError(
            "Sem dados suficientes ainda, aguarde."
        )
    janela = np.hanning(amostras.size)
    n_fft = 1
    alvo = max(amostras.size, FFT_MIN_AMOSTRAS)
    while n_fft < alvo:
        n_fft *= 2
    espectro = np.fft.rfft(amostras * janela, n=n_fft)
    soma_janela = float(np.sum(janela)) or 1.0
    magnitude = 2.0 * np.abs(espectro) / soma_janela
    with np.errstate(divide="ignore"):
        magnitude_db = 20.0 * np.log10(np.maximum(magnitude, 1e-12))
    frequencias = np.fft.rfftfreq(n_fft, d=1.0 / float(fs))
    return frequencias, magnitude_db


def decimar(
    x, y, max_pontos: int = PONTOS_DECIMADOS
) -> tuple[np.ndarray, np.ndarray]:
    """Reduz dois vetores por passo uniforme para no máximo ``max_pontos``."""
    x_array = np.asarray(x)
    y_array = np.asarray(y)
    if x_array.size <= max_pontos:
        return x_array, y_array
    passo = int(np.ceil(x_array.size / max_pontos))
    return x_array[::passo], y_array[::passo]


def tarefa_impulso(cadeia: CadeiaFiltros, fs: float) -> RespostaImpulso:
    """Wrapper de :func:`core.filtros.cadeia.resposta_impulso` para o pool."""
    return resposta_impulso(cadeia, fs)


def tarefa_resposta_frequencia(
    cadeia: CadeiaFiltros, fs: float
) -> tuple[RespostaFrequencia, np.ndarray, np.ndarray, object]:
    """Calcula resposta em frequência, zeros, polos e estabilidade de uma vez."""
    resposta = resposta_frequencia(cadeia, fs)
    zeros = zeros_cadeia(cadeia, fs)
    polos = polos_cadeia(cadeia, fs)
    estabilidade = avaliar_estabilidade(polos)
    return resposta, zeros, polos, estabilidade


def tarefa_fatorar(cadeia: CadeiaFiltros, fs: float) -> str:
    """Wrapper de :func:`core.filtros.cadeia.fatorar_cadeia` para o pool."""
    return fatorar_cadeia(cadeia, fs)
