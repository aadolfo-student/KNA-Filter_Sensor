"""Diálogo de seleção de base interna."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.persistencia.registro import InfoBase


def _formatar_tamanho(bytes_: int) -> str:
    """Formata bytes em B/KiB/MiB/GiB para a coluna de tamanho."""
    if bytes_ < 1024:
        return f"{bytes_} B"
    if bytes_ < 1024**2:
        return f"{bytes_ / 1024:.1f} KiB"
    if bytes_ < 1024**3:
        return f"{bytes_ / 1024**2:.1f} MiB"
    return f"{bytes_ / 1024**3:.2f} GiB"


class AbrirBaseDialog(QDialog):
    """Tabela de seleção de uma base interna para abrir ou excluir."""

    def __init__(self, bases: list[InfoBase], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Abrir base")
        self.resize(760, 420)
        self._bases = bases
        layout = QVBoxLayout(self)
        if not bases:
            layout.addWidget(QLabel("Nenhuma base interna encontrada."))
        tabela = QTableWidget(len(bases), 6)
        tabela.setHorizontalHeaderLabels(
            ["Nome", "Criada em", "fs (Hz)", "Sensores", "Amostras", "Tamanho"]
        )
        tabela.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tabela.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        tabela.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        for linha, info in enumerate(bases):
            valores = [
                info.nome,
                info.criado_em,
                f"{info.taxa_amostragem_hz:g}",
                str(info.n_sensores),
                str(info.n_amostras),
                _formatar_tamanho(info.tamanho_bytes),
            ]
            for coluna, valor in enumerate(valores):
                tabela.setItem(linha, coluna, QTableWidgetItem(valor))
        tabela.resizeColumnsToContents()
        if bases:
            tabela.selectRow(0)
        layout.addWidget(tabela, 1)
        self._tabela = tabela
        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel
        )
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)
        tabela.doubleClicked.connect(lambda *_args: self.accept())

    def base_selecionada(self) -> InfoBase | None:
        """Base correspondente à linha selecionada, ou ``None``."""
        linhas = self._tabela.selectionModel().selectedRows()
        if not linhas:
            return None
        return self._bases[linhas[0].row()]
