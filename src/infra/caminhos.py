"""Caminhos e diretórios de dados do aplicativo."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def raiz_projeto() -> Path:
    """Diretório que contém ``pyproject.toml`` (ou o diretório atual)."""
    atual = Path(__file__).resolve()
    for pasta in atual.parents:
        if (pasta / "pyproject.toml").is_file():
            return pasta
    return Path.cwd()


def pasta_arquivos() -> Path:
    """Pasta ``arquivos/``, onde ficam as bases internas."""
    return raiz_projeto() / "arquivos"


def pasta_logs() -> Path:
    """Pasta ``logs/``, onde fica o ``app.log``."""
    return raiz_projeto() / "logs"


def pasta_temporarios() -> Path:
    """Pasta ``arquivos/.temporarios/`` para bases importadas não salvas."""
    return pasta_arquivos() / ".temporarios"


def caminho_log() -> Path:
    """Caminho completo do arquivo de log rotativo."""
    return pasta_logs() / "app.log"


def garantir_pastas() -> None:
    """Cria ``arquivos/``, ``logs/`` e ``arquivos/.temporarios/`` se preciso."""
    pasta_arquivos().mkdir(parents=True, exist_ok=True)
    pasta_logs().mkdir(parents=True, exist_ok=True)
    pasta_temporarios().mkdir(parents=True, exist_ok=True)
