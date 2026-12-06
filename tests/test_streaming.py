from __future__ import annotations

import numpy as np
from scipy import signal

from kna_filter_sensor.core.filtros.catalogo import criar_camada
from kna_filter_sensor.core.filtros.projeto import projetar
from kna_filter_sensor.core.filtros.streaming import (
    ProcessadorCadeia,
    processar_cadeia,
)
from kna_filter_sensor.core.modelo import CadeiaFiltros


def amostras(n: int = 500) -> np.ndarray:
    rng = np.random.default_rng(42)
    return rng.normal(size=n)


def test_sos_igual_scipy_e_juncao_de_lotes() -> None:
    fs = 1000.0
    camada = criar_camada("butterworth", fs)
    sos = np.asarray(projetar(camada, fs)["sos"])
    cadeia = CadeiaFiltros("s", [camada])
    dados = amostras()
    esperado = signal.sosfilt(sos, dados)
    obtido = processar_cadeia(cadeia.camadas, dados)
    assert np.allclose(obtido, esperado, rtol=1e-9, atol=1e-9)

    processador = ProcessadorCadeia(cadeia.camadas)
    partes = [
        processador.processar(dados[:100]),
        processador.processar(dados[100:313]),
        processador.processar(dados[313:]),
    ]
    obtido_lotes = np.concatenate(partes)
    assert np.allclose(obtido_lotes, esperado, rtol=1e-9, atol=1e-9)


def test_ema_igual_lfilter() -> None:
    fs = 100.0
    camada = criar_camada("ema", fs)
    coef = projetar(camada, fs)
    cadeia = CadeiaFiltros("s", [camada])
    dados = amostras()
    esperado = signal.lfilter(coef["b"], coef["a"], dados)
    obtido = processar_cadeia(cadeia.camadas, dados)
    assert np.allclose(obtido, esperado, rtol=1e-9, atol=1e-9)


def test_media_movel() -> None:
    fs = 100.0
    camada = criar_camada("media_movel", fs)
    camada.parametros["janela"] = 4
    camada.coeficientes = projetar(camada, fs)
    cadeia = CadeiaFiltros("s", [camada])
    dados = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    obtido = processar_cadeia(cadeia.camadas, dados)
    esperado = signal.lfilter([0.25] * 4, [1.0], dados)
    assert np.allclose(obtido, esperado)


def test_mediana_janela_3() -> None:
    fs = 100.0
    camada = criar_camada("mediana", fs)
    camada.parametros["janela"] = 3
    camada.coeficientes = projetar(camada, fs)
    cadeia = CadeiaFiltros("s", [camada])
    dados = np.array([5.0, 1.0, 3.0, 2.0, 10.0])
    obtido = processar_cadeia(cadeia.camadas, dados)
    assert obtido.tolist() == [5.0, 3.0, 3.0, 2.0, 3.0]


def test_reset_reinicia_estado() -> None:
    fs = 1000.0
    camada = criar_camada("butterworth", fs)
    camada.coeficientes = projetar(camada, fs)
    processador = ProcessadorCadeia([camada])
    dados = amostras(100)
    a = processador.processar(dados)
    processador.reiniciar()
    b = processador.processar(dados)
    assert np.allclose(a, b)
