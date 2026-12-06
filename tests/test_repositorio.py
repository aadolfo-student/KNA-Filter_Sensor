from __future__ import annotations

import pytest

from kna_filter_sensor.core.erros import ErroBase
from kna_filter_sensor.core.modelo import Sensor, TipoSensor
from kna_filter_sensor.core.persistencia.cabecalho import (
    carregar_cabecalho,
    criar_cabecalho,
)
from kna_filter_sensor.core.persistencia.repositorio import EscritorSQLite, LeitorSQLite


def base_exemplo(pasta):
    cabecalho = criar_cabecalho(
        "base_teste",
        100.0,
        [
            Sensor("a", -1.0, 1.0, TipoSensor.REAL, 0.0),
            Sensor("b", 0, 100, TipoSensor.INTEGER, 0),
        ],
    )
    escritor = EscritorSQLite(pasta, cabecalho)
    escritor.criar()
    escritor.inserir([(0, 0.5, 10), (1, 0.75, 11), (2, 1.0, 12)])
    total = escritor.finalizar()
    return cabecalho, total


def test_criar_finalizar_e_ler(tmp_path) -> None:
    pasta = tmp_path / "base"
    cabecalho, total = base_exemplo(pasta)
    assert total == 3
    assert not (pasta / "dados.sqlite.tmp").exists()
    assert (pasta / "dados.sqlite").exists()
    assert carregar_cabecalho(pasta / "cabecalho.json").n_amostras == 3

    leitor = LeitorSQLite(pasta, cabecalho)
    try:
        assert leitor.contar() == 3
        indices, matriz = leitor.ler_intervalo(1, 3)
        assert indices.tolist() == [1, 2]
        assert matriz.shape == (2, 2)
        assert matriz[:, 0].tolist() == [0.75, 1.0]
        assert matriz[:, 1].tolist() == [11.0, 12.0]
    finally:
        leitor.fechar()


def test_descartar_remove_temporario(tmp_path) -> None:
    pasta = tmp_path / "base"
    cabecalho = criar_cabecalho(
        "x", 10.0, [Sensor("a", 0, 1, TipoSensor.REAL, 0.0)]
    )
    escritor = EscritorSQLite(pasta, cabecalho)
    escritor.criar()
    escritor.inserir([(0, 0.5)])
    escritor.descartar()
    assert not (pasta / "dados.sqlite.tmp").exists()
    assert not (pasta / "dados.sqlite").exists()


def test_leitor_somente_leitura(tmp_path) -> None:
    import sqlite3

    pasta = tmp_path / "base"
    cabecalho, _ = base_exemplo(pasta)
    leitor = LeitorSQLite(pasta, cabecalho)
    try:
        with pytest.raises(sqlite3.OperationalError):
            leitor._conexao.execute("DELETE FROM dados")
    finally:
        leitor.fechar()
