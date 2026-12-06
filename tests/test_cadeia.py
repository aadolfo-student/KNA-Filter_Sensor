from __future__ import annotations

import numpy as np

from kna_filter_sensor.core.filtros.cadeia import (
    avaliar_estabilidade,
    camada_de_dict,
    camada_para_dict,
    coeficientes_combinados,
    equacao_diferenca,
    fatorar_cadeia,
    resposta_frequencia,
    resposta_impulso,
    salvar_conjunto_filtros,
    carregar_conjunto_filtros,
)
from kna_filter_sensor.core.filtros.catalogo import criar_camada
from kna_filter_sensor.core.filtros.projeto import projetar
from kna_filter_sensor.core.modelo import CadeiaFiltros


def cadeia_exemplo() -> CadeiaFiltros:
    fs = 1000.0
    c1 = criar_camada("butterworth", fs)
    c1.coeficientes = projetar(c1, fs)
    c2 = criar_camada("media_movel", fs)
    c2.coeficientes = projetar(c2, fs)
    return CadeiaFiltros("s", [c1, c2])


def test_combinar_coeficientes() -> None:
    fs = 1000.0
    c1 = criar_camada("media_movel", fs)
    c1.parametros["janela"] = 2
    c1.coeficientes = projetar(c1, fs)
    c2 = criar_camada("media_movel", fs)
    c2.parametros["janela"] = 3
    c2.coeficientes = projetar(c2, fs)
    cadeia = CadeiaFiltros("s", [c1, c2])
    b, a = coeficientes_combinados(cadeia, fs)
    assert np.allclose(b, np.convolve(c1.coeficientes["b"], c2.coeficientes["b"]))
    assert np.allclose(a, [1.0])


def test_equacao_e_fatoracao() -> None:
    cadeia = cadeia_exemplo()
    texto = equacao_diferenca(cadeia, 1000.0)
    assert texto.startswith("y[n] =")
    assert "x[n" in texto and "y[n" in texto
    fatorada = fatorar_cadeia(cadeia, 1000.0)
    assert "H(z)" in fatorada
    assert "Polos:" in fatorada


def test_impulso_e_estabilidade() -> None:
    cadeia = cadeia_exemplo()
    resposta = resposta_impulso(cadeia, 1000.0)
    assert resposta.valores.size > 0
    assert not resposta.divergiu
    estabilidade = avaliar_estabilidade(
        np.roots(coeficientes_combinados(cadeia, 1000.0)[1])
    )
    assert estabilidade.estavel


def test_instavel() -> None:
    camada = criar_camada("ema", 1000.0)
    camada.coeficientes = {"formato": "tf", "b": [1.0], "a": [1.0, -1.1]}
    cadeia = CadeiaFiltros("s", [camada])
    estabilidade = avaliar_estabilidade(
        np.roots(coeficientes_combinados(cadeia, 1000.0)[1])
    )
    assert not estabilidade.estavel


def test_resposta_frequencia() -> None:
    cadeia = cadeia_exemplo()
    resposta = resposta_frequencia(cadeia, 1000.0)
    assert resposta.frequencias_hz[0] == 0.0
    assert resposta.frequencias_hz[-1] <= 500.0
    assert resposta.magnitude_db.shape == resposta.frequencias_hz.shape


def test_serializacao_camada() -> None:
    camada = criar_camada("butterworth", 1000.0)
    camada.coeficientes = projetar(camada, 1000.0)
    dados = camada_para_dict(camada, 1000.0)
    copia = camada_de_dict(dados)
    assert copia.algoritmo == "butterworth"
    assert copia.tipo is camada.tipo
    assert np.allclose(
        np.asarray(copia.coeficientes["sos"]),
        np.asarray(camada.coeficientes["sos"]),
    )


def test_salvar_carregar_filtros(tmp_path) -> None:
    cadeia = cadeia_exemplo()
    destino = tmp_path / "filtros.json"
    salvar_conjunto_filtros([cadeia], 1000.0, destino)
    conjunto = carregar_conjunto_filtros(destino)
    assert conjunto.taxa_amostragem_hz == 1000.0
    assert conjunto.cadeias[0].sensor == "s"
    assert len(conjunto.cadeias[0].camadas) == 2
