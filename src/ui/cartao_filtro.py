"""Cartão de configuração de uma camada de filtro."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.erros import ErroFiltro
from core.filtros.catalogo import (
    ALGORITMOS,
    alfa_ema,
    duracao_janela,
    obter_meta,
    validar_camada,
)
from core.filtros.projeto import coeficientes_finitos, projetar
from core.modelo import CamadaFiltro, TipoFiltro


class _CabecalhoArrasto(QFrame):
    """Cabeçalho do cartão que inicia o arrasto para reordenação."""

    def __init__(self, cartao: "CartaoFiltro") -> None:
        super().__init__()
        self._cartao = cartao
        self._origem = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("Arraste para reordenar as camadas")

    def mousePressEvent(self, evento) -> None:
        if evento.button() == Qt.MouseButton.LeftButton:
            self._origem = evento.position().toPoint()
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento) -> None:
        if self._origem is None:
            return
        if (evento.position().toPoint() - self._origem).manhattanLength() < 8:
            return
        dados = QMimeData()
        dados.setText(str(self._cartao.indice))
        arrasto = QDrag(self)
        arrasto.setMimeData(dados)
        arrasto.exec(Qt.DropAction.MoveAction)
        self._origem = None


class CartaoFiltro(QFrame):
    """Cartão de configuração de uma camada de filtro.

    Editar os campos atualiza ``camada`` imediatamente, revalida os parâmetros
    e reprojeta os coeficientes. Se houver erro, o cartão fica vermelho e o
    processamento continua usando a última configuração válida.
    """

    alterado = Signal()
    removido = Signal(object)

    def __init__(
        self, camada: CamadaFiltro, fs: float, indice: int = 0, parent=None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("cartao")
        self.camada = camada
        self.fs = float(fs)
        self.indice = indice
        self._montando = True
        self._valido = True
        self._mensagem = ""
        self._ultima_valida = camada.copiar()
        self.setStyleSheet(
            "QFrame#cartao { border: 1px solid #b0b0b0; border-radius: 4px; }"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        cabecalho = _CabecalhoArrasto(self)
        linha = QHBoxLayout(cabecalho)
        linha.setContentsMargins(0, 0, 0, 0)
        titulo = QLabel(obter_meta(camada.algoritmo).rotulo)
        titulo.setStyleSheet("font-weight: bold;")
        linha.addWidget(titulo)
        linha.addStretch(1)
        botao_remover = QPushButton("✕")
        botao_remover.setFixedWidth(26)
        botao_remover.setStyleSheet("color: white; background-color: #c62828;")
        botao_remover.setToolTip("Remover esta camada")
        botao_remover.clicked.connect(lambda: self.removido.emit(self))
        linha.addWidget(botao_remover)
        layout.addWidget(cabecalho)

        formulario = QFormLayout()
        formulario.setContentsMargins(0, 0, 0, 0)
        formulario.setSpacing(3)
        layout.addLayout(formulario)
        self._formulario = formulario

        meta = obter_meta(camada.algoritmo)
        self.combo_tipo = QComboBox()
        if meta.tem_tipo:
            for tipo in (
                TipoFiltro.PASSA_BAIXA,
                TipoFiltro.PASSA_ALTA,
                TipoFiltro.PASSA_FAIXA,
                TipoFiltro.REJEITA_FAIXA,
            ):
                self.combo_tipo.addItem(tipo.rotulo, tipo.value)
        else:
            self.combo_tipo.addItem("—", None)
            self.combo_tipo.setEnabled(False)
        formulario.addRow("Tipo", self.combo_tipo)

        self.spin_ordem = QSpinBox()
        self.spin_ordem.setRange(1, 12)
        formulario.addRow("Ordem", self.spin_ordem)

        self.spin_ripple = QDoubleSpinBox()
        self.spin_ripple.setRange(0.01, 10.0)
        self.spin_ripple.setDecimals(3)
        self.spin_ripple.setSuffix(" dB")
        formulario.addRow("Ripple", self.spin_ripple)

        self.spin_atenuacao = QDoubleSpinBox()
        self.spin_atenuacao.setRange(0.01, 200.0)
        self.spin_atenuacao.setDecimals(3)
        self.spin_atenuacao.setSuffix(" dB")
        formulario.addRow("Atenuação", self.spin_atenuacao)

        self.spin_f_baixa = self._spin_frequencia()
        formulario.addRow("Freq. baixa", self.spin_f_baixa)

        self.spin_f_alta = self._spin_frequencia()
        formulario.addRow("Freq. alta", self.spin_f_alta)

        self.spin_janela = QSpinBox()
        if camada.algoritmo == "mediana":
            self.spin_janela.setRange(3, 100_001)
            self.spin_janela.setSingleStep(2)
        else:
            self.spin_janela.setRange(1, 100_000)
        formulario.addRow("Janela", self.spin_janela)

        self.spin_f_corte = self._spin_frequencia()
        formulario.addRow("Freq. corte", self.spin_f_corte)

        self.rotulo_alfa = QLabel("")
        formulario.addRow("Alfa", self.rotulo_alfa)

        self.rotulo_duracao = QLabel("")
        formulario.addRow("Duração", self.rotulo_duracao)

        self.rotulo_erro = QLabel("")
        self.rotulo_erro.setStyleSheet("color: #b71c1c;")
        self.rotulo_erro.setWordWrap(True)
        layout.addWidget(self.rotulo_erro)

        self._preencher(camada)
        self._montando = False
        for widget in (
            self.combo_tipo,
            self.spin_ordem,
            self.spin_ripple,
            self.spin_atenuacao,
            self.spin_f_baixa,
            self.spin_f_alta,
            self.spin_janela,
            self.spin_f_corte,
        ):
            sinal = getattr(widget, "valueChanged", None) or getattr(
                widget, "currentIndexChanged", None
            )
            if sinal is not None:
                sinal.connect(self._ao_editar)
        self._atualizar_campos()
        self._ao_editar(emitir=False)

    def _spin_frequencia(self) -> QDoubleSpinBox:
        """Cria um campo de frequência em Hz com 6 casas decimais."""
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 1e9)
        spin.setDecimals(6)
        spin.setSuffix(" Hz")
        return spin

    def _preencher(self, camada: CamadaFiltro) -> None:
        """Carrega os valores da camada nos widgets, sem emitir sinais."""
        parametros = camada.parametros or {}
        indice_tipo = self.combo_tipo.findData(
            camada.tipo.value if camada.tipo is not None else None
        )
        if indice_tipo >= 0:
            self.combo_tipo.setCurrentIndex(indice_tipo)
        self.spin_ordem.setValue(int(parametros.get("ordem") or 4))
        self.spin_ripple.setValue(float(parametros.get("ripple_db") or 1.0))
        self.spin_atenuacao.setValue(float(parametros.get("atenuacao_db") or 40.0))
        self.spin_f_baixa.setValue(float(parametros.get("f_baixa_hz") or 0.0))
        self.spin_f_alta.setValue(float(parametros.get("f_alta_hz") or 0.0))
        self.spin_janela.setValue(int(parametros.get("janela") or 5))
        self.spin_f_corte.setValue(float(parametros.get("f_corte_hz") or 0.0))

    def _mostrar_campo(self, widget: QWidget, visivel: bool) -> None:
        """Mostra/oculta o campo e seu rótulo no formulário."""
        widget.setVisible(visivel)
        rotulo = self._formulario.labelForField(widget)
        if rotulo is not None:
            rotulo.setVisible(visivel)

    def _atualizar_campos(self) -> None:
        """Ajusta visibilidade/habilitação dos campos ao algoritmo e ao tipo."""
        meta = obter_meta(self.camada.algoritmo)
        tipo = self.camada.tipo
        self._mostrar_campo(self.combo_tipo, True)
        self.combo_tipo.setEnabled(meta.tem_tipo)
        self._mostrar_campo(self.spin_ordem, meta.tem_ordem)
        self._mostrar_campo(self.spin_ripple, meta.tem_ripple)
        self._mostrar_campo(self.spin_atenuacao, meta.tem_atenuacao)
        self._mostrar_campo(self.spin_janela, meta.tem_janela)
        self._mostrar_campo(self.spin_f_corte, self.camada.algoritmo == "ema")
        self._mostrar_campo(self.rotulo_alfa, self.camada.algoritmo == "ema")

        usa_baixa = tipo in {
            TipoFiltro.PASSA_BAIXA,
            TipoFiltro.PASSA_FAIXA,
            TipoFiltro.REJEITA_FAIXA,
        }
        usa_alta = tipo in {
            TipoFiltro.PASSA_ALTA,
            TipoFiltro.PASSA_FAIXA,
            TipoFiltro.REJEITA_FAIXA,
        }
        self._mostrar_campo(self.spin_f_baixa, meta.tem_tipo)
        self._mostrar_campo(self.spin_f_alta, meta.tem_tipo)
        self.spin_f_baixa.setEnabled(meta.tem_tipo and usa_baixa)
        self.spin_f_alta.setEnabled(meta.tem_tipo and usa_alta)
        self._mostrar_campo(
            self.rotulo_duracao, meta.tem_janela and self.fs > 0
        )
        if meta.tem_janela and self.fs > 0:
            self.rotulo_duracao.setText(
                f"{duracao_janela(self.spin_janela.value(), self.fs):.6g} s"
            )
        if self.camada.algoritmo == "ema" and self.fs > 0:
            alfa = alfa_ema(self.spin_f_corte.value() or 1e-12, self.fs)
            self.rotulo_alfa.setText(f"{alfa:.6f}")

    def _ler_camada(self) -> None:
        """Copia os valores dos widgets para ``camada.tipo`` e ``parametros``."""
        meta = obter_meta(self.camada.algoritmo)
        if meta.tem_tipo:
            valor = self.combo_tipo.currentData()
            self.camada.tipo = TipoFiltro(valor) if valor else None
        else:
            self.camada.tipo = None
        tipo = self.camada.tipo
        usa_baixa = meta.tem_tipo and tipo in {
            TipoFiltro.PASSA_BAIXA,
            TipoFiltro.PASSA_FAIXA,
            TipoFiltro.REJEITA_FAIXA,
        }
        usa_alta = meta.tem_tipo and tipo in {
            TipoFiltro.PASSA_ALTA,
            TipoFiltro.PASSA_FAIXA,
            TipoFiltro.REJEITA_FAIXA,
        }
        self.camada.parametros = {
            "ordem": self.spin_ordem.value() if meta.tem_ordem else None,
            "ripple_db": self.spin_ripple.value() if meta.tem_ripple else None,
            "atenuacao_db": self.spin_atenuacao.value() if meta.tem_atenuacao else None,
            "f_baixa_hz": self.spin_f_baixa.value() if usa_baixa else None,
            "f_alta_hz": self.spin_f_alta.value() if usa_alta else None,
            "janela": self.spin_janela.value() if meta.tem_janela else None,
            "f_corte_hz": self.spin_f_corte.value()
            if self.camada.algoritmo == "ema"
            else None,
        }

    def _ao_editar(self, *args, emitir: bool = True) -> None:
        """Valida a camada, projeta coeficientes e atualiza o estado do cartão."""
        if self._montando:
            return
        self._ler_camada()
        self._atualizar_campos()
        erros = validar_camada(self.camada, self.fs)
        coeficientes_preservados = (
            not emitir
            and isinstance(self.camada.coeficientes, dict)
            and coeficientes_finitos(self.camada.coeficientes)
        )
        if not erros and not coeficientes_preservados:
            try:
                self.camada.coeficientes = projetar(self.camada, self.fs)
            except ErroFiltro as exc:
                erros = [str(exc)]
        self._valido = not erros
        self._mensagem = " ".join(erros)
        if self._valido:
            self._ultima_valida = self.camada.copiar()
            self.setStyleSheet(
                "QFrame#cartao { border: 1px solid #b0b0b0; border-radius: 4px; }"
            )
            self.rotulo_erro.setText("")
        else:
            self.setStyleSheet(
                "QFrame#cartao { border: 2px solid #c62828; "
                "border-radius: 4px; background-color: #ffecec; }"
            )
            self.rotulo_erro.setText(self._mensagem)
        if emitir:
            self.alterado.emit()

    @property
    def valido(self) -> bool:
        """Indica se a configuração atual passou em todas as validações."""
        return self._valido

    @property
    def mensagem(self) -> str:
        """Mensagem de erro exibida quando o cartão está inválido."""
        return self._mensagem

    def camada_para_processamento(self) -> CamadaFiltro:
        """Camada a usar no processamento: a atual se válida, senão a última válida."""
        if self._valido:
            return self.camada
        return self._ultima_valida

    def definir_indice(self, indice: int) -> None:
        """Atualiza a posição do cartão na cadeia (usada pelo drag and drop)."""
        self.indice = indice
