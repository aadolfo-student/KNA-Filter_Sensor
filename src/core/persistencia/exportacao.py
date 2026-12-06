"""Exportação de uma base para o JSON colunar externo, em streaming."""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from pathlib import Path
from typing import Callable

from core.erros import ErroExportacao, ExportacaoCancelada
from core.modelo import Cabecalho
from core.persistencia.repositorio import NOME_DADOS, _aspas

TAMANHO_BLOCO_EXPORTACAO = 20_000
log = logging.getLogger(__name__)


def cabecalho_para_exportacao(cabecalho: Cabecalho) -> dict:
    """Monta o cabeçalho do JSON externo (sem ``coluna`` nem dados internos)."""
    return {
        "versao_schema": cabecalho.versao_schema,
        "nome": cabecalho.nome,
        "criado_em": cabecalho.criado_em,
        "taxa_amostragem_hz": cabecalho.taxa_amostragem_hz,
        "n_amostras": cabecalho.n_amostras,
        "sensores": [
            {
                "nome": sensor.nome,
                "min": sensor.minimo,
                "max": sensor.maximo,
                "unidade": sensor.unidade,
                "tipo": sensor.tipo.value,
            }
            for sensor in cabecalho.sensores
        ],
    }


def _numero_json(valor) -> str:
    """Serializa um valor numérico rejeitando bool e não finitos."""
    if isinstance(valor, bool):
        raise ErroExportacao("Valor booleano inesperado nos dados.")
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        if not math.isfinite(valor):
            raise ErroExportacao("Valor não finito encontrado nos dados.")
        return json.dumps(float(valor), allow_nan=False)
    return json.dumps(valor, allow_nan=False)


def exportar_base(
    pasta_base: Path,
    cabecalho: Cabecalho,
    destino: Path,
    progresso: Callable[[float], None] | None = None,
    cancelado: Callable[[], bool] | None = None,
) -> None:
    """Exporta a base para o JSON colunar externo em streaming.

    Uma consulta por coluna de sensor, lida em blocos de
    ``TAMANHO_BLOCO_EXPORTACAO`` e escrita diretamente no arquivo, para
    suportar bases grandes com baixo uso de memória.

    Args:
        pasta_base: Pasta da base com ``dados.sqlite``.
        cabecalho: Cabeçalho da base (fornece sensores e metadados).
        destino: Caminho do JSON a ser criado.
        progresso: Callback opcional com fração concluída em ``[0, 1]``.
        cancelado: Callback opcional; quando retorna ``True``, a exportação
            é interrompida e o arquivo parcial é removido.

    Raises:
        ErroExportacao: Se a base estiver ausente ou a escrita falhar.
        ExportacaoCancelada: Se o usuário cancelar.
    """
    pasta_base = Path(pasta_base)
    destino = Path(destino)
    caminho_dados = pasta_base / NOME_DADOS
    if not caminho_dados.is_file():
        raise ErroExportacao(f"Base sem arquivo de dados: '{caminho_dados}'.")

    total_sensores = max(1, len(cabecalho.sensores))
    try:
        conexao = sqlite3.connect(
            caminho_dados.resolve().as_uri() + "?mode=ro", uri=True
        )
        conexao.execute("PRAGMA query_only=ON")
    except sqlite3.Error as exc:
        raise ErroExportacao(f"Falha ao abrir a base para exportação: {exc}") from exc

    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("w", encoding="utf-8") as arquivo:
            arquivo.write('{"cabecalho":')
            arquivo.write(
                json.dumps(
                    cabecalho_para_exportacao(cabecalho),
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )
            arquivo.write(',"dados":[')
            for indice, sensor in enumerate(cabecalho.sensores):
                if cancelado is not None and cancelado():
                    raise ExportacaoCancelada("Exportação cancelada pelo usuário.")
                if indice:
                    arquivo.write(",")
                arquivo.write('{"sensor":')
                arquivo.write(json.dumps(sensor.nome, ensure_ascii=False))
                arquivo.write(',"dados":[')
                primeiro = True
                try:
                    cursor = conexao.execute(
                        f"SELECT {_aspas(sensor.coluna)} FROM dados ORDER BY amostra"
                    )
                except sqlite3.Error as exc:
                    raise ErroExportacao(
                        f"Falha ao ler a coluna '{sensor.coluna}': {exc}"
                    ) from exc
                while True:
                    bloco = cursor.fetchmany(TAMANHO_BLOCO_EXPORTACAO)
                    if not bloco:
                        break
                    if cancelado is not None and cancelado():
                        raise ExportacaoCancelada("Exportação cancelada pelo usuário.")
                    pedacos = [_numero_json(linha[0]) for linha in bloco]
                    if primeiro:
                        arquivo.write(",".join(pedacos))
                        primeiro = False
                    else:
                        arquivo.write(",")
                        arquivo.write(",".join(pedacos))
                    if progresso is not None:
                        fracao = (indice + 0.5) / total_sensores
                        progresso(min(0.99, fracao))
                arquivo.write("]}")
            arquivo.write("]}")
            if progresso is not None:
                progresso(1.0)
    except ExportacaoCancelada:
        try:
            destino.unlink(missing_ok=True)
        except OSError:
            log.debug("Falha ao remover arquivo parcial de exportação", exc_info=True)
        raise
    except ErroExportacao:
        try:
            destino.unlink(missing_ok=True)
        except OSError:
            log.debug("Falha ao remover arquivo parcial de exportação", exc_info=True)
        raise
    except OSError as exc:
        try:
            destino.unlink(missing_ok=True)
        except OSError:
            log.debug("Falha ao remover arquivo parcial de exportação", exc_info=True)
        raise ErroExportacao(f"Falha ao gravar o arquivo exportado: {exc}") from exc
    finally:
        conexao.close()
