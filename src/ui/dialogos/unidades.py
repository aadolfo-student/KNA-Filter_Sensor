"""Diálogo de unidades de medida dos sensores."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.protocolo.mensagens import CabecalhoFonte


class UnidadesDialog(QDialog):
    """Pede a unidade opcional de cada sensor logo após o cabeçalho.

    Enquanto o diálogo está aberto, as amostras recebidas ficam em memória e
    o buffer é descartado a cada 30 segundos (aviso exibido ao usuário).
    """

    def __init__(self, fonte: CabecalhoFonte, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Unidades de medida")
        self.resize(640, 420)
        self._sensores = list(fonte.sensores)
        self._campos: list[QLineEdit] = []

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                f"Taxa de amostragem: {fonte.taxa_amostragem_hz:g} Hz\n"
                "Informe a unidade de cada sensor (opcional)."
            )
        )
        tabela = QTableWidget(len(self._sensores), 5)
        tabela.setHorizontalHeaderLabels(["Nome", "Tipo", "min", "max", "Unidade"])
        tabela.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for linha, sensor in enumerate(self._sensores):
            tabela.setItem(linha, 0, QTableWidgetItem(sensor.nome))
            tabela.setItem(linha, 1, QTableWidgetItem(sensor.tipo.value))
            tabela.setItem(linha, 2, QTableWidgetItem(f"{sensor.minimo:g}"))
            tabela.setItem(linha, 3, QTableWidgetItem(f"{sensor.maximo:g}"))
            campo = QLineEdit()
            campo.setPlaceholderText("sem unidade")
            tabela.setCellWidget(linha, 4, campo)
            self._campos.append(campo)
        tabela.resizeColumnsToContents()
        layout.addWidget(tabela, 1)
        aviso = QLabel(
            "Enquanto este diálogo estiver aberto, as amostras recebidas ficam em "
            "memória e o buffer é descartado a cada 30 segundos."
        )
        aviso.setWordWrap(True)
        layout.addWidget(aviso)
        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)

    def unidades(self) -> dict[str, str]:
        """Unidades informadas, por nome de sensor (string possivelmente vazia)."""
        return {
            sensor.nome: campo.text().strip()
            for sensor, campo in zip(self._sensores, self._campos)
        }
