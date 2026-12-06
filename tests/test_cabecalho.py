from __future__ import annotations

import json

import pytest

from kna_filter_sensor.core.erros import ErroBase
from kna_filter_sensor.core.modelo import Sensor, TipoSensor
from kna_filter_sensor.core.persistencia.cabecalho import (
    cabecalho_de_dict,
    cabecalho_para_dict,
    carregar_cabecalho,
    criar_cabecalho,
    gerar_colunas,
    salvar_cabecalho,
)


def sensores() -> list[Sensor]:
    return [
        Sensor("accel_x", -16.0, 16.0, TipoSensor.REAL, -0.021),
        Sensor("adc bruto", 0, 4095, TipoSensor.INTEGER, 2048),
    ]


def test_gerar_colunas_unicas() -> None:
    colunas = gerar_colunas(["X", "x", "a-b", "a b"])
    assert colunas[0] == "s_x"
    assert colunas[1] == "s_x_2"
    assert len(set(colunas)) == 4


def test_arredondar_e_salvar(tmp_path) -> None:
    cabecalho = criar_cabecalho("base", 1000.0, sensores())
    assert cabecalho.n_amostras == 0
    caminho = tmp_path / "cabecalho.json"
    salvar_cabecalho(caminho, cabecalho)
    carregado = carregar_cabecalho(caminho)
    assert carregado.nome == "base"
    assert carregado.sensores[0].coluna == "s_accel_x"
    assert carregado.sensores[1].unidade is None


def test_roundtrip_dict() -> None:
    cabecalho = criar_cabecalho("base", 500.0, sensores())
    dados = cabecalho_para_dict(cabecalho)
    copia = cabecalho_de_dict(dados)
    assert cabecalho_para_dict(copia)["sensores"] == dados["sensores"]
    assert copia.taxa_amostragem_hz == 500.0


def test_cabecalho_invalido() -> None:
    dados = {
        "versao_schema": 1,
        "nome": "x",
        "criado_em": "2026-01-01T00:00:00",
        "taxa_amostragem_hz": -1,
        "n_amostras": 0,
        "sensores": [
            {"nome": "s", "min": 0, "max": 1, "tipo": "REAL"}
        ],
    }
    with pytest.raises(ErroBase):
        cabecalho_de_dict(dados)
