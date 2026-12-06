from __future__ import annotations

import json

import numpy as np
import pytest

from kna_filter_sensor.core.erros import ErroImportacao
from kna_filter_sensor.core.filtros.projeto import projetar
from kna_filter_sensor.core.filtros.catalogo import criar_camada
from kna_filter_sensor.core.modelo import Sensor, TipoSensor
from kna_filter_sensor.core.persistencia.cabecalho import criar_cabecalho
from kna_filter_sensor.core.persistencia.exportacao import exportar_base
from kna_filter_sensor.core.persistencia.importacao import importar_base_json
from kna_filter_sensor.core.persistencia.repositorio import EscritorSQLite, LeitorSQLite


def criar_base(pasta):
    cabecalho = criar_cabecalho(
        "ensaio",
        1000.0,
        [
            Sensor("accel_x", -16.0, 16.0, TipoSensor.REAL, -0.021, "g"),
            Sensor("adc", 0, 4095, TipoSensor.INTEGER, 2048),
        ],
    )
    escritor = EscritorSQLite(pasta, cabecalho)
    escritor.criar()
    escritor.inserir(
        [
            (0, -0.021, 2048),
            (1, 0.004, 2050),
            (2, 0.011, 2051),
        ]
    )
    escritor.finalizar()
    return cabecalho


def test_exportar_e_importar(tmp_path) -> None:
    pasta = tmp_path / "base"
    cabecalho = criar_base(pasta)
    destino = tmp_path / "saida.json"
    exportar_base(pasta, cabecalho, destino)
    dados = json.loads(destino.read_text(encoding="utf-8"))
    assert dados["cabecalho"]["taxa_amostragem_hz"] == 1000.0
    assert dados["cabecalho"]["sensores"][0]["unidade"] == "g"
    assert dados["dados"][0]["dados"] == [-0.021, 0.004, 0.011]
    assert dados["dados"][1]["dados"] == [2048, 2050, 2051]

    temporarios = tmp_path / "temporarios"
    temporarios.mkdir()
    base = importar_base_json(destino, temporarios)
    assert base.efemera
    assert base.cabecalho.taxa_amostragem_hz == 1000.0
    assert base.cabecalho.sensores[0].unidade == "g"
    leitor = LeitorSQLite(base.pasta, base.cabecalho)
    try:
        _, matriz = leitor.ler_intervalo(0, 3)
        assert np.allclose(matriz[:, 0], [-0.021, 0.004, 0.011])
        assert matriz[:, 1].tolist() == [2048, 2050, 2051]
    finally:
        leitor.fechar()


def test_importacao_invalida(tmp_path) -> None:
    caminho = tmp_path / "ruim.json"
    caminho.write_text('{"cabecalho": {}, "dados": []}', encoding="utf-8")
    temporarios = tmp_path / "temporarios"
    temporarios.mkdir()
    with pytest.raises(ErroImportacao):
        importar_base_json(caminho, temporarios)
