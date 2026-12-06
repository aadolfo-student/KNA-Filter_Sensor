"""Barra de ferramentas principal."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QToolButton,
    QWidget,
)

from core.modelo import TipoGrafico


class BarraFerramentas(QFrame):
    """Barra superior: dados, filtros, sensor, toggles, rede e ações de análise.

    A barra não executa regras de negócio; apenas emite sinais que a janela
    principal conecta aos serviços.
    """

    dados_solicitado = Signal()
    filtros_solicitado = Signal()
    sensor_alterado = Signal(str)
    toggle_alterado = Signal(object, bool)
    conectar_solicitado = Signal()
    desconectar_solicitado = Signal()
    info_solicitado = Signal()
    novo_filtro_solicitado = Signal()
    impulso_solicitado = Signal()
    equacao_solicitado = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)

        self.botao_dados = QPushButton("Dados")
        self.botao_dados.setToolTip("Abrir, exportar, importar, criar ou excluir base")
        self.botao_dados.clicked.connect(self.dados_solicitado.emit)
        layout.addWidget(self.botao_dados)

        self.botao_filtros = QPushButton("Filtros")
        self.botao_filtros.setToolTip("Importar/exportar o conjunto de filtros")
        self.botao_filtros.clicked.connect(self.filtros_solicitado.emit)
        layout.addWidget(self.botao_filtros)

        self.combo_sensor = QComboBox()
        self.combo_sensor.setMinimumWidth(130)
        self.combo_sensor.setToolTip("Sensor ativo (todos os painéis seguem a escolha)")
        self.combo_sensor.currentTextChanged.connect(self._ao_trocar_sensor)
        layout.addWidget(self.combo_sensor)

        self.toggles: dict[TipoGrafico, QToolButton] = {}
        for tipo in TipoGrafico:
            botao = QToolButton()
            botao.setText(tipo.rotulo)
            botao.setCheckable(True)
            botao.setToolTip(self._descricao_toggle(tipo))
            botao.toggled.connect(
                lambda marcado, t=tipo: self.toggle_alterado.emit(t, marcado)
            )
            self.toggles[tipo] = botao
            layout.addWidget(botao)

        self.campo_ip = QLineEdit()
        self.campo_ip.setPlaceholderText("IP")
        self.campo_ip.setMaximumWidth(130)
        self.campo_ip.returnPressed.connect(self.conectar_solicitado.emit)
        layout.addWidget(self.campo_ip)

        self.campo_porta = QLineEdit()
        self.campo_porta.setPlaceholderText("porta")
        self.campo_porta.setMaximumWidth(70)
        self.campo_porta.returnPressed.connect(self.conectar_solicitado.emit)
        layout.addWidget(self.campo_porta)

        self.botao_conectar = QPushButton("Conectar")
        self.botao_conectar.setToolTip("Conectar à fonte TCP no IP/porta informados")
        self.botao_conectar.clicked.connect(self.conectar_solicitado.emit)
        layout.addWidget(self.botao_conectar)

        self.botao_desconectar = QPushButton("Desconectar")
        self.botao_desconectar.setToolTip("Encerrar a coleta e finalizar a base")
        self.botao_desconectar.clicked.connect(self.desconectar_solicitado.emit)
        self.botao_desconectar.setEnabled(False)
        layout.addWidget(self.botao_desconectar)

        self.botao_info = QPushButton("Info")
        self.botao_info.setToolTip("Informações do cabeçalho da base ativa")
        self.botao_info.clicked.connect(self.info_solicitado.emit)
        layout.addWidget(self.botao_info)

        self.botao_novo_filtro = QPushButton("+ Filtro")
        self.botao_novo_filtro.setToolTip("Adicionar um filtro ao sensor ativo")
        self.botao_novo_filtro.clicked.connect(self.novo_filtro_solicitado.emit)
        layout.addWidget(self.botao_novo_filtro)

        self.botao_impulso = QPushButton("R_i")
        self.botao_impulso.setToolTip("Calcular a resposta ao impulso da cadeia")
        self.botao_impulso.clicked.connect(self.impulso_solicitado.emit)
        layout.addWidget(self.botao_impulso)

        self.botao_equacao = QPushButton("E_d")
        self.botao_equacao.setToolTip("Calcular a equação de diferença da cadeia")
        self.botao_equacao.clicked.connect(self.equacao_solicitado.emit)
        layout.addWidget(self.botao_equacao)

        layout.addStretch(1)
        self.definir_sem_base()

    @staticmethod
    def _descricao_toggle(tipo: TipoGrafico) -> str:
        """Tooltip explicativo de cada toggle de gráfico."""
        return {
            TipoGrafico.T_E: "Sinal de entrada no tempo",
            TipoGrafico.Z_E: "Espectro do sinal de entrada",
            TipoGrafico.T_S: "Sinal filtrado no tempo",
            TipoGrafico.Z_S: "Espectro do sinal filtrado",
            TipoGrafico.IMPULSO: "Resposta ao impulso da cadeia",
            TipoGrafico.RESPOSTA_FREQ: "Resposta em frequência e polos/zeros",
        }[tipo]

    def _ao_trocar_sensor(self, nome: str) -> None:
        """Emite ``sensor_alterado`` apenas para um sensor real."""
        if nome and nome not in {"—", ""}:
            self.sensor_alterado.emit(nome)

    def sensor_atual(self) -> str | None:
        """Nome do sensor selecionado no dropdown, ou ``None``."""
        texto = self.combo_sensor.currentText()
        if texto in {"", "—"}:
            return None
        return texto

    def ip(self) -> str:
        """Texto atual do campo de IP (sem validação)."""
        return self.campo_ip.text()

    def porta(self) -> str:
        """Texto atual do campo de porta (sem validação)."""
        return self.campo_porta.text()

    def definir_ip_porta(self, ip: str, porta: str) -> None:
        """Preenche os campos de IP e porta programaticamente."""
        self.campo_ip.setText(ip)
        self.campo_porta.setText(porta)

    def definir_conectado(self, conectado: bool) -> None:
        """Habilita/desabilita IP, porta e os botões de conectar/desconectar."""
        self.campo_ip.setEnabled(not conectado)
        self.campo_porta.setEnabled(not conectado)
        self.botao_conectar.setEnabled(not conectado)
        self.botao_desconectar.setEnabled(conectado)

    def definir_sem_base(self) -> None:
        """Coloca a barra no estado "nenhuma base" (análise desabilitada)."""
        self.combo_sensor.blockSignals(True)
        self.combo_sensor.clear()
        self.combo_sensor.addItem("—")
        self.combo_sensor.blockSignals(False)
        self.combo_sensor.setEnabled(False)
        for botao in self.toggles.values():
            botao.blockSignals(True)
            botao.setChecked(False)
            botao.setEnabled(False)
            botao.blockSignals(False)
        self.botao_info.setEnabled(False)
        self.botao_novo_filtro.setEnabled(False)
        self.botao_impulso.setEnabled(False)
        self.botao_equacao.setEnabled(False)
        self.botao_filtros.setEnabled(False)
        self.definir_conectado(False)

    def definir_sensores(self, sensores: list[str], selecionado: str | None = None) -> None:
        """Preenche o dropdown de sensores e habilita as ações de análise."""
        self.combo_sensor.blockSignals(True)
        self.combo_sensor.clear()
        if sensores:
            self.combo_sensor.addItems(sensores)
            indice = 0
            if selecionado in sensores:
                indice = sensores.index(selecionado)
            self.combo_sensor.setCurrentIndex(indice)
        else:
            self.combo_sensor.addItem("—")
        self.combo_sensor.blockSignals(False)
        habilitado = bool(sensores)
        self.combo_sensor.setEnabled(habilitado)
        for botao in self.toggles.values():
            botao.setEnabled(habilitado)
        self.botao_info.setEnabled(habilitado)
        self.botao_novo_filtro.setEnabled(habilitado)
        self.botao_impulso.setEnabled(habilitado)
        self.botao_equacao.setEnabled(habilitado)
        self.botao_filtros.setEnabled(habilitado)

    def definir_toggle(self, tipo: TipoGrafico, marcado: bool) -> None:
        """Marca/desmarca um toggle sem emitir ``toggle_alterado``."""
        botao = self.toggles[tipo]
        botao.blockSignals(True)
        botao.setChecked(marcado)
        botao.blockSignals(False)

    def definir_coleta_ativa(self, ativa: bool) -> None:
        """Trava os campos de conexão enquanto a coleta está ativa."""
        self.botao_desconectar.setEnabled(ativa)
        self.campo_ip.setEnabled(not ativa)
        self.campo_porta.setEnabled(not ativa)
        self.botao_conectar.setEnabled(not ativa)

    def habilitar_analise(self, habilitado: bool) -> None:
        """Habilita/desabilita em bloco os controles que exigem base ativa."""
        self.botao_novo_filtro.setEnabled(habilitado)
        self.botao_impulso.setEnabled(habilitado)
        self.botao_equacao.setEnabled(habilitado)
        self.botao_filtros.setEnabled(habilitado)
        self.botao_info.setEnabled(habilitado)
        self.combo_sensor.setEnabled(habilitado)
        for botao in self.toggles.values():
            botao.setEnabled(habilitado)
