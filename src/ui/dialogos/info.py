"""Diálogo de informações do cabeçalho da base ativa."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.modelo import Cabecalho


class InfoCabecalhoDialog(QDialog):
    """Mostra taxa de amostragem e metadados dos sensores da base ativa."""

    def __init__(self, cabecalho: Cabecalho, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Info — {cabecalho.nome}")
        self.resize(680, 420)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                f"Taxa de amostragem: {cabecalho.taxa_amostragem_hz:g} Hz\n"
                f"Amostras: {cabecalho.n_amostras}"
            )
        )
        tabela = QTableWidget(len(cabecalho.sensores), 5)
        tabela.setHorizontalHeaderLabels(["Nome", "Unidade", "Tipo", "min", "max"])
        tabela.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for linha, sensor in enumerate(cabecalho.sensores):
            tabela.setItem(linha, 0, QTableWidgetItem(sensor.nome))
            tabela.setItem(
                linha, 1, QTableWidgetItem(sensor.unidade or "—")
            )
            tabela.setItem(linha, 2, QTableWidgetItem(sensor.tipo.value))
            tabela.setItem(linha, 3, QTableWidgetItem(f"{sensor.minimo:g}"))
            tabela.setItem(linha, 4, QTableWidgetItem(f"{sensor.maximo:g}"))
        tabela.resizeColumnsToContents()
        layout.addWidget(tabela, 1)
        botoes = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        botoes.rejected.connect(self.reject)
        botoes.accepted.connect(self.accept)
        layout.addWidget(botoes)
