"""Configuração de logging e hooks globais de exceção."""

from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from typing import Callable

from infra import caminhos
from infra.constantes import ARQUIVOS_LOG, TAMANHO_MAX_LOG_BYTES

_FORMATO = (
    "%(asctime)s [%(levelname)s] %(name)s "
    "(%(filename)s:%(lineno)d): %(message)s"
)

_configurado = False


def configurar_logging(nivel: int = logging.INFO) -> None:
    """Configura o log rotativo em ``logs/app.log`` e no console.

    A função é idempotente: chamadas repetidas não duplicam handlers.
    """
    global _configurado
    if _configurado:
        return
    caminhos.garantir_pastas()
    raiz = logging.getLogger()
    raiz.setLevel(nivel)

    arquivo = RotatingFileHandler(
        caminhos.caminho_log(),
        maxBytes=TAMANHO_MAX_LOG_BYTES,
        backupCount=ARQUIVOS_LOG,
        encoding="utf-8",
    )
    arquivo.setFormatter(logging.Formatter(_FORMATO))

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter(_FORMATO))

    raiz.addHandler(arquivo)
    raiz.addHandler(console)
    _configurado = True


def instalar_excepthooks(mostrar_erro: Callable[[str, str], None] | None = None) -> None:
    """Instala hooks de exceção não tratada para a thread principal e demais threads.

    Args:
        mostrar_erro: Callback opcional chamado com ``(mensagem, caminho_log)``
            para apresentar um diálogo ao usuário. A exceção completa é sempre
            registrada no log.
    """
    log = logging.getLogger("kna.excecoes")
    caminho = str(caminhos.caminho_log())

    def _tratar(tipo, valor, traceback_):
        if issubclass(tipo, KeyboardInterrupt):
            sys.__excepthook__(tipo, valor, traceback_)
            return
        log.critical("Exceção não tratada", exc_info=(tipo, valor, traceback_))
        if mostrar_erro is not None:
            try:
                mostrar_erro(str(valor), caminho)
            except Exception:
                log.exception("Falha ao apresentar diálogo de erro")

    def _tratar_thread(args):
        _tratar(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = _tratar
    threading.excepthook = _tratar_thread
