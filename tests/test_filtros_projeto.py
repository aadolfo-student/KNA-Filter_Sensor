from __future__ import annotations

import numpy as np
import pytest
from scipy import signal

from kna_filter_sensor.core.erros import ErroFiltro
from kna_filter_sensor.core.filtros.catalogo import (
    criar_camada,
    parametros_padrao,
    validar_camada,
)
from kna_filter_sensor.core.filtros.projeto import projetar
from kna_filter_sensor.core.modelo import TipoFiltro


def test_butterworth_bate_com_scipy() -> None:
    fs = 1000.0
    camada = criar_camada("butterworth", fs)
    coeficientes = projetar(camada, fs)
    esperado = signal.butter(4, 100.0, btype="lowpass", output="sos", fs=fs)
    assert np.allclose(
        np.asarray(coeficientes["sos"]), esperado, rtol=1e-12, atol=1e-14
    )


def test_chebyshev1_e_2() -> None:
    fs = 1000.0
    camada = criar_camada("chebyshev1", fs)
    coef = projetar(camada, fs)
    esperado = signal.cheby1(
        4, 1.0, 100.0, btype="lowpass", output="sos", fs=fs
    )
    assert np.allclose(np.asarray(coef["sos"]), esperado)

    camada2 = criar_camada("chebyshev2", fs)
    coef2 = projetar(camada2, fs)
    esperado2 = signal.cheby2(
        4, 40.0, 100.0, btype="lowpass", output="sos", fs=fs
    )
    assert np.allclose(np.asarray(coef2["sos"]), esperado2)


def test_media_movel_coeficientes() -> None:
    fs = 100.0
    camada = criar_camada("media_movel", fs)
    coef = projetar(camada, fs)
    assert coef["formato"] == "tf"
    assert coef["b"] == [1.0 / 16.0] * 16
    assert coef["a"] == [1.0]


def test_ema_alfa() -> None:
    fs = 100.0
    camada = criar_camada("ema", fs)
    coef = projetar(camada, fs)
    alfa = 1.0 - np.exp(-2.0 * np.pi * 10.0 / fs)
    assert np.isclose(coef["b"][0], alfa)
    assert np.isclose(coef["a"][1], -(1.0 - alfa))


def test_validacao_cartao_vermelho() -> None:
    fs = 1000.0
    camada = criar_camada("butterworth", fs)
    camada.tipo = TipoFiltro.PASSA_FAIXA
    camada.parametros["f_baixa_hz"] = 200.0
    camada.parametros["f_alta_hz"] = 100.0
    assert validar_camada(camada, fs)

    camada.parametros["f_baixa_hz"] = 100.0
    camada.parametros["f_alta_hz"] = 600.0
    assert any("fs/2" in erro for erro in validar_camada(camada, fs))

    mediana = criar_camada("mediana", fs)
    mediana.parametros["janela"] = 4
    assert any("ímpar" in erro for erro in validar_camada(mediana, fs))


def test_ordem_invalida() -> None:
    fs = 1000.0
    camada = criar_camada("butterworth", fs)
    camada.parametros["ordem"] = 13
    with pytest.raises(ErroFiltro):
        projetar(camada, fs)


def test_defaults_validos() -> None:
    for algoritmo in ("butterworth", "chebyshev1", "chebyshev2", "media_movel", "mediana", "ema"):
        camada = criar_camada(algoritmo, 1000.0)
        assert not validar_camada(camada, 1000.0)
        parametros_padrao(algoritmo, 1000.0)
