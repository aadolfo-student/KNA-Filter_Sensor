from __future__ import annotations

import pytest

pytest.importorskip("pytestqt")

from kna_filter_sensor.core.modelo import TipoGrafico
from kna_filter_sensor.ui.grade_paineis import GradePaineis
from kna_filter_sensor.ui.painel_grafico import PainelGrafico


def test_divisao_e_remocao(qtbot) -> None:
    grade = GradePaineis()
    qtbot.addWidget(grade)
    grade.resize(800, 600)
    grade.show()
    qtbot.wait(50)

    tipos = [
        TipoGrafico.T_E,
        TipoGrafico.Z_E,
        TipoGrafico.T_S,
        TipoGrafico.Z_S,
    ]
    for tipo in tipos:
        grade.adicionar(PainelGrafico(tipo))
        qtbot.wait(20)

    assert grade.quantidade == 4
    assert all(grade.contem(tipo) for tipo in tipos)
    assert {p.tipo for p in grade.paineis()} == set(tipos)

    assert grade.remover(TipoGrafico.Z_E)
    assert grade.quantidade == 3
    assert not grade.contem(TipoGrafico.Z_E)
    assert grade.painel(TipoGrafico.T_S) is not None


def test_substituicao_superior_esquerdo(qtbot) -> None:
    grade = GradePaineis()
    qtbot.addWidget(grade)
    grade.resize(800, 600)
    grade.show()
    for tipo in (TipoGrafico.T_E, TipoGrafico.T_S):
        grade.adicionar(PainelGrafico(tipo))
    qtbot.wait(20)
    antigo = grade.substituir_superior_esquerdo(
        PainelGrafico(TipoGrafico.Z_E)
    )
    assert antigo is TipoGrafico.T_E
    assert grade.contem(TipoGrafico.Z_E)
    assert not grade.contem(TipoGrafico.T_E)
    assert grade.quantidade == 2
