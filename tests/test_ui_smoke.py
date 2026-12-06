from __future__ import annotations

import pytest

pytest.importorskip("pytestqt")

from kna_filter_sensor.infra import caminhos
from kna_filter_sensor.ui.janela_principal import JanelaPrincipal


def test_janela_abre(qtbot, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(caminhos, "pasta_arquivos", lambda: tmp_path / "arquivos")
    monkeypatch.setattr(
        caminhos, "pasta_temporarios", lambda: tmp_path / "arquivos" / ".temporarios"
    )
    janela = JanelaPrincipal()
    qtbot.addWidget(janela)
    janela.show()
    qtbot.wait(50)
    assert janela.barra is not None
    assert janela.grade is not None
    assert janela.painel_filtros is not None
    assert janela.sessao.estado.value == "Desconectado"
    janela.close()
