"""Parse e validação do cabeçalho e dos lotes enviados pela fonte."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

from core.erros import ErroCabecalho, ErroLote
from core.modelo import Sensor, TipoSensor
from infra.constantes import (
    SENSOR_NOME_MAX_CARACTERES,
    TAXA_AMOSTRAGEM_MAX_HZ,
)


@dataclass(frozen=True)
class CabecalhoFonte:
    taxa_amostragem_hz: float
    sensores: tuple[Sensor, ...]

    def sensores_por_nome(self) -> dict[str, Sensor]:
        return {sensor.nome: sensor for sensor in self.sensores}


def _numero(valor: Any, campo: str) -> int | float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErroCabecalho(f"O campo '{campo}' deve ser numérico.")
    if isinstance(valor, float) and not math.isfinite(valor):
        raise ErroCabecalho(f"O campo '{campo}' deve ser um número finito.")
    return valor


def _nome_valido(nome: Any) -> str:
    if not isinstance(nome, str) or not nome:
        raise ErroCabecalho("O nome do sensor deve ser uma string não vazia.")
    if len(nome) > SENSOR_NOME_MAX_CARACTERES:
        raise ErroCabecalho(
            f"O nome do sensor excede {SENSOR_NOME_MAX_CARACTERES} caracteres."
        )
    if any(ord(caractere) < 32 or ord(caractere) == 127 for caractere in nome):
        raise ErroCabecalho("O nome do sensor não pode conter caracteres de controle.")
    return nome


def _inferir_tipo(exemplo: Any, nome: str) -> TipoSensor:
    if isinstance(exemplo, bool) or not isinstance(exemplo, (int, float)):
        raise ErroCabecalho(
            f"O exemplo do sensor '{nome}' deve ser um número inteiro ou real."
        )
    if isinstance(exemplo, float):
        if not math.isfinite(exemplo):
            raise ErroCabecalho(f"O exemplo do sensor '{nome}' deve ser finito.")
        if exemplo.is_integer():
            return TipoSensor.INTEGER
        return TipoSensor.REAL
    return TipoSensor.INTEGER


def parse_cabecalho(texto: str) -> CabecalhoFonte:
    import json

    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ErroCabecalho("Cabeçalho não é um JSON válido.") from exc

    if not isinstance(dados, dict):
        raise ErroCabecalho("O cabeçalho deve ser um objeto JSON.")

    if "taxa_amostragem_hz" not in dados:
        raise ErroCabecalho("O cabeçalho não informa 'taxa_amostragem_hz'.")
    taxa = float(_numero(dados["taxa_amostragem_hz"], "taxa_amostragem_hz"))
    if taxa <= 0:
        raise ErroCabecalho("A taxa de amostragem deve ser maior que zero.")
    if taxa > TAXA_AMOSTRAGEM_MAX_HZ:
        raise ErroCabecalho(
            f"Taxa de amostragem {taxa:g} Hz acima do máximo de "
            f"{TAXA_AMOSTRAGEM_MAX_HZ:g} Hz; conexão recusada."
        )

    lista = dados.get("sensores")
    if not isinstance(lista, list) or not lista:
        raise ErroCabecalho("O cabeçalho deve conter uma lista não vazia de sensores.")

    sensores: list[Sensor] = []
    nomes: set[str] = set()
    for indice, item in enumerate(lista):
        if not isinstance(item, dict):
            raise ErroCabecalho(f"O sensor {indice} deve ser um objeto JSON.")
        for obrigatorio in ("nome", "min", "max", "exemplo"):
            if obrigatorio not in item:
                raise ErroCabecalho(
                    f"O sensor {indice} não informa o campo '{obrigatorio}'."
                )
        nome = _nome_valido(item["nome"])
        if nome in nomes:
            raise ErroCabecalho(f"Nome de sensor repetido no cabeçalho: '{nome}'.")
        nomes.add(nome)

        minimo = _numero(item["min"], f"min de '{nome}'")
        maximo = _numero(item["max"], f"max de '{nome}'")
        if not minimo < maximo:
            raise ErroCabecalho(
                f"O sensor '{nome}' deve ter min menor que max."
            )
        exemplo = _numero(item["exemplo"], f"exemplo de '{nome}'")
        tipo = _inferir_tipo(exemplo, nome)
        sensores.append(
            Sensor(
                nome=nome,
                minimo=minimo,
                maximo=maximo,
                tipo=tipo,
                exemplo=exemplo,
            )
        )

    return CabecalhoFonte(taxa_amostragem_hz=taxa, sensores=tuple(sensores))


def _converter_valor(valor: Any, tipo: TipoSensor, nome: str, indice: int) -> float | int:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErroLote(
            f"Amostra {indice}, sensor '{nome}': valor não numérico."
        )
    if isinstance(valor, float) and not math.isfinite(valor):
        raise ErroLote(f"Amostra {indice}, sensor '{nome}': valor não finito.")
    if tipo is TipoSensor.INTEGER:
        if isinstance(valor, int):
            return int(valor)
        if valor.is_integer():
            return int(valor)
        raise ErroLote(
            f"Amostra {indice}, sensor '{nome}': esperado inteiro, recebido {valor!r}."
        )
    return float(valor)


def parse_lote(texto: str, sensores: Sequence[Sensor]) -> list[tuple[float | int, ...]]:
    import json

    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ErroLote("Lote não é um JSON válido.") from exc

    if not isinstance(dados, list) or not dados:
        raise ErroLote("O lote deve ser uma lista não vazia de amostras.")

    nomes = [sensor.nome for sensor in sensores]
    esperadas = set(nomes)
    resultado: list[tuple[float | int, ...]] = []
    for indice, item in enumerate(dados):
        if not isinstance(item, dict):
            raise ErroLote(f"A amostra {indice} deve ser um objeto JSON.")
        chaves = set(item.keys())
        if chaves != esperadas:
            faltando = sorted(esperadas - chaves)
            sobrando = sorted(chaves - esperadas)
            detalhes = []
            if faltando:
                detalhes.append("faltando: " + ", ".join(faltando))
            if sobrando:
                detalhes.append("sobrando: " + ", ".join(sobrando))
            raise ErroLote(
                f"A amostra {indice} não coincide com o cabeçalho "
                f"({'; '.join(detalhes)})."
            )
        linha = tuple(
            _converter_valor(item[nome], sensor.tipo, nome, indice)
            for nome, sensor in zip(nomes, sensores)
        )
        resultado.append(linha)
    return resultado
