"""Importação de JSON externo para uma base efêmera."""

from __future__ import annotations

import json
import math
import shutil
import uuid
from pathlib import Path
from typing import Callable

from core.erros import ErroBase, ErroImportacao, ImportacaoCancelada
from core.modelo import Base, Cabecalho, Sensor, TipoSensor
from infra.constantes import TAMANHO_MAX_BASE_BYTES
from core.persistencia.cabecalho import cabecalho_de_dict
from core.persistencia.repositorio import EscritorSQLite

TAMANHO_BLOCO_IMPORTACAO = 20_000


def _validar_valor(valor, sensor: Sensor, indice: int) -> float | int:
    """Converte um valor importado conforme o tipo do sensor."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErroImportacao(
            f"Sensor '{sensor.nome}', amostra {indice}: valor não numérico."
        )
    if isinstance(valor, float) and not math.isfinite(valor):
        raise ErroImportacao(
            f"Sensor '{sensor.nome}', amostra {indice}: valor não finito."
        )
    if sensor.tipo is TipoSensor.INTEGER:
        if isinstance(valor, int):
            return valor
        if valor.is_integer():
            return int(valor)
        raise ErroImportacao(
            f"Sensor '{sensor.nome}', amostra {indice}: esperado inteiro."
        )
    return float(valor)


def _extrair_vetores(
    dados: object, cabecalho: Cabecalho
) -> dict[str, list[float | int]]:
    """Valida a seção ``dados`` e devolve um vetor por sensor.

    Exige exatamente um item por sensor do cabeçalho, sem repetições, e que
    todos os vetores tenham ``n_amostras`` elementos compatíveis.

    Raises:
        ErroImportacao: Se os sensores ou tamanhos divergirem ou houver
            valores inválidos.
    """
    if not isinstance(dados, list):
        raise ErroImportacao("A chave 'dados' deve ser uma lista de sensores.")
    esperados = [sensor.nome for sensor in cabecalho.sensores]
    por_nome: dict[str, list[float | int]] = {}
    for item in dados:
        if not isinstance(item, dict):
            raise ErroImportacao("Cada item de 'dados' deve ser um objeto.")
        nome = item.get("sensor")
        vetor = item.get("dados")
        if not isinstance(nome, str) or not isinstance(vetor, list):
            raise ErroImportacao(
                "Cada item de 'dados' deve ter 'sensor' (texto) e 'dados' (lista)."
            )
        if nome in por_nome:
            raise ErroImportacao(f"Sensor repetido nos dados: '{nome}'.")
        por_nome[nome] = vetor
    if set(por_nome) != set(esperados):
        faltando = sorted(set(esperados) - set(por_nome))
        sobrando = sorted(set(por_nome) - set(esperados))
        detalhes = []
        if faltando:
            detalhes.append("faltando: " + ", ".join(faltando))
        if sobrando:
            detalhes.append("sobrando: " + ", ".join(sobrando))
        raise ErroImportacao(
            "Os dados não coincidem com o cabeçalho (" + "; ".join(detalhes) + ")."
        )

    declarado = cabecalho.n_amostras
    for sensor in cabecalho.sensores:
        vetor = por_nome[sensor.nome]
        if len(vetor) != declarado:
            raise ErroImportacao(
                f"O vetor do sensor '{sensor.nome}' tem {len(vetor)} amostras, "
                f"mas o cabeçalho declara {declarado}."
            )
        convertido = [
            _validar_valor(valor, sensor, indice)
            for indice, valor in enumerate(vetor)
        ]
        por_nome[sensor.nome] = convertido
    return por_nome


def importar_base_json(
    caminho: Path,
    pasta_temporarios: Path,
    progresso: Callable[[float], None] | None = None,
    cancelado: Callable[[], bool] | None = None,
) -> Base:
    """Importa um JSON colunar externo como base efêmera.

    A base é criada em ``pasta_temporarios/<uuid>/`` com cabeçalho próprio e
    SQLite; ela só passa a ser interna se o usuário escolher salvá-la.

    Args:
        caminho: Arquivo JSON de entrada.
        pasta_temporarios: Diretório onde a base efêmera será criada.
        progresso: Callback opcional com fração concluída em ``[0, 1]``.
        cancelado: Callback opcional; quando retorna ``True``, interrompe e
            remove a base parcial.

    Returns:
        A :class:`Base` efêmera pronta para análise.

    Raises:
        ErroImportacao: Se o arquivo for grande demais, inválido ou
            inconsistente com o cabeçalho.
        ImportacaoCancelada: Se o usuário cancelar.
    """
    caminho = Path(caminho)
    try:
        tamanho = caminho.stat().st_size
    except OSError as exc:
        raise ErroImportacao(f"Arquivo não encontrado: '{caminho}'.") from exc
    if tamanho > TAMANHO_MAX_BASE_BYTES:
        raise ErroImportacao(
            "O arquivo excede o limite de 2 GiB para importação."
        )
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ErroImportacao(f"Arquivo JSON inválido: {exc}") from exc
    if cancelado is not None and cancelado():
        raise ImportacaoCancelada("Importação cancelada pelo usuário.")
    if not isinstance(dados, dict):
        raise ErroImportacao("O arquivo deve conter um objeto JSON.")
    if "cabecalho" not in dados or "dados" not in dados:
        raise ErroImportacao("O arquivo deve conter 'cabecalho' e 'dados'.")

    try:
        cabecalho = cabecalho_de_dict(dados["cabecalho"])
    except ErroBase as exc:
        raise ErroImportacao(f"Cabeçalho inválido no arquivo: {exc}") from exc
    cabecalho.origem = {"tipo": "importacao", "arquivo": str(caminho)}
    vetores = _extrair_vetores(dados["dados"], cabecalho)
    if progresso is not None:
        progresso(0.2)

    destino = Path(pasta_temporarios) / uuid.uuid4().hex
    destino.mkdir(parents=True, exist_ok=True)
    escritor = EscritorSQLite(destino, cabecalho)
    try:
        escritor.criar()
        total = cabecalho.n_amostras
        for inicio in range(0, total, TAMANHO_BLOCO_IMPORTACAO):
            if cancelado is not None and cancelado():
                raise ImportacaoCancelada("Importação cancelada pelo usuário.")
            fim = min(total, inicio + TAMANHO_BLOCO_IMPORTACAO)
            linhas = []
            for indice in range(inicio, fim):
                linha = [indice]
                for sensor in cabecalho.sensores:
                    linha.append(vetores[sensor.nome][indice])
                linhas.append(tuple(linha))
            escritor.inserir(linhas)
            if progresso is not None and total:
                progresso(0.2 + 0.75 * (fim / total))
        escritor.finalizar()
    except Exception:
        escritor.descartar()
        shutil.rmtree(destino, ignore_errors=True)
        raise
    if progresso is not None:
        progresso(1.0)
    return Base(
        nome=cabecalho.nome,
        pasta=destino,
        cabecalho=cabecalho,
        efemera=True,
    )
