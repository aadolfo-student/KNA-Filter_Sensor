"""Criação, escrita em lote e leitura por janela de bases SQLite."""

from __future__ import annotations

import logging
import sqlite3
import time
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

from core.erros import ErroBase
from core.modelo import Cabecalho, TipoSensor
from core.persistencia.cabecalho import ARQUIVO_CABECALHO, salvar_cabecalho
from infra.constantes import (
    COMMIT_MAX_AMOSTRAS,
    INTERVALO_COMMIT_S,
    LIMITE_COLUNAS_SQLITE,
)

NOME_DADOS = "dados.sqlite"
NOME_DADOS_TMP = "dados.sqlite.tmp"
log = logging.getLogger(__name__)


def _aspas(identificador: str) -> str:
    """Escapa um identificador SQL entre aspas duplas."""
    return '"' + identificador.replace('"', '""') + '"'


def sql_criar_tabela(cabecalho: Cabecalho) -> str:
    """Monta o ``CREATE TABLE dados`` com uma coluna por sensor.

    ``amostra`` é a chave primária (índice global ``n``); cada sensor vira
    uma coluna ``NOT NULL`` com tipo ``INTEGER`` ou ``REAL``.

    Raises:
        ErroBase: Se o total de colunas exceder o limite do SQLite.
    """
    if len(cabecalho.sensores) + 1 > LIMITE_COLUNAS_SQLITE:
        raise ErroBase(
            "A fonte informa sensores demais para o limite de colunas do SQLite "
            f"({LIMITE_COLUNAS_SQLITE})."
        )
    colunas = ["amostra INTEGER PRIMARY KEY"]
    for sensor in cabecalho.sensores:
        tipo = "INTEGER" if sensor.tipo is TipoSensor.INTEGER else "REAL"
        colunas.append(f"{_aspas(sensor.coluna)} {tipo} NOT NULL")
    return "CREATE TABLE dados (" + ", ".join(colunas) + ")"


def nomes_colunas(cabecalho: Cabecalho) -> list[str]:
    """Devolve os nomes físicos das colunas de sensores, na ordem do cabeçalho."""
    return [sensor.coluna for sensor in cabecalho.sensores]


class EscritorSQLite:
    """Única conexão de escrita de uma base, pertencente ao worker de coleta.

    Durante a coleta os dados vão para ``dados.sqlite.tmp``; :meth:`finalizar`
    faz o commit final, atualiza ``n_amostras`` e renomeia para
    ``dados.sqlite``. :meth:`descartar` remove o arquivo temporário.
    """

    def __init__(self, pasta: Path, cabecalho: Cabecalho) -> None:
        self.pasta = Path(pasta)
        self.cabecalho = cabecalho
        self.caminho_tmp = self.pasta / NOME_DADOS_TMP
        self.caminho_final = self.pasta / NOME_DADOS
        self._conexao: sqlite3.Connection | None = None
        self._total = 0
        self._pendentes = 0
        self._ultimo_commit = time.monotonic()

    @property
    def total(self) -> int:
        """Quantidade de amostras inseridas com sucesso."""
        return self._total

    def criar(self) -> None:
        """Cria a pasta, o SQLite temporário, a tabela e grava o cabeçalho.

        Raises:
            ErroBase: Se o SQLite ou o cabeçalho não puderem ser criados.
        """
        self.pasta.mkdir(parents=True, exist_ok=True)
        try:
            self._conexao = sqlite3.connect(self.caminho_tmp)
            self._conexao.execute("PRAGMA journal_mode=DELETE")
            self._conexao.execute("PRAGMA synchronous=NORMAL")
            self._conexao.execute("PRAGMA temp_store=MEMORY")
            self._conexao.execute(sql_criar_tabela(self.cabecalho))
            self._conexao.commit()
        except sqlite3.Error as exc:
            self.descartar()
            raise ErroBase(f"Falha ao criar o banco de dados: {exc}") from exc
        salvar_cabecalho(self.pasta / ARQUIVO_CABECALHO, self.cabecalho)
        self._ultimo_commit = time.monotonic()

    def _exigir_conexao(self) -> sqlite3.Connection:
        """Devolve a conexão de escrita ou falha se a base não estiver aberta."""
        if self._conexao is None:
            raise ErroBase("O banco de dados de escrita não está aberto.")
        return self._conexao

    def inserir(self, linhas: Sequence[Sequence[float | int]]) -> None:
        """Insere linhas no formato ``(amostra, valor_sensor_1, ...)``."""
        if not linhas:
            return
        conexao = self._exigir_conexao()
        colunas = ", ".join(
            ["amostra", *(_aspas(sensor.coluna) for sensor in self.cabecalho.sensores)]
        )
        marcadores = ", ".join("?" for _ in range(len(self.cabecalho.sensores) + 1))
        sql = f"INSERT INTO dados ({colunas}) VALUES ({marcadores})"
        try:
            conexao.executemany(sql, linhas)
        except sqlite3.Error as exc:
            raise ErroBase(f"Falha ao gravar amostras: {exc}") from exc
        quantidade = len(linhas)
        self._total += quantidade
        self._pendentes += quantidade
        agora = time.monotonic()
        if (
            agora - self._ultimo_commit >= INTERVALO_COMMIT_S
            or self._pendentes >= COMMIT_MAX_AMOSTRAS
        ):
            self.commit()

    def commit(self) -> None:
        """Confirma a transação corrente e atualiza o instante do último commit."""
        if self._conexao is None:
            return
        try:
            self._conexao.commit()
        except sqlite3.Error as exc:
            raise ErroBase(f"Falha ao confirmar a transação: {exc}") from exc
        self._pendentes = 0
        self._ultimo_commit = time.monotonic()

    def tamanho_bytes(self) -> int:
        """Tamanho atual do arquivo de dados temporário em disco."""
        try:
            return self.caminho_tmp.stat().st_size
        except OSError:
            return 0

    def finalizar(self) -> int:
        """Faz commit final, atualiza o cabeçalho e renomeia ``.tmp`` para ``.sqlite``."""
        if self._conexao is None:
            raise ErroBase("O banco de dados de escrita não está aberto.")
        self.commit()
        self._conexao.close()
        self._conexao = None
        self.cabecalho.n_amostras = self._total
        salvar_cabecalho(self.pasta / ARQUIVO_CABECALHO, self.cabecalho)
        try:
            self.caminho_tmp.replace(self.caminho_final)
        except OSError as exc:
            raise ErroBase(f"Falha ao finalizar o arquivo da base: {exc}") from exc
        return self._total

    def descartar(self) -> None:
        """Fecha a conexão e remove o arquivo temporário, sem salvar nada."""
        if self._conexao is not None:
            try:
                self._conexao.close()
            except sqlite3.Error:
                log.debug("Falha ao fechar conexão de escrita", exc_info=True)
            self._conexao = None
        try:
            self.caminho_tmp.unlink(missing_ok=True)
        except OSError:
            log.debug("Falha ao remover arquivo temporário", exc_info=True)


