"""Leitura e escrita do ``cabecalho.json`` interno de uma base."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

from core.erros import ErroBase, ErroCabecalho
from core.modelo import Cabecalho, Sensor, TipoSensor
from infra.constantes import (
    NOME_APP,
    TAXA_AMOSTRAGEM_MAX_HZ,
    VERSAO_APP,
    VERSAO_SCHEMA,
)

ARQUIVO_CABECALHO = "cabecalho.json"


def nome_coluna_bruto(nome_sensor: str) -> str:
    texto = unicodedata.normalize("NFKC", nome_sensor).lower()
    texto = "".join(caractere if caractere.isalnum() else "_" for caractere in texto)
    texto = re.sub(r"_+", "_", texto).strip("_")
    if not texto:
        texto = "sensor"
    return "s_" + texto


def gerar_colunas(nomes: list[str]) -> list[str]:
    """Gera nomes físicos únicos (case-insensitive) para as colunas SQLite."""
    usados: set[str] = set()
    resultado: list[str] = []
    for nome in nomes:
        base = nome_coluna_bruto(nome)
        candidato = base
        sufixo = 2
        while candidato in usados:
            candidato = f"{base}_{sufixo}"
            sufixo += 1
        usados.add(candidato)
        resultado.append(candidato)
    return resultado


def _numero(valor: Any, campo: str) -> int | float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErroBase(f"Cabeçalho: o campo '{campo}' deve ser numérico.")
    if isinstance(valor, float) and not math.isfinite(valor):
        raise ErroBase(f"Cabeçalho: o campo '{campo}' deve ser finito.")
    return valor


def criar_cabecalho(
    nome: str,
    taxa_amostragem_hz: float,
    sensores: list[Sensor],
    origem: dict | None = None,
) -> Cabecalho:
    colunas = gerar_colunas([sensor.nome for sensor in sensores])
    sensores_com_coluna = [
        sensor.com(coluna=coluna) for sensor, coluna in zip(sensores, colunas)
    ]
    return Cabecalho(
        nome=nome,
        taxa_amostragem_hz=float(taxa_amostragem_hz),
        sensores=sensores_com_coluna,
        criado_em=datetime.now().astimezone().isoformat(timespec="seconds"),
        n_amostras=0,
        versao_schema=VERSAO_SCHEMA,
        app={"nome": NOME_APP, "versao": VERSAO_APP},
        origem=origem,
    )


def cabecalho_para_dict(cabecalho: Cabecalho) -> dict:
    return {
        "versao_schema": cabecalho.versao_schema,
        "nome": cabecalho.nome,
        "criado_em": cabecalho.criado_em,
        "app": cabecalho.app,
        "origem": cabecalho.origem,
        "taxa_amostragem_hz": cabecalho.taxa_amostragem_hz,
        "n_amostras": cabecalho.n_amostras,
        "sensores": [
            {
                "nome": sensor.nome,
                "coluna": sensor.coluna,
                "min": sensor.minimo,
                "max": sensor.maximo,
                "unidade": sensor.unidade,
                "tipo": sensor.tipo.value,
                "exemplo": sensor.exemplo,
            }
            for sensor in cabecalho.sensores
        ],
    }


def cabecalho_de_dict(dados: Any, gerar_colunas_se_faltarem: bool = True) -> Cabecalho:
    if not isinstance(dados, dict):
        raise ErroBase("Cabeçalho inválido: esperado um objeto JSON.")

    versao = dados.get("versao_schema", VERSAO_SCHEMA)
    if isinstance(versao, bool) or not isinstance(versao, int):
        raise ErroBase("Cabeçalho inválido: 'versao_schema' deve ser inteiro.")

    nome = dados.get("nome")
    if not isinstance(nome, str) or not nome:
        raise ErroBase("Cabeçalho inválido: 'nome' ausente.")

    criado_em = dados.get("criado_em")
    if not isinstance(criado_em, str) or not criado_em:
        raise ErroBase("Cabeçalho inválido: 'criado_em' ausente.")

    taxa = float(_numero(dados.get("taxa_amostragem_hz"), "taxa_amostragem_hz"))
    if taxa <= 0:
        raise ErroBase("Cabeçalho inválido: taxa de amostragem deve ser positiva.")
    if taxa > TAXA_AMOSTRAGEM_MAX_HZ:
        raise ErroBase(
            "Cabeçalho inválido: taxa de amostragem acima de "
            f"{TAXA_AMOSTRAGEM_MAX_HZ:g} Hz."
        )

    n_amostras = dados.get("n_amostras", 0)
    if isinstance(n_amostras, bool) or not isinstance(n_amostras, int) or n_amostras < 0:
        raise ErroBase("Cabeçalho inválido: 'n_amostras' deve ser inteiro ≥ 0.")

    lista = dados.get("sensores")
    if not isinstance(lista, list) or not lista:
        raise ErroBase("Cabeçalho inválido: lista de sensores vazia.")

    sensores: list[Sensor] = []
    nomes_sensores: set[str] = set()
    for indice, item in enumerate(lista):
        if not isinstance(item, dict):
            raise ErroBase(f"Cabeçalho inválido: sensor {indice} não é objeto.")
        nome_sensor = item.get("nome")
        if not isinstance(nome_sensor, str) or not nome_sensor:
            raise ErroBase(f"Cabeçalho inválido: nome do sensor {indice} ausente.")
        if nome_sensor in nomes_sensores:
            raise ErroBase(
                f"Cabeçalho inválido: sensor repetido '{nome_sensor}'."
            )
        nomes_sensores.add(nome_sensor)
        minimo = _numero(item.get("min"), f"min de '{nome_sensor}'")
        maximo = _numero(item.get("max"), f"max de '{nome_sensor}'")
        if not minimo < maximo:
            raise ErroBase(
                f"Cabeçalho inválido: min deve ser menor que max em "
                f"'{nome_sensor}'."
            )
        tipo_texto = item.get("tipo")
        try:
            tipo = TipoSensor(tipo_texto)
        except ValueError as exc:
            raise ErroBase(
                f"Cabeçalho inválido: tipo do sensor '{nome_sensor}' inválido."
            ) from exc
        unidade = item.get("unidade")
        if unidade is not None and not isinstance(unidade, str):
            raise ErroBase(
                f"Cabeçalho inválido: unidade do sensor '{nome_sensor}' inválida."
            )
        exemplo = item.get("exemplo", 0)
        if isinstance(exemplo, bool) or not isinstance(exemplo, (int, float)):
            exemplo = 0
        coluna = item.get("coluna")
        if not isinstance(coluna, str) or not coluna:
            coluna = ""
        sensores.append(
            Sensor(
                nome=nome_sensor,
                minimo=minimo,
                maximo=maximo,
                tipo=tipo,
                exemplo=exemplo,
                unidade=unidade,
                coluna=coluna,
            )
        )

    if gerar_colunas_se_faltarem:
        precisam = [sensor for sensor in sensores if not sensor.coluna]
        if precisam:
            colunas = gerar_colunas([sensor.nome for sensor in sensores])
            sensores = [
                sensor.com(coluna=coluna)
                for sensor, coluna in zip(sensores, colunas)
            ]

    app = dados.get("app")
    if not isinstance(app, dict):
        app = {}
    origem = dados.get("origem")
    if not isinstance(origem, dict):
        origem = None

    return Cabecalho(
        nome=nome,
        taxa_amostragem_hz=taxa,
        sensores=sensores,
        criado_em=criado_em,
        n_amostras=n_amostras,
        versao_schema=versao,
        app=app,
        origem=origem,
    )


def salvar_cabecalho(caminho: Path, cabecalho: Cabecalho) -> None:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    dados = cabecalho_para_dict(cabecalho)
    temporario = caminho.with_suffix(caminho.suffix + ".tmp")
    try:
        temporario.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporario.replace(caminho)
    except OSError as exc:
        raise ErroBase(f"Falha ao gravar o cabeçalho em '{caminho}': {exc}") from exc


def carregar_cabecalho(caminho: Path) -> Cabecalho:
    caminho = Path(caminho)
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ErroBase(f"Cabeçalho não encontrado: '{caminho}'.") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ErroBase(f"Cabeçalho inválido em '{caminho}': {exc}") from exc
    return cabecalho_de_dict(dados)
