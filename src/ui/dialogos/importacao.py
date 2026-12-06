"""Diálogo de mapeamento de sensores na importação de filtros."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTableWidget,
    QVBoxLayout,
)

from core.filtros.cadeia import ConjuntoFiltros


class MapeamentoFiltrosDialog(QDialog):
    """Associa sensores de um JSON de filtros aos sensores da base ativa.

    Também alerta sobre fs diferente e sobre sensores do arquivo sem
    correspondência, que serão descartados.
    """

    def __init__(
        self,
        conjunto: ConjuntoFiltros,
        sensores_base: list[str],
        fs_base: float,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Importar filtros")
        self.resize(640, 420)
        self._conjunto = conjunto
        self._sensores_base = sensores_base
        self._combos: list[QComboBox] = []

        layout = QVBoxLayout(self)
        texto = (
            "Associe cada sensor do arquivo a um sensor da base ativa, "
            "ou escolha Descartar."
        )
        if abs(float(conjunto.taxa_amostragem_hz) - float(fs_base)) > 1e-9:
            texto += (
                f"\n\nAtenção: o arquivo foi projetado para fs="
                f"{conjunto.taxa_amostragem_hz:g} Hz, mas a base ativa usa "
                f"fs={fs_base:g} Hz. Os coeficientes serão importados como estão."
            )
        if not sensores_base:
            texto += "\n\nA base ativa não possui sensores compatíveis."
        excedentes = [
            cadeia.sensor
            for cadeia in conjunto.cadeias
            if cadeia.sensor not in sensores_base
        ]
        if excedentes:
            texto += (
                "\n\nAtenção: os sensores do arquivo sem correspondência serão "
                "descartados se permanecerem como Descartar: "
                + ", ".join(excedentes)
                + "."
            )
        aviso = QLabel(texto)
        aviso.setWordWrap(True)
        layout.addWidget(aviso)

        tabela = QTableWidget(len(conjunto.cadeias), 2)
        tabela.setHorizontalHeaderLabels(["Sensor do arquivo", "Sensor da base"])
        tabela.horizontalHeader().setStretchLastSection(True)
        for linha, cadeia in enumerate(conjunto.cadeias):
            from PySide6.QtWidgets import QTableWidgetItem

            tabela.setItem(linha, 0, QTableWidgetItem(cadeia.sensor))
            combo = QComboBox()
            combo.addItem("Descartar", None)
            for nome in sensores_base:
                combo.addItem(nome, nome)
            if cadeia.sensor in sensores_base:
                combo.setCurrentIndex(sensores_base.index(cadeia.sensor) + 1)
            tabela.setCellWidget(linha, 1, combo)
            self._combos.append(combo)
        layout.addWidget(tabela, 1)

        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)

    def mapeamento(self) -> dict[str, str | None]:
        """Mapa ``sensor_do_arquivo -> sensor_da_base`` (``None`` = descartar)."""
        return {
            cadeia.sensor: combo.currentData()
            for cadeia, combo in zip(self._conjunto.cadeias, self._combos)
        }
