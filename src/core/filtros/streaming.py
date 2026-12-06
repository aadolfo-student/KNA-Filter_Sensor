"""Processamento incremental da cascata de filtros, com estado por camada."""

from __future__ import annotations

import statistics
from collections import deque
from typing import Sequence

import numpy as np

from core.erros import ErroFiltro
from core.modelo import CamadaFiltro


class _ProcessadorSOS:
    """Aplica seções biquad SOS mantendo dois históricos por seção."""

    def __init__(self, sos) -> None:
        array = np.asarray(sos, dtype=np.float64)
        if array.ndim != 2 or array.shape[1] != 6:
            raise ErroFiltro("Seções SOS inválidas.")
        self._coeficientes: list[tuple[float, float, float, float, float]] = []
        for secao in array:
            a0 = float(secao[3])
            if a0 == 0 or not np.isfinite(a0):
                raise ErroFiltro("Seção SOS com a0 inválido.")
            self._coeficientes.append(
                (
                    float(secao[0] / a0),
                    float(secao[1] / a0),
                    float(secao[2] / a0),
                    float(secao[4] / a0),
                    float(secao[5] / a0),
                )
            )
        self.reiniciar()

    def reiniciar(self) -> None:
        """Zera os históricos de todas as seções."""
        quantidade = len(self._coeficientes)
        self._x1 = [0.0] * quantidade
        self._x2 = [0.0] * quantidade
        self._y1 = [0.0] * quantidade
        self._y2 = [0.0] * quantidade

    def processar_amostra(self, entrada: float) -> float:
        """Processa uma amostra por todas as seções, em sequência."""
        sinal = float(entrada)
        x1 = self._x1
        x2 = self._x2
        y1 = self._y1
        y2 = self._y2
        for indice, (b0, b1, b2, a1, a2) in enumerate(self._coeficientes):
            saida = b0 * sinal + b1 * x1[indice] + b2 * x2[indice]
            saida -= a1 * y1[indice] + a2 * y2[indice]
            x2[indice] = x1[indice]
            x1[indice] = sinal
            y2[indice] = y1[indice]
            y1[indice] = saida
            sinal = saida
        return sinal


class _ProcessadorTF:
    """Recorrência direta de uma função de transferência ``b``/``a``."""

    def __init__(self, b, a) -> None:
        self._b = np.asarray(b, dtype=np.float64).ravel()
        self._a = np.asarray(a, dtype=np.float64).ravel()
        if self._b.size == 0 or self._a.size == 0:
            raise ErroFiltro("Coeficientes b/a vazios.")
        a0 = float(self._a[0])
        if a0 == 0 or not np.isfinite(a0):
            raise ErroFiltro("Coeficiente a0 inválido.")
        self._b = self._b / a0
        self._a = self._a / a0
        self.reiniciar()

    def reiniciar(self) -> None:
        """Zera os históricos de entrada e saída."""
        self._historico_x = [0.0] * (self._b.size - 1)
        self._historico_y = [0.0] * (self._a.size - 1)

    def processar_amostra(self, entrada: float) -> float:
        """Calcula ``y[n]`` e atualiza os históricos deslizantes."""
        sinal = float(entrada)
        saida = float(self._b[0]) * sinal
        for indice in range(1, self._b.size):
            saida += float(self._b[indice]) * self._historico_x[indice - 1]
        for indice in range(1, self._a.size):
            saida -= float(self._a[indice]) * self._historico_y[indice - 1]
        if self._historico_x:
            self._historico_x.insert(0, sinal)
            self._historico_x.pop()
        if self._historico_y:
            self._historico_y.insert(0, saida)
            self._historico_y.pop()
        return saida


class _ProcessadorMediaMovel:
    """Média móvel com buffer circular e soma corrente (O(1) por amostra)."""

    def __init__(self, janela: int) -> None:
        if janela < 1:
            raise ErroFiltro("Janela da média móvel inválida.")
        self._janela = int(janela)
        self._buffer: deque[float] = deque()
        self._soma = 0.0

    def reiniciar(self) -> None:
        """Esvazia o buffer e zera a soma corrente."""
        self._buffer.clear()
        self._soma = 0.0

    def processar_amostra(self, entrada: float) -> float:
        """Acrescenta uma amostra e devolve a média da janela corrente."""
        valor = float(entrada)
        if len(self._buffer) == self._janela:
            self._soma -= self._buffer.popleft()
        self._buffer.append(valor)
        self._soma += valor
        return self._soma / self._janela


