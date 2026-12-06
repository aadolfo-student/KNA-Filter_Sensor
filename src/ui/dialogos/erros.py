"""Diálogo padrão de erro com caminho do log e botão para abri-lo."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox


def mostrar_erro(
    parent,
    mensagem: str,
    caminho_log: Path | str | None = None,
    titulo: str = "Erro",
) -> None:
    """Exibe um erro crítico, opcionalmente com botão para abrir o log."""
    caixa = QMessageBox(parent)
    caixa.setIcon(QMessageBox.Icon.Critical)
    caixa.setWindowTitle(titulo)
    texto = mensagem
    if caminho_log is not None:
        texto += f"\n\nDetalhes no log:\n{caminho_log}"
    caixa.setText(texto)
    botao_ok = caixa.addButton(QMessageBox.StandardButton.Ok)
    botao_log = None
    if caminho_log is not None:
        botao_log = caixa.addButton("Abrir log", QMessageBox.ButtonRole.ActionRole)
    caixa.exec()
    if botao_log is not None and caixa.clickedButton() is botao_log:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho_log)))
    _ = botao_ok


def mostrar_aviso(parent, mensagem: str, titulo: str = "Aviso") -> None:
    """Exibe um aviso simples."""
    QMessageBox.warning(parent, titulo, mensagem)


def confirmar(parent, mensagem: str, titulo: str = "Confirmação") -> bool:
    """Pergunta Sim/Não, com "Não" como opção padrão."""
    resposta = QMessageBox.question(
        parent,
        titulo,
        mensagem,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return resposta == QMessageBox.StandardButton.Yes
