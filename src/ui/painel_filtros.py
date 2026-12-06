"""Painel de filtros: cartões empilhados, reordenação e rodapé de import/export."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.modelo import CadeiaFiltros, CamadaFiltro
from ui.cartao_filtro import CartaoFiltro


class _ContainerCartoes(QWidget):
    """Área que aceita o arrasto de cartões para reordenar a cadeia."""

    def __init__(self, painel: "PainelFiltros") -> None:
        super().__init__()
        self._painel = painel
        self.setAcceptDrops(True)

    def dragEnterEvent(self, evento) -> None:
        if evento.mimeData().hasText():
            evento.acceptProposedAction()

    def dragMoveEvent(self, evento) -> None:
        if evento.mimeData().hasText():
            evento.acceptProposedAction()

    def dropEvent(self, evento) -> None:
        try:
            origem = int(evento.mimeData().text())
        except (TypeError, ValueError):
            evento.ignore()
            return
        self._painel.receber_solta(origem, evento.position().y())
        evento.acceptProposedAction()


class PainelFiltros(QFrame):
    """Painel lateral com os cartões da cadeia do sensor ativo.

    A ordem dos cartões, de cima para baixo, é a ordem de processamento. O
    painel emite ``cadeia_mudou`` sempre que a cadeia é editada, reordenada
    ou tem uma camada adicionada/removida.
    """

    cadeia_mudou = Signal()
    importar_solicitado = Signal()
    exportar_solicitado = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(280)
        self.setMaximumWidth(430)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self._sensor: str | None = None
        self._cadeia: CadeiaFiltros | None = None
        self._fs: float = 0.0
        self._cartoes: list[CartaoFiltro] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        self.rotulo_sensor = QLabel("Painel de filtros")
        self.rotulo_sensor.setStyleSheet("font-weight: bold; font-size: 13px;")
        self.rotulo_sensor.setWordWrap(True)
        layout.addWidget(self.rotulo_sensor)

        self.rotulo_vazio = QLabel("Abra uma base ou conecte uma fonte")
        self.rotulo_vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rotulo_vazio.setWordWrap(True)
        layout.addWidget(self.rotulo_vazio)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = _ContainerCartoes(self)
        self.layout_cartoes = QVBoxLayout(self.container)
        self.layout_cartoes.setContentsMargins(0, 0, 0, 0)
        self.layout_cartoes.setSpacing(6)
        self.layout_cartoes.addStretch(1)
        self.scroll.setWidget(self.container)
        layout.addWidget(self.scroll, 1)

        rodape = QHBoxLayout()
        self.botao_importar = QPushButton("Importar filtros")
        self.botao_importar.setToolTip("Importar um conjunto de filtros de um JSON")
        self.botao_importar.clicked.connect(self.importar_solicitado.emit)
        self.botao_exportar = QPushButton("Exportar filtros")
        self.botao_exportar.setToolTip("Exportar os filtros de todos os sensores")
        self.botao_exportar.clicked.connect(self.exportar_solicitado.emit)
        rodape.addWidget(self.botao_importar)
        rodape.addWidget(self.botao_exportar)
        layout.addLayout(rodape)

        self.scroll.setVisible(False)
        self.botao_importar.setEnabled(False)
        self.botao_exportar.setEnabled(False)

    # ------------------------------------------------------------------ estado
    @property
    def sensor(self) -> str | None:
        """Nome do sensor cuja cadeia está sendo exibida."""
        return self._sensor

    def definir_sensor(self, sensor: str | None) -> None:
        """Troca o sensor exibido no cabeçalho do painel."""
        self._sensor = sensor
        self.rotulo_sensor.setText(
            f"Filtros — {sensor}" if sensor else "Painel de filtros"
        )
        ativo = sensor is not None
        self.scroll.setVisible(ativo)
        self.rotulo_vazio.setVisible(not ativo)
        self.botao_importar.setEnabled(ativo)
        self.botao_exportar.setEnabled(ativo)

    def definir_cadeia(self, cadeia: CadeiaFiltros | None, fs: float) -> None:
        """Recria os cartões a partir de uma cadeia e da taxa de amostragem."""
        self._fs = float(fs or 0.0)
        self._cadeia = cadeia
        self._limpar_cartoes()
        if cadeia is not None:
            for camada in cadeia.camadas:
                self._criar_cartao(camada)
        self._atualizar_indices()

    def _limpar_cartoes(self) -> None:
        """Remove e destrói todos os cartões atuais."""
        for cartao in self._cartoes:
            self.layout_cartoes.removeWidget(cartao)
            cartao.setParent(None)
            cartao.deleteLater()
        self._cartoes.clear()

    def _criar_cartao(self, camada: CamadaFiltro) -> None:
        """Instancia e conecta um cartão para a camada."""
        cartao = CartaoFiltro(camada, self._fs, len(self._cartoes), self.container)
        cartao.alterado.connect(self.cadeia_mudou.emit)
        cartao.removido.connect(self._ao_remover)
        self.layout_cartoes.insertWidget(len(self._cartoes), cartao)
        self._cartoes.append(cartao)

    def _atualizar_indices(self) -> None:
        """Atualiza o índice usado pelo arrasto de cada cartão."""
        for indice, cartao in enumerate(self._cartoes):
            cartao.definir_indice(indice)

    def adicionar_camada(self, camada: CamadaFiltro) -> None:
        """Acrescenta uma camada ao fim da cadeia e cria seu cartão."""
        if self._cadeia is None:
            return
        self._cadeia.camadas.append(camada)
        self._criar_cartao(camada)
        self._atualizar_indices()
        self.cadeia_mudou.emit()

    def _ao_remover(self, cartao: CartaoFiltro) -> None:
        """Remove o cartão e a camada correspondente da cadeia."""
        if cartao not in self._cartoes:
            return
        indice = self._cartoes.index(cartao)
        self._cartoes.pop(indice)
        self.layout_cartoes.removeWidget(cartao)
        cartao.setParent(None)
        cartao.deleteLater()
        if self._cadeia is not None and indice < len(self._cadeia.camadas):
            del self._cadeia.camadas[indice]
        self._atualizar_indices()
        self.cadeia_mudou.emit()

    def receber_solta(self, origem: int, y: float) -> None:
        """Converte a posição do mouse no drop em um índice de destino."""
        if origem < 0 or origem >= len(self._cartoes):
            return
        destino = len(self._cartoes)
        for indice, cartao in enumerate(self._cartoes):
            meio = cartao.y() + cartao.height() / 2.0
            if y < meio:
                destino = indice
                break
        if origem < destino:
            destino -= 1
        self.reordenar(origem, destino)

    def reordenar(self, origem: int, destino: int) -> None:
        """Move o cartão e a camada entre posições, emitindo ``cadeia_mudou``."""
        if origem == destino or not (0 <= origem < len(self._cartoes)):
            return
        destino = max(0, min(destino, len(self._cartoes) - 1))
        cartao = self._cartoes.pop(origem)
        self._cartoes.insert(destino, cartao)
        if self._cadeia is not None:
            camada = self._cadeia.camadas.pop(origem)
            self._cadeia.camadas.insert(destino, camada)
        layout = self.layout_cartoes
        for cartao_atual in self._cartoes:
            layout.removeWidget(cartao_atual)
        for indice, cartao_atual in enumerate(self._cartoes):
            layout.insertWidget(indice, cartao_atual)
        self._atualizar_indices()
        self.cadeia_mudou.emit()

    def camadas_para_processamento(self) -> list[CamadaFiltro]:
        """Camadas efetivamente usadas no processamento.

        Cartões inválidos contribuem com a última configuração válida.
        """
        return [cartao.camada_para_processamento() for cartao in self._cartoes]

    def tem_erros(self) -> bool:
        """Indica se algum cartão está em estado inválido (vermelho)."""
        return any(not cartao.valido for cartao in self._cartoes)

    def mensagens_erro(self) -> list[str]:
        """Mensagens dos cartões inválidos, na ordem da cadeia."""
        return [cartao.mensagem for cartao in self._cartoes if not cartao.valido]
