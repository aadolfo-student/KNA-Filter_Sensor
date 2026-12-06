"""Diálogo de seleção do algoritmo de um novo filtro."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from core.filtros.catalogo import ALGORITMOS


class NovoFiltroDialog(QDialog):
    """Lista os algoritmos do catálogo para criar uma nova camada."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Novo filtro")
        self.resize(320, 320)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Escolha o algoritmo da nova camada:"))
        self.lista = QListWidget()
        for chave in ALGORITMOS:
            item = QListWidgetItem(ALGORITMOS[chave].rotulo)
            item.setData(Qt.ItemDataRole.UserRole, chave)
            self.lista.addItem(item)
        self.lista.setCurrentRow(0)
        layout.addWidget(self.lista, 1)
        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)
        self.lista.doubleClicked.connect(lambda *_args: self.accept())

    def algoritmo(self) -> str | None:
        """Chave do algoritmo selecionado, ou ``None``."""
        item = self.lista.currentItem()
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)
