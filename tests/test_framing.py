from __future__ import annotations

import json

import pytest

from kna_filter_sensor.core.erros import ErroProtocolo
from kna_filter_sensor.core.protocolo.framing import AcumuladorMensagens


def test_aguarda_delimitador() -> None:
    acumulador = AcumuladorMensagens()
    acumulador.alimentar(b'[{"v": 1}]')
    assert acumulador.proxima() is None
    acumulador.alimentar(b"\n\n")
    texto = acumulador.proxima()
    assert json.loads(texto) == [{"v": 1}]


def test_json_identado_com_quebras_de_linha() -> None:
    acumulador = AcumuladorMensagens()
    payload = '{\n  "a": 1,\n  "b": [1, 2]\n}\n\n'.encode("utf-8")
    acumulador.alimentar(payload)
    texto = acumulador.proxima()
    assert json.loads(texto)["a"] == 1
    assert acumulador.proxima() is None


def test_nao_descarta_trecho_invalido_antes_de_completar() -> None:
    acumulador = AcumuladorMensagens()
    acumulador.alimentar(b'{"a": [1, 2, 3]}\n\n')
    assert acumulador.proxima() == '{"a": [1, 2, 3]}'
    acumulador.alimentar(b'{"b": 1}\n\n{"c": 2}\n\n')
    assert acumulador.proxima() == '{"b": 1}'
    assert acumulador.proxima() == '{"c": 2}'


def test_duas_mensagens_coladas() -> None:
    acumulador = AcumuladorMensagens()
    acumulador.alimentar(b'[1]\n\n[2]\n\n')
    assert acumulador.proxima() == "[1]"
    assert acumulador.proxima() == "[2]"
    assert acumulador.proxima() is None


def test_delimitador_acidental_dentro_do_json() -> None:
    acumulador = AcumuladorMensagens()
    acumulador.alimentar(b'{\n\n"a": 1}\n\n')
    texto = acumulador.proxima()
    assert texto is not None
    assert json.loads(texto)["a"] == 1


def test_limite_de_tamanho() -> None:
    acumulador = AcumuladorMensagens(tamanho_max=10)
    acumulador.alimentar(b"12345678901")
    with pytest.raises(ErroProtocolo):
        acumulador.proxima()
