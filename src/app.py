"""Bootstrap da aplicação Qt, logging e hooks de exceção."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from infra import caminhos
from infra.log import configurar_logging, instalar_excepthooks

log = logging.getLogger(__name__)


def _mostrar_erro_fatal(mensagem: str, caminho_log: str) -> None:
    QMessageBox.critical(
        None,
        "Erro inesperado",
        "Ocorreu um erro inesperado.\n\n"
        f"{mensagem}\n\nDetalhes no log:\n{caminho_log}",
    )


def main() -> int:
    """Inicializa logging, pastas, ``QApplication`` e a janela principal.

    Returns:
        O código de saída do laço de eventos do Qt.
    """
    configurar_logging()
    caminhos.garantir_pastas()

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setApplicationName("KNA Filter Sensor")
    app.setOrganizationName("KNA")
    instalar_excepthooks(_mostrar_erro_fatal)

    from ui.janela_principal import JanelaPrincipal

    janela = JanelaPrincipal()
    janela.show()
    log.info("KNA Filter Sensor iniciado.")
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
