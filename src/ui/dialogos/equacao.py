"""Popup da equação de diferença, com fatoração e cópia."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from core.filtros.cadeia import fatorar_cadeia
from core.modelo import CadeiaFiltros
from servicos.tarefas import executar


class EquacaoDialog(QDialog):
    """Popup da equação de diferença, com cópia e fatoração sob demanda."""

    def __init__(
        self,
        texto: str,
        avisos: list[str],
        cadeia: CadeiaFiltros,
        fs: float,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Equação de diferença — cadeia resultante")
        self.resize(700, 420)
        self._cadeia = cadeia
        self._fs = fs
        self._fatorada = False
        layout = QVBoxLayout(self)
        for aviso in avisos:
            rotulo = QLabel(aviso)
            rotulo.setWordWrap(True)
            rotulo.setStyleSheet("color: #8a6d3b; background: #fcf8e3; padding: 4px;")
            layout.addWidget(rotulo)
        self.texto = QPlainTextEdit()
        self.texto.setReadOnly(True)
        self.texto.setPlainText(texto)
        self.texto.setStyleSheet("font-family: monospace;")
        layout.addWidget(self.texto, 1)

        linha = QDialogButtonBox()
        self.botao_fatorar = QPushButton("Fatorar")
        self.botao_fatorar.setToolTip("Fatorar H(z) com sympy")
        self.botao_fatorar.clicked.connect(self._fatorar)
        self.botao_copiar = QPushButton("Copiar")
        self.botao_copiar.clicked.connect(self._copiar)
        linha.addButton(self.botao_fatorar, QDialogButtonBox.ButtonRole.ActionRole)
        linha.addButton(self.botao_copiar, QDialogButtonBox.ButtonRole.ActionRole)
        linha.addButton(QDialogButtonBox.StandardButton.Close)
        linha.rejected.connect(self.reject)
        layout.addWidget(linha)

    def _copiar(self) -> None:
        """Copia o texto atual da equação para a área de transferência."""
        QApplication.clipboard().setText(self.texto.toPlainText())

    def _fatorar(self) -> None:
        """Executa a fatoração com sympy no pool, sem bloquear a UI."""
        if self._fatorada:
            return
        self.botao_fatorar.setEnabled(False)
        self.texto.setPlainText("Fatorando com sympy...")
        tarefa, sinais = executar(fatorar_cadeia, self._cadeia, self._fs)
        self._tarefa = tarefa

        def concluir(resultado) -> None:
            self._fatorada = True
            self.texto.setPlainText(str(resultado))
            self.botao_fatorar.setEnabled(True)

        def falhar(mensagem: str) -> None:
            self.texto.setPlainText(f"Falha ao fatorar: {mensagem}")
            self.botao_fatorar.setEnabled(True)

        sinais.concluida.connect(concluir)
        sinais.falhou.connect(falhar)
