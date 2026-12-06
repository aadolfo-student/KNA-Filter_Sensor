"""Diálogo de progresso para importação e exportação."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)


class DialogoProgresso(QDialog):
    """Barra de progresso modal para importação e exportação.

    O atributo ``cancelado`` é consultado periodicamente pela tarefa em
    execução; fechar o diálogo também solicita o cancelamento.
    """

    def __init__(self, titulo: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setModal(True)
        self.resize(420, 140)
        self.cancelado = False
        layout = QVBoxLayout(self)
        self.rotulo = QLabel("Iniciando...")
        self.rotulo.setWordWrap(True)
        layout.addWidget(self.rotulo)
        self.barra = QProgressBar()
        self.barra.setRange(0, 100)
        self.barra.setValue(0)
        layout.addWidget(self.barra)
        linha = QHBoxLayout()
        linha.addStretch(1)
        self.botao_cancelar = QPushButton("Cancelar")
        self.botao_cancelar.clicked.connect(self._cancelar)
        linha.addWidget(self.botao_cancelar)
        layout.addLayout(linha)

    def _cancelar(self) -> None:
        """Marca o cancelamento e desabilita o botão."""
        self.cancelado = True
        self.botao_cancelar.setEnabled(False)
        self.rotulo.setText("Cancelando...")

    def atualizar(self, percentual: int, texto: str | None = None) -> None:
        """Atualiza a barra (0–100) e, opcionalmente, o texto exibido."""
        self.barra.setValue(max(0, min(100, int(percentual))))
        if texto is not None:
            self.rotulo.setText(texto)

    def closeEvent(self, evento) -> None:
        """Fechar a janela equivale a cancelar a operação."""
        self.cancelado = True
        super().closeEvent(evento)