class LeitorSQLite:
    """Conexão somente leitura para navegação por janelas (não bloqueia a escrita)."""

    def __init__(self, pasta: Path, cabecalho: Cabecalho) -> None:
        self.pasta = Path(pasta)
        self.cabecalho = cabecalho
        caminho = (self.pasta / NOME_DADOS).resolve()
        if not caminho.is_file():
            raise ErroBase(f"Arquivo de dados ausente: '{caminho}'.")
        try:
            uri = caminho.as_uri() + "?mode=ro"
            self._conexao = sqlite3.connect(uri, uri=True)
            self._conexao.execute("PRAGMA query_only=ON")
        except sqlite3.Error as exc:
            raise ErroBase(f"Falha ao abrir a base para leitura: {exc}") from exc

    def fechar(self) -> None:
        """Fecha a conexão somente leitura."""
        try:
            self._conexao.close()
        except sqlite3.Error:
            log.debug("Falha ao fechar conexão de leitura", exc_info=True)

    def contar(self) -> int:
        """Número de amostras efetivamente gravadas na tabela ``dados``."""
        try:
            linha = self._conexao.execute(
                "SELECT COALESCE(MAX(amostra), -1) + 1 FROM dados"
            ).fetchone()
        except sqlite3.Error as exc:
            raise ErroBase(f"Falha ao ler a quantidade de amostras: {exc}") from exc
        return int(linha[0]) if linha else 0

    def ler_intervalo(
        self, inicio: int, fim: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """Retorna ``(indices, matriz (n_amostras, n_sensores))``."""
        inicio = max(0, int(inicio))
        fim = max(inicio, int(fim))
        sensores = self.cabecalho.sensores
        selecao = ", ".join(_aspas(sensor.coluna) for sensor in sensores)
        sql = (
            f"SELECT amostra, {selecao} FROM dados "
            "WHERE amostra >= ? AND amostra < ? ORDER BY amostra"
        )
        try:
            linhas = self._conexao.execute(sql, (inicio, fim)).fetchall()
        except sqlite3.Error as exc:
            raise ErroBase(f"Falha ao ler a janela de dados: {exc}") from exc
        if not linhas:
            return (
                np.empty(0, dtype=np.int64),
                np.empty((0, len(sensores)), dtype=np.float64),
            )
        indices = np.fromiter((linha[0] for linha in linhas), dtype=np.int64)
        matriz = np.array(
            [linha[1:] for linha in linhas], dtype=np.float64
        )
        return indices, matriz

    def ler_coluna(self, coluna: str, inicio: int = 0, fim: int | None = None):
        """Lê uma coluna de sensor como vetor ``float64``.

        Args:
            coluna: Nome físico da coluna (já sanitizado no cabeçalho).
            inicio: Índice da primeira amostra (inclusive).
            fim: Índice final (exclusivo); ``None`` lê até o fim da base.
        """
        total = self.contar() if fim is None else int(fim)
        sql = (
            f'SELECT {_aspas(coluna)} FROM dados '
            "WHERE amostra >= ? AND amostra < ? ORDER BY amostra"
        )
        try:
            linhas = self._conexao.execute(sql, (int(inicio), total)).fetchall()
        except sqlite3.Error as exc:
            raise ErroBase(f"Falha ao ler a coluna '{coluna}': {exc}") from exc
        return np.fromiter((linha[0] for linha in linhas), dtype=np.float64)
