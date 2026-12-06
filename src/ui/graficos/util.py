"""Adaptadores QtCharts: séries, eixos e tema dos painéis."""

from __future__ import annotations

import math

from PySide6.QtCharts import QChart, QChartView, QLineSeries, QValueAxis
from PySide6.QtCore import QMargins, QPointF, Qt
from PySide6.QtGui import QPainter
# Correto
from PySide6.QtCharts import QChartView


def criar_chart(titulo: str = "") -> tuple[QChart, QLineSeries, QValueAxis, QValueAxis]:
    """Cria um gráfico QtCharts com uma série de linha e eixos X/Y."""
    chart = QChart()
    chart.setTitle(titulo)
    chart.setAnimationOptions(QChart.AnimationOption.NoAnimation)
    chart.legend().setVisible(False)
    chart.setMargins(QMargins(4, 4, 4, 4))

    serie = QLineSeries()
    chart.addSeries(serie)

    eixo_x = QValueAxis()
    eixo_y = QValueAxis()
    eixo_x.setLabelFormat("%.3f")
    eixo_y.setLabelFormat("%.3f")
    chart.addAxis(eixo_x, Qt.AlignmentFlag.AlignBottom)
    chart.addAxis(eixo_y, Qt.AlignmentFlag.AlignLeft)
    serie.attachAxis(eixo_x)
    serie.attachAxis(eixo_y)
    return chart, serie, eixo_x, eixo_y


def criar_view(chart: QChart) -> QChartView:
    """Cria a ``QChartView`` com antialiasing e interação de zoom/pan."""
    view = GraficoView(chart)
    view.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    return view


class GraficoView(QChartView):
    """QChartView com zoom horizontal (roda) e deslocamento (arrastar)."""

    def __init__(self, chart: QChart) -> None:
        super().__init__(chart)
        self._ultimo_x = None

    def _eixo_horizontal(self):
        """Primeiro eixo horizontal do gráfico, se existir."""
        eixos = self.chart().axes(Qt.Orientation.Horizontal)
        return eixos[0] if eixos else None

    def wheelEvent(self, evento) -> None:
        """Aplica zoom horizontal em torno do centro do eixo."""
        eixo = self._eixo_horizontal()
        if eixo is None:
            super().wheelEvent(evento)
            return
        minimo = eixo.min()
        maximo = eixo.max()
        fator = 0.8 if evento.angleDelta().y() > 0 else 1.25
        centro = (minimo + maximo) / 2.0
        meia = max((maximo - minimo) / 2.0 * fator, 1e-9)
        eixo.setRange(centro - meia, centro + meia)
        evento.accept()

    def mousePressEvent(self, evento) -> None:
        """Registra a posição inicial do arrasto horizontal."""
        if evento.button() == Qt.MouseButton.LeftButton:
            self._ultimo_x = evento.position().x()
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento) -> None:
        """Desloca o eixo horizontal proporcionalmente ao arrasto do mouse."""
        if self._ultimo_x is None:
            super().mouseMoveEvent(evento)
            return
        eixo = self._eixo_horizontal()
        if eixo is None:
            return
        largura = max(1.0, self.chart().plotArea().width())
        deslocamento = (evento.position().x() - self._ultimo_x) / largura
        intervalo = eixo.max() - eixo.min()
        delta = -deslocamento * intervalo
        eixo.setRange(eixo.min() + delta, eixo.max() + delta)
        self._ultimo_x = evento.position().x()
        evento.accept()

    def mouseReleaseEvent(self, evento) -> None:
        """Encerra o arrasto horizontal."""
        self._ultimo_x = None
        super().mouseReleaseEvent(evento)


def preencher_serie(serie: QLineSeries, x, y) -> None:
    """Substitui os pontos da série, ignorando pares com valores não finitos."""
    pontos = []
    for a, b in zip(x, y):
        valor_x = float(a)
        valor_y = float(b)
        if math.isfinite(valor_x) and math.isfinite(valor_y):
            pontos.append(QPointF(valor_x, valor_y))
    if pontos:
        serie.replace(pontos)
    else:
        serie.clear()


def ajustar_eixos(
    eixo_x: QValueAxis,
    eixo_y: QValueAxis,
    x,
    y,
    titulo_x: str,
    titulo_y: str,
    faixa_y: tuple[float, float] | None = None,
) -> tuple[float, float]:
    """Ajusta títulos e intervalos dos eixos, com margem de 5% no eixo Y.

    Quando ``faixa_y`` é fornecida, ela define o intervalo base do eixo Y
    (usada para manter a referência ``min``/``max`` do sensor). O gráfico
    nunca fica com intervalo degenerado.

    Returns:
        O intervalo Y efetivamente aplicado, incluindo a margem.
    """
    xs = [float(valor) for valor in x]
    ys = [float(valor) for valor in y if math.isfinite(float(valor))]
    eixo_x.setTitleText(titulo_x)
    eixo_y.setTitleText(titulo_y)
    if xs:
        minimo_x = min(xs)
        maximo_x = max(xs)
        if minimo_x == maximo_x:
            minimo_x -= 1.0
            maximo_x += 1.0
        eixo_x.setRange(minimo_x, maximo_x)
    if faixa_y is not None:
        minimo_y, maximo_y = faixa_y
    elif ys:
        minimo_y = min(ys)
        maximo_y = max(ys)
    else:
        minimo_y, maximo_y = -1.0, 1.0
    if minimo_y == maximo_y:
        minimo_y -= 1.0
        maximo_y += 1.0
    margem = (maximo_y - minimo_y) * 0.05
    eixo_y.setRange(minimo_y - margem, maximo_y + margem)
    return minimo_y - margem, maximo_y + margem


def faixa_expandida(
    faixa_atual: tuple[float, float] | None,
    faixa_inicial: tuple[float, float] | None,
    dados,
) -> tuple[float, float]:
    """Calcula uma faixa Y que nunca encolhe durante a sessão.

    Combina a faixa inicial (``min``/``max`` do sensor), a faixa já usada e
    os valores atuais dos dados.
    """
    candidatos = list(faixa_inicial or ()) + list(faixa_atual or ())
    valores = [float(v) for v in dados if math.isfinite(float(v))]
    if valores:
        candidatos.extend([min(valores), max(valores)])
    if not candidatos:
        return (-1.0, 1.0)
    return (min(candidatos), max(candidatos))