class _ProcessadorMediana:
    """Mediana de janela deslizante, recalculada a cada amostra.

    A operação é não linear e não possui função de transferência; por isso
    não participa dos cálculos de equação/impulso/resposta em frequência.
    """

    def __init__(self, janela: int) -> None:
        if janela < 1:
            raise ErroFiltro("Janela da mediana inválida.")
        self._janela = int(janela)
        self._buffer: deque[float] = deque()

    def reiniciar(self) -> None:
        """Esvazia o buffer da janela."""
        self._buffer.clear()

    def processar_amostra(self, entrada: float) -> float:
        """Acrescenta uma amostra e devolve a mediana da janela corrente."""
        valor = float(entrada)
        if len(self._buffer) == self._janela:
            self._buffer.popleft()
        self._buffer.append(valor)
        return float(statistics.median(self._buffer))


def _janela_inteira(camada: CamadaFiltro) -> int:
    """Lê o parâmetro ``janela`` como inteiro, rejeitando valores inválidos."""
    valor = (camada.parametros or {}).get("janela")
    if isinstance(valor, bool) or valor is None:
        raise ErroFiltro("Janela do filtro inválida.")
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    if isinstance(valor, int):
        return valor
    raise ErroFiltro("Janela do filtro inválida.")


def _criar_processador(camada: CamadaFiltro):
    """Instancia o processador adequado ao algoritmo/formato da camada."""
    coeficientes = camada.coeficientes
    if not isinstance(coeficientes, dict):
        raise ErroFiltro(
            f"O filtro '{camada.algoritmo}' não possui coeficientes projetados."
        )
    formato = coeficientes.get("formato")
    if camada.algoritmo == "mediana":
        janela = _janela_inteira(camada)
        if janela < 1:
            raise ErroFiltro("Janela da mediana inválida.")
        return _ProcessadorMediana(janela)
    if camada.algoritmo == "media_movel":
        janela = _janela_inteira(camada)
        if janela < 1:
            raise ErroFiltro("Janela da média móvel inválida.")
        return _ProcessadorMediaMovel(janela)
    if formato == "sos":
        return _ProcessadorSOS(coeficientes.get("sos"))
    if formato == "tf":
        return _ProcessadorTF(coeficientes.get("b"), coeficientes.get("a"))
    raise ErroFiltro(
        f"Formato de coeficientes desconhecido em '{camada.algoritmo}'."
    )


class ProcessadorCadeia:
    """Aplica as camadas, em ordem, mantendo o estado entre lotes.

    Cada instância pertence a um sensor/cadeia. Ao adicionar, remover, editar
    ou reordenar camadas, crie um novo processador (ou chame :meth:`reiniciar`)
    para que a saída recomece sem reaproveitar estados antigos.
    """

    def __init__(self, camadas: Sequence[CamadaFiltro]) -> None:
        self._camadas = list(camadas)
        self._processadores = []
        self.reiniciar()

    @property
    def camadas(self) -> list[CamadaFiltro]:
        """Cópia da lista de camadas na ordem de processamento."""
        return list(self._camadas)

    def reiniciar(self) -> None:
        """Recria os processadores, zerando todo o estado da cadeia."""
        self._processadores = [
            _criar_processador(camada) for camada in self._camadas
        ]

    def processar_amostra(self, entrada: float) -> float:
        """Aplica uma amostra por todas as camadas e devolve a saída final."""
        sinal = float(entrada)
        for processador in self._processadores:
            sinal = processador.processar_amostra(sinal)
        return sinal

    def processar(self, dados) -> np.ndarray:
        """Processa um vetor de amostras preservando o estado entre chamadas."""
        array = np.asarray(dados, dtype=np.float64).ravel()
        saida = np.empty_like(array)
        for indice, valor in enumerate(array):
            saida[indice] = self.processar_amostra(float(valor))
        return saida


def processar_cadeia(camadas: Sequence[CamadaFiltro], dados) -> np.ndarray:
    """Processa um vetor do início, com estado inicial zerado."""
    return ProcessadorCadeia(camadas).processar(dados)


def processar_com_aquecimento(
    camadas: Sequence[CamadaFiltro],
    dados,
    n_exibicao: int,
) -> np.ndarray:
    """Processa ``dados`` (aquecimento + janela) e devolve apenas a janela final.

    Usado na navegação por base salva: o prefixo de aquecimento reduz o
    transiente, mas não é exibido.

    Args:
        camadas: Camadas da cadeia, na ordem de processamento.
        dados: Vetor que contém o prefixo de aquecimento seguido da janela.
        n_exibicao: Quantidade de amostras finais a devolver.

    Returns:
        As ``n_exibicao`` últimas amostras filtradas (vazio se ``n_exibicao``
        for menor ou igual a zero).
    """
    array = np.asarray(dados, dtype=np.float64).ravel()
    if n_exibicao <= 0:
        return np.empty(0, dtype=np.float64)
    saida = ProcessadorCadeia(camadas).processar(array)
    return saida[-n_exibicao:]
