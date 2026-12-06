"""Diálogo de nome da base, com validação e repetição sem fechar a conexão."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QInputDialog, QMessageBox

from core.erros import ErroNomeBase
from core.persistencia.registro import garantir_nome_livre


def pedir_nome_base(
    parent, pasta_arquivos: Path, sugerido: str = ""
) -> str | None:
    """Pede um nome válido e livre para a nova base.

    Repete a pergunta enquanto o nome for inválido ou já existir, sem fechar
    a conexão.

    Returns:
        O nome validado, ou ``None`` se o usuário cancelar.
    """
    texto = sugerido
    while True:
        texto, ok = QInputDialog.getText(
            parent,
            "Nome da base",
            "Informe o nome da nova base:",
            text=texto,
        )
        if not ok:
            return None
        try:
            return garantir_nome_livre(texto, pasta_arquivos)
        except ErroNomeBase as exc:
            QMessageBox.warning(parent, "Nome inválido", str(exc))
            texto = texto.strip()
