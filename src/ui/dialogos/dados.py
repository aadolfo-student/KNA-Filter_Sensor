"""Popup de ações sobre as bases de dados."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QVBoxLayout,
)


class DadosDialog(QDialog):
    """Popup com as ações sobre bases de dados.

    O diálogo apenas registra a escolha em ``acao``; a janela principal
    executa o fluxo correspondente.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Dados")
        self.resize(360, 300)
        self.acao: str | None = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Escolha uma ação sobre as bases de dados:"))
        for chave, rotulo, dica in (
            ("abrir", "Abrir base interna", "Abrir uma base já salva em arquivos/"),
            (
                "exportar",
                "Exportar base ativa",
                "Salvar a base ativa em um JSON colunar",
            ),
            (
                "importar",
                "Importar base externa",
                "Abrir um JSON externo como base efêmera",
            ),
            (
                "criar",
                "Criar nova base",
                "Conectar a uma fonte e iniciar uma nova coleta",
            ),
            (
                "salvar",
                "Salvar base importada",
                "Incorporar aos arquivos internos a base importada ainda não salva",
            ),
            ("excluir", "Excluir base", "Apagar permanentemente uma base interna"),
        ):
            botao = QPushButton(rotulo)
            botao.setToolTip(dica)
            botao.clicked.connect(lambda _=False, c=chave: self._escolher(c))
            layout.addWidget(botao)
        layout.addStretch(1)
        botoes = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)

    def _escolher(self, acao: str) -> None:
        self.acao = acao
        self.accept()
