"""Painel de gráfico individual, com cabeçalho, abas e mensagens."""

from __future__ import annotations

import math

from PySide6.QtCharts import QChart, QLineSeries, QScatterSeries, QValueAxis
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.modelo import TipoGrafico
from infra.constantes import (
    JANELA_EXIBICAO_MAX,
    JANELA_EXIBICAO_MIN,
    JANELA_EXIBICAO_PADRAO,
)
from ui.graficos.util import (
    ajustar_eixos,
    criar_chart,
    criar_view,
    faixa_expandida,
    preencher_serie,
)


class PainelGrafico(QFrame):
    """Painel individual de gráfico, com cabeçalho, mensagens e desenho.

    Um painel é criado para um :class:`TipoGrafico` e não muda de tipo. O
    conteúdo pode ser atualizado continuamente (tempo), sob demanda
    (espectros/impulso/resposta) ou exibido como mensagem de estado.
    """

    atualizar_solicitado = Signal()
    janela_alterada = Signal(int)
    pausa_alterada = Signal(bool)
    navegacao_alterada = Signal(int)

    def __init__(self, tipo: TipoGrafico, parent=None) -> None:
        super().__init__(parent)
        self.tipo = tipo
        self._pausado = False
        self._faixa_inicial: tuple[float, float] | None = None
        self._faixa_atual: tuple[float, float] | None = None
        self._desatualizado = False
        self._series_pz_extras: list[QLineSeries] = []
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumSize(160, 120)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        cabecalho = QHBoxLayout()
        cabecalho.setSpacing(4)
        titulo = QLabel(self._titulo_padrao())
        titulo.setStyleSheet("font-weight: bold;")
        cabecalho.addWidget(titulo)

        self.spin_janela = QSpinBox()
        self.spin_janela.setRange(JANELA_EXIBICAO_MIN, JANELA_EXIBICAO_MAX)
        self.spin_janela.setValue(JANELA_EXIBICAO_PADRAO)
        self.spin_janela.setToolTip("Janela de exibição (amostras)")
        self.spin_janela.setPrefix("W ")
        self.spin_janela.valueChanged.connect(self.janela_alterada.emit)
        cabecalho.addWidget(self.spin_janela)

        self.check_auto = QCheckBox("Auto")
        self.check_auto.setChecked(True)
        self.check_auto.setToolTip("Acompanhar a amostra mais recente")
        cabecalho.addWidget(self.check_auto)

        self.botao_pausa = QToolButton()
        self.botao_pausa.setText("Pausar")
        self.botao_pausa.setCheckable(True)
        self.botao_pausa.setToolTip("Congela/retoma o desenho deste painel")
        self.botao_pausa.toggled.connect(self._ao_pausar)
        cabecalho.addWidget(self.botao_pausa)

        self.botao_atualizar = QPushButton("Calcular")
        self.botao_atualizar.setToolTip("Recalcular este gráfico sob demanda")
        self.botao_atualizar.clicked.connect(self.atualizar_solicitado.emit)
        cabecalho.addWidget(self.botao_atualizar)

        self.slider_nav = QSlider(Qt.Orientation.Horizontal)
        self.slider_nav.setToolTip("Posição da janela na base salva")
        self.slider_nav.setVisible(False)
        self.slider_nav.valueChanged.connect(self.navegacao_alterada.emit)
        cabecalho.addWidget(self.slider_nav, 1)

        layout.addLayout(cabecalho)

        self.rotulo_estado = QLabel("")
        self.rotulo_estado.setWordWrap(True)
        layout.addWidget(self.rotulo_estado)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        self.rotulo_mensagem = QLabel("Clique para calcular")
        self.rotulo_mensagem.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rotulo_mensagem.setWordWrap(True)
        self.stack.addWidget(self.rotulo_mensagem)

        if tipo is TipoGrafico.RESPOSTA_FREQ:
            self.abas = QTabWidget()
            self._criar_aba_frequencia(self.abas)
            self._criar_aba_polos(self.abas)
            self.stack.addWidget(self.abas)
        else:
            self._criar_grafico_simples()
        self.stack.setCurrentIndex(0)

        if tipo in {TipoGrafico.IMPULSO, TipoGrafico.RESPOSTA_FREQ}:
            self.spin_janela.setVisible(False)
            self.check_auto.setVisible(False)
            self.botao_pausa.setVisible(False)
            self.botao_atualizar.setText(
                "Calcular" if tipo is TipoGrafico.IMPULSO else "Atualizar"
            )
        elif tipo in {TipoGrafico.Z_E, TipoGrafico.Z_S}:
            self.check_auto.setVisible(False)
            self.botao_atualizar.setText("Atualizar")
        else:
            self.botao_atualizar.setVisible(False)

    # ------------------------------------------------------------------ setup
    def _titulo_padrao(self) -> str:
        """Título em PT-BR correspondente ao tipo de gráfico."""
        return {
            TipoGrafico.T_E: "Tempo — entrada",
            TipoGrafico.Z_E: "Espectro — entrada",
            TipoGrafico.T_S: "Tempo — saída filtrada",
            TipoGrafico.Z_S: "Espectro — saída filtrada",
            TipoGrafico.IMPULSO: "Resposta ao impulso h[n]",
            TipoGrafico.RESPOSTA_FREQ: "Resposta em frequência |H(f)|",
        }[self.tipo]

    def _criar_grafico_simples(self) -> None:
        """Cria o gráfico de uma única série usado pelos painéis comuns."""
        chart, serie, eixo_x, eixo_y = criar_chart()
        self.chart = chart
        self.serie = serie
        self.eixo_x = eixo_x
        self.eixo_y = eixo_y
        self.view = criar_view(chart)
        self.stack.addWidget(self.view)

    def _criar_aba_frequencia(self, abas: QTabWidget) -> None:
        """Adiciona a aba com a resposta em frequência ``|H(f)|``."""
        pagina = QWidget()
        layout = QVBoxLayout(pagina)
        layout.setContentsMargins(0, 0, 0, 0)
        chart, serie, eixo_x, eixo_y = criar_chart()
        self.chart = chart
        self.serie = serie
        self.eixo_x = eixo_x
        self.eixo_y = eixo_y
        self.view = criar_view(chart)
        layout.addWidget(self.view)
        abas.addTab(pagina, "Resposta em frequência")

    def _criar_aba_polos(self, abas: QTabWidget) -> None:
        """Adiciona a aba do plano complexo com polos, zeros e círculo unitário."""
        from PySide6.QtWidgets import QVBoxLayout as _VBox

        pagina = QWidget()
        layout = _VBox(pagina)
        layout.setContentsMargins(0, 0, 0, 0)
        self.chart_pz = QChart()
        self.chart_pz.setAnimationOptions(QChart.AnimationOption.NoAnimation)
        self.chart_pz.legend().setVisible(False)
        self.eixo_pz_x = QValueAxis()
        self.eixo_pz_y = QValueAxis()
        self.eixo_pz_x.setTitleText("Real")
        self.eixo_pz_y.setTitleText("Imaginário")
        self.chart_pz.addAxis(self.eixo_pz_x, Qt.AlignmentFlag.AlignBottom)
        self.chart_pz.addAxis(self.eixo_pz_y, Qt.AlignmentFlag.AlignLeft)
        self._serie_circulo = QLineSeries()
        self._serie_circulo.setPen(QPen(QColor(120, 120, 120), 1, Qt.PenStyle.DashLine))
        self.chart_pz.addSeries(self._serie_circulo)
        self._serie_circulo.attachAxis(self.eixo_pz_x)
        self._serie_circulo.attachAxis(self.eixo_pz_y)
        self._serie_zeros = QScatterSeries()
        self._serie_zeros.setMarkerShape(QScatterSeries.MarkerShapeCircle)
        self._serie_zeros.setMarkerSize(8.0)
        self._serie_zeros.setColor(QColor(30, 90, 200))
        self.chart_pz.addSeries(self._serie_zeros)
        self._serie_zeros.attachAxis(self.eixo_pz_x)
        self._serie_zeros.attachAxis(self.eixo_pz_y)
        self.view_pz = criar_view(self.chart_pz)
        layout.addWidget(self.view_pz)
        self.rotulo_polos = QLabel("Clique para calcular")
        self.rotulo_polos.setWordWrap(True)
        layout.addWidget(self.rotulo_polos)
        abas.addTab(pagina, "Polos e zeros")

    # ---------------------------------------------------------------- estado
    @property
    def pausado(self) -> bool:
        """Se o desenho deste painel está congelado."""
        return self._pausado

    @property
    def auto_scroll(self) -> bool:
        """Se o painel acompanha a amostra mais recente."""
        return self.check_auto.isChecked()

    def janela(self) -> int:
        """Janela de exibição atual, em amostras."""
        return self.spin_janela.value()

    def definir_faixa_inicial(self, minimo: float, maximo: float) -> None:
        """Define a faixa inicial (min/max do sensor) do eixo Y."""
        if minimo == maximo:
            minimo -= 1.0
            maximo += 1.0
        self._faixa_inicial = (float(minimo), float(maximo))
        self._faixa_atual = (float(minimo), float(maximo))

    def _ao_pausar(self, pausado: bool) -> None:
        """Atualiza o rótulo do botão e propaga o estado de pausa."""
        self._pausado = pausado
        self.botao_pausa.setText("Retomar" if pausado else "Pausar")
        self.pausa_alterada.emit(pausado)

    def definir_navegacao(self, habilitado: bool, maximo: int = 0, valor: int = 0) -> None:
        """Mostra/oculta e ajusta o slider de navegação em bases salvas."""
        self.slider_nav.blockSignals(True)
        self.slider_nav.setVisible(habilitado)
        if habilitado:
            self.slider_nav.setRange(0, max(0, int(maximo)))
            self.slider_nav.setValue(max(0, min(int(valor), int(maximo))))
        self.slider_nav.blockSignals(False)

    def marcar_desatualizado(self, desatualizado: bool) -> None:
        """Sinaliza que o resultado exibido não corresponde mais à cadeia."""
        self._desatualizado = desatualizado
        if desatualizado:
            self.rotulo_estado.setText("Resultado desatualizado — clique em atualizar/calcular.")
        elif self.rotulo_estado.text().startswith("Resultado desatualizado"):
            self.rotulo_estado.setText("")

    # --------------------------------------------------------------- desenho
    def _mostrar_grafico(self) -> None:
        """Troca a página atual do ``stack`` para o gráfico."""
        self.stack.setCurrentIndex(1)

    def mostrar_mensagem(self, texto: str) -> None:
        """Exibe uma mensagem central no lugar do gráfico."""
        self.rotulo_mensagem.setText(texto)
        self.stack.setCurrentIndex(0)
        if self.tipo is TipoGrafico.RESPOSTA_FREQ:
            self.rotulo_polos.setText(texto)

    def atualizar_tempo(
        self,
        x,
        y,
        titulo_x: str = "tempo (s)",
        titulo_y: str = "valor",
    ) -> None:
        """Desenha um sinal no domínio do tempo, expandindo o eixo Y se preciso."""
        if len(x) == 0:
            self.mostrar_mensagem("Sem dados suficientes ainda, aguarde")
            return
        self._mostrar_grafico()
        faixa = faixa_expandida(self._faixa_atual, self._faixa_inicial, y)
        self._faixa_atual = faixa
        preencher_serie(self.serie, x, y)
        ajustar_eixos(self.eixo_x, self.eixo_y, x, y, titulo_x, titulo_y, faixa)

    def atualizar_espectro(self, frequencias, magnitude_db) -> None:
        """Desenha o espectro unilateral em dB."""
        if len(frequencias) == 0:
            self.mostrar_mensagem("Sem dados suficientes ainda, aguarde")
            return
        self._mostrar_grafico()
        preencher_serie(self.serie, frequencias, magnitude_db)
        ajustar_eixos(
            self.eixo_x,
            self.eixo_y,
            frequencias,
            magnitude_db,
            "Hz",
            "magnitude (dB)",
        )

    def atualizar_impulso(self, valores, veredito: str = "") -> None:
        """Desenha ``h[n]`` e o veredito de estabilidade."""
        indices = range(len(valores))
        self._mostrar_grafico()
        preencher_serie(self.serie, indices, valores)
        ajustar_eixos(
            self.eixo_x,
            self.eixo_y,
            indices,
            valores,
            "índice da amostra",
            "amplitude",
        )
        self.rotulo_estado.setText(veredito)
        self._desatualizado = False

    def atualizar_resposta_freq(self, frequencias, magnitude_db) -> None:
        """Desenha a magnitude da resposta em frequência do filtro."""
        self._mostrar_grafico()
        preencher_serie(self.serie, frequencias, magnitude_db)
        ajustar_eixos(
            self.eixo_x,
            self.eixo_y,
            frequencias,
            magnitude_db,
            "Hz",
            "20·log10(|H|) (dB)",
        )

    def atualizar_polos_zeros(self, zeros, polos, estabilidade) -> None:
        """Desenha zeros, polos, círculo unitário e o texto de estabilidade."""
        for serie in self._series_pz_extras:
            self.chart_pz.removeSeries(serie)
            serie.deleteLater()
        self._series_pz_extras.clear()

        pontos_circulo = [
            QPointF(math.cos(2 * math.pi * i / 180), math.sin(2 * math.pi * i / 180))
            for i in range(181)
        ]
        self._serie_circulo.replace(pontos_circulo)
        self._serie_zeros.replace([QPointF(float(z.real), float(z.imag)) for z in zeros])

        magnitudes = [
            abs(complex(valor)) for valor in list(zeros) + list(polos)
        ] + [1.0]
        limite = max(1.05, max(magnitudes) * 1.15)
        self.eixo_pz_x.setRange(-limite, limite)
        self.eixo_pz_y.setRange(-limite, limite)

        tamanho = limite * 0.03
        for polo in polos:
            x = float(polo.real)
            y = float(polo.imag)
            cruz1 = QLineSeries()
            cruz1.append(QPointF(x - tamanho, y - tamanho))
            cruz1.append(QPointF(x + tamanho, y + tamanho))
            cruz2 = QLineSeries()
            cruz2.append(QPointF(x - tamanho, y + tamanho))
            cruz2.append(QPointF(x + tamanho, y - tamanho))
            for cruz in (cruz1, cruz2):
                cruz.setPen(QPen(QColor(200, 40, 40), 2))
                self.chart_pz.addSeries(cruz)
                cruz.attachAxis(self.eixo_pz_x)
                cruz.attachAxis(self.eixo_pz_y)
                self._series_pz_extras.append(cruz)

        self.rotulo_polos.setText(estabilidade.texto)
        self._mostrar_grafico()
        self._desatualizado = False
