from __future__ import annotations

import json

import pytest

from kna_filter_sensor.core.erros import ErroCabecalho, ErroLote
from kna_filter_sensor.core.modelo import TipoSensor
from kna_filter_sensor.core.protocolo.mensagens import parse_cabecalho, parse_lote


def cabecalho_json(**mudancas) -> str:
    dados = {
        "taxa_amostragem_hz": 1000.0,
        "sensores": [
            {"nome": "accel_x", "min": -16.0, "max": 16.0, "exemplo": -0.021},
            {"nome": "adc", "min": 0, "max": 4095, "exemplo": 2048},
        ],
    }
    dados.update(mudancas)
    return json.dumps(dados)


def test_cabecalho_valido() -> None:
    fonte = parse_cabecalho(cabecalho_json())
    assert fonte.taxa_amostragem_hz == 1000.0
    assert [sensor.nome for sensor in fonte.sensores] == ["accel_x", "adc"]
    assert fonte.sensores[0].tipo is TipoSensor.REAL
    assert fonte.sensores[1].tipo is TipoSensor.INTEGER


def test_taxa_acima_do_maximo() -> None:
    with pytest.raises(ErroCabecalho):
        parse_cabecalho(cabecalho_json(taxa_amostragem_hz=3000))


def test_nomes_repetidos() -> None:
    dados = {
        "taxa_amostragem_hz": 100,
        "sensores": [
            {"nome": "x", "min": 0, "max": 1, "exemplo": 0.5},
            {"nome": "x", "min": 0, "max": 1, "exemplo": 0.5},
        ],
    }
    with pytest.raises(ErroCabecalho):
        parse_cabecalho(json.dumps(dados))


def test_min_maior_que_max() -> None:
    dados = {
        "taxa_amostragem_hz": 100,
        "sensores": [{"nome": "x", "min": 5, "max": 4, "exemplo": 0.5}],
    }
    with pytest.raises(ErroCabecalho):
        parse_cabecalho(json.dumps(dados))


def test_lote_tipos() -> None:
    fonte = parse_cabecalho(cabecalho_json())
    lote = parse_lote(
        json.dumps(
            [
                {"accel_x": -0.021, "adc": 2048},
                {"accel_x": 2, "adc": 7.0},
            ]
        ),
        fonte.sensores,
    )
    assert lote == [(-0.021, 2048), (2.0, 7)]


def test_lote_chaves_divergentes() -> None:
    fonte = parse_cabecalho(cabecalho_json())
    with pytest.raises(ErroLote):
        parse_lote(json.dumps([{"accel_x": 1.0}]), fonte.sensores)


def test_lote_real_em_inteiro() -> None:
    fonte = parse_cabecalho(cabecalho_json())
    with pytest.raises(ErroLote):
        parse_lote(json.dumps([{"accel_x": 1.0, "adc": 1.5}]), fonte.sensores)


def test_lote_vazio() -> None:
    fonte = parse_cabecalho(cabecalho_json())
    with pytest.raises(ErroLote):
        parse_lote("[]", fonte.sensores)
