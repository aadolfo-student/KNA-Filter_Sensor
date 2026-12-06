"""Confirmação em duas etapas para exclusão de base."""

from __future__ import annotations

from PySide6.QtWidgets import QInputDialog, QMessageBox


def confirmar_exclusao(parent, nome: str) -> bool:
    """Confirma a exclusão em duas etapas, exigindo digitar o nome exato.

    Returns:
        ``True`` somente se o usuário confirmar e digitar corretamente o nome.
    """
    resposta = QMessageBox.warning(
        parent,
        "Excluir base",
        f"Excluir a base '{nome}'?\n\n"
        "Os dados serão apagados permanentemente e não poderão ser recuperados.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if resposta != QMessageBox.StandardButton.Yes:
        return False
    texto, ok = QInputDialog.getText(
        parent,
        "Confirmação final",
        f"Digite o nome exato da base para confirmar a exclusão:\n{nome}",
    )
    if not ok:
        return False
    if texto != nome:
        QMessageBox.warning(
            parent,
            "Nome incorreto",
            "O nome digitado não coincide. A base NÃO foi excluída.",
        )
        return False
    return True
