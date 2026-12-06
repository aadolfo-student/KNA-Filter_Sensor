"""Janela principal do KNA Filter Sensor."""

from __future__ import annotations

import logging
from collections import deque
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThreadPool, QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSplitter,
    QWidget,
)

from core.erros import ErroFiltro, ErroKna
from core.filtros.cadeia import (
    avaliar_estabilidade,
    carregar_conjunto_filtros,
    equacao_diferenca,
    estabilidade_cadeia,
    polos_cadeia,
    salvar_conjunto_filtros,
)
from core.filtros.catalogo import criar_camada
from core.modelo import (
    Base,
    CadeiaFiltros,
    EstadoColeta,
    TipoGrafico,
)
from core.persistencia.exportacao import exportar_base
from core.persistencia.registro import InfoBase
from core.filtros.streaming import ProcessadorCadeia, processar_com_aquecimento
from core.filtros.projeto import garantir_coeficientes
from infra import caminhos
from infra.constantes import (
    ATUALIZACAO_GRAFICOS_MS,
    ATUALIZACAO_LENTA_MS,
    FFT_MIN_AMOSTRAS,
    JANELA_EXIBICAO_MAX,
    JANELA_EXIBICAO_PADRAO,
    LIMITE_DECIMACAO,
    MAX_PAINEIS,
    WARMUP_FILTRO_AMOSTRAS,
)
from servicos.sessao import SessaoColeta
from servicos.tarefas import (
    SinaisTarefa,
    Tarefa,
    calcular_espectro,
    decimar,
    tarefa_impulso,
    tarefa_resposta_frequencia,
)
from ui.barra_ferramentas import BarraFerramentas
from ui.dialogos.abrir import AbrirBaseDialog
from ui.dialogos.dados import DadosDialog
from ui.dialogos.equacao import EquacaoDialog
from ui.dialogos.erros import confirmar, mostrar_aviso, mostrar_erro
from ui.dialogos.exclusao import confirmar_exclusao
from ui.dialogos.importacao import MapeamentoFiltrosDialog
from ui.dialogos.info import InfoCabecalhoDialog
from ui.dialogos.nome import pedir_nome_base
from ui.dialogos.novo_filtro import NovoFiltroDialog
from ui.dialogos.progresso import DialogoProgresso
from ui.dialogos.unidades import UnidadesDialog
from ui.grade_paineis import GradePaineis
from ui.painel_filtros import PainelFiltros
from ui.painel_grafico import PainelGrafico

log = logging.getLogger(__name__)


class JanelaPrincipal(QMainWindow):
    """Janela principal: conecta a barra, a grade de gráficos e os filtros.

    A janela orquestra serviços e widgets. O estado pesado (coleta, banco,
    processamento incremental) fica em :class:`SessaoColeta` e nos
    processadores por sensor; aqui apenas se agenda o desenho e se reagem
    aos sinais.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KNA Filter Sensor")
        self.resize(1280, 760)

        self.sessao = SessaoColeta(self)
        self.sessao.limpar_na_inicializacao()

        self._sensor_ativo: str | None = None
        self._processado = 0
        self._saidas: dict[str, deque[np.ndarray]] = {}
        self._processadores: dict[str, ProcessadorCadeia] = {}
        self._tarefas: list[Tarefa] = []
        self._unidades_pendentes: dict[str, str] | None = None
        self._posicao_nav = 0
        self._forcar_desenho = False
        self._contador_tick = 0
        self._aviso_90_mostrado = False
        self._resultados_freq: dict[str, object] = {}

        self.barra = BarraFerramentas()
        self.grade = GradePaineis()
        self.painel_filtros = PainelFiltros()

        self._montar_layout()
        self._conectar_sinais()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(ATUALIZACAO_GRAFICOS_MS)
        self._atualizar_status()

    # --------------------------------------------------------------- layout
    def _montar_layout(self) -> None:
        """Monta barra, divisor grade/filtros, barra de status e atalhos."""
        central = QWidget()
        from PySide6.QtWidgets import QVBoxLayout

        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.barra)

        divisor = QSplitter(Qt.Orientation.Horizontal)
        divisor.addWidget(self.grade)
        divisor.addWidget(self.painel_filtros)
        divisor.setStretchFactor(0, 1)
        divisor.setStretchFactor(1, 0)
        divisor.setSizes([960, 320])
        layout.addWidget(divisor, 1)
        self.setCentralWidget(central)

        self.status_estado = QLabel("Desconectado")
        self.status_sensor = QLabel("Sensor: —")
        self.status_fs = QLabel("fs: —")
        self.status_amostras = QLabel("Amostras: 0")
        self.status_tamanho = QLabel("Base: 0 B")

        barra_status = self.statusBar()
        barra_status.addWidget(self.status_estado)
        barra_status.addWidget(self.status_sensor)
        barra_status.addWidget(self.status_fs)
        barra_status.addWidget(self.status_amostras)
        barra_status.addPermanentWidget(self.status_tamanho)

        atalho_abrir = QShortcut(QKeySequence(QKeySequence.StandardKey.Open), self)
        atalho_abrir.activated.connect(self._abrir_base)
        atalho_exportar = QShortcut(QKeySequence("Ctrl+E"), self)
        atalho_exportar.activated.connect(self._exportar_base)
        atalho_importar = QShortcut(QKeySequence("Ctrl+I"), self)
        atalho_importar.activated.connect(self._importar_base)
        atalho_pausa = QShortcut(QKeySequence("Space"), self)
        atalho_pausa.activated.connect(self._pausar_foco)
        self._atalhos = [atalho_abrir, atalho_exportar, atalho_importar, atalho_pausa]

    def _conectar_sinais(self) -> None:
        """Interliga sinais da barra, da grade, do painel e da sessão."""
        b = self.barra
        b.dados_solicitado.connect(self._abrir_popup_dados)
        b.filtros_solicitado.connect(self._abrir_popup_filtros)
        b.sensor_alterado.connect(self._definir_sensor_ativo)
        b.toggle_alterado.connect(self._ao_toggle)
        b.conectar_solicitado.connect(self._conectar)
        b.desconectar_solicitado.connect(self._desconectar)
        b.info_solicitado.connect(self._mostrar_info)
        b.novo_filtro_solicitado.connect(self._novo_filtro)
        b.impulso_solicitado.connect(self._solicitar_impulso)
        b.equacao_solicitado.connect(self._mostrar_equacao)

        self.grade.tipo_removido.connect(lambda tipo: b.definir_toggle(tipo, False))
        self.grade.tipo_substituido.connect(self._ao_tipo_substituido)
        self.painel_filtros.cadeia_mudou.connect(self._ao_cadeia_mudou)
        self.painel_filtros.importar_solicitado.connect(self._importar_filtros)
        self.painel_filtros.exportar_solicitado.connect(self._exportar_filtros)

        s = self.sessao
        s.estado_alterado.connect(self._ao_estado)
        s.base_alterada.connect(self._ao_base_alterada)
        s.erro.connect(self._ao_erro)
        s.aviso.connect(self._ao_aviso)
        s.aviso_tamanho.connect(self._ao_aviso_tamanho)
        s.decisao_solicitada.connect(self._ao_decisao_solicitada)
        s.cabecalho_fonte_recebido.connect(self._ao_cabecalho_fonte)
        s.coleta_finalizada.connect(self._ao_coleta_finalizada)

    # -------------------------------------------------------------- utilidades
    @staticmethod
    def _formatar_tamanho(bytes_: int) -> str:
        """Formata bytes em B/KiB/MiB/GiB para a barra de status."""
        if bytes_ < 1024:
            return f"{bytes_} B"
        if bytes_ < 1024**2:
            return f"{bytes_ / 1024:.1f} KiB"
        if bytes_ < 1024**3:
            return f"{bytes_ / 1024**2:.1f} MiB"
        return f"{bytes_ / 1024**3:.2f} GiB"

    @property
    def base(self) -> Base | None:
        """Base ativa, delegada à sessão."""
        return self.sessao.base

    @property
    def fs(self) -> float:
        """Taxa de amostragem da base ativa (0 se não houver base)."""
        base = self.base
        return base.cabecalho.taxa_amostragem_hz if base is not None else 0.0

    def _sensor(self):
        """Metadados do sensor ativo, ou ``None``."""
        base = self.base
        if base is None or self._sensor_ativo is None:
            return None
        return base.cabecalho.sensores_por_nome().get(self._sensor_ativo)

    def _cadeia_ativa(self) -> CadeiaFiltros | None:
        """Cadeia do sensor ativo, ou ``None``."""
        if self._sensor_ativo is None:
            return None
        return self.sessao.cadeia(self._sensor_ativo)

    def _erro(self, mensagem: str) -> None:
        """Exibe um erro padrão com o caminho do log."""
        mostrar_erro(self, mensagem, caminhos.caminho_log())

    def _executar(self, funcao, *args, ao_concluir, ao_falhar=None) -> None:
        """Executa uma função no pool e conecta os callbacks de resultado."""
        from servicos.tarefas import executar as _executar_tarefa

        tarefa, sinais = _executar_tarefa(funcao, *args)
        self._tarefas.append(tarefa)
        sinais.concluida.connect(ao_concluir)
        if ao_falhar is None:
            sinais.falhou.connect(self._erro)
        else:
            sinais.falhou.connect(ao_falhar)

    # ------------------------------------------------------------- base/sensor
    def _ao_estado(self, estado: EstadoColeta) -> None:
        """Atualiza a barra e o status quando o estado de coleta muda."""
        conectado = estado is not EstadoColeta.DESCONECTADO
        self.barra.definir_conectado(conectado)
        self._atualizar_status()

    def _ao_base_alterada(self, base: Base | None) -> None:
        """Reinicia buffers/processadores e atualiza a UI para a nova base."""
        self._aviso_90_mostrado = False
        self._processado = 0
        self._saidas.clear()
        self._processadores.clear()
        self._resultados_freq.clear()
        self._posicao_nav = 0

        if base is None:
            self._sensor_ativo = None
            self.grade.limpar()
            self.barra.definir_sem_base()
            self.painel_filtros.definir_sensor(None)
            self.painel_filtros.definir_cadeia(None, 0.0)
            self._atualizar_status()
            return

        nomes = [sensor.nome for sensor in base.cabecalho.sensores]
        atual = self._sensor_ativo if self._sensor_ativo in nomes else nomes[0]
        self._sensor_ativo = atual
        self.barra.definir_sensores(nomes, atual)
        for nome in nomes:
            self._saidas[nome] = deque()
            self._reconstruir_processador(nome)

        if self.sessao.leitor is not None:
            total = self.sessao.leitor.contar()
            self._posicao_nav = max(0, total - JANELA_EXIBICAO_PADRAO)
        self._definir_sensor_ativo(atual)
        self._reconstruir_processador(atual)

        if self.grade.quantidade == 0:
            self.barra.definir_toggle(TipoGrafico.T_E, True)
            self._ao_toggle(TipoGrafico.T_E, True)
        self._forcar_desenho = True
        self._atualizar_navegacao()
        self._atualizar_status()

    def _definir_sensor_ativo(self, nome: str) -> None:
        """Troca o sensor ativo e recarrega a cadeia exibida no painel de filtros."""
        if not nome:
            return
        self._sensor_ativo = nome
        sensor = self._sensor()
        base = self.base
        if base is None or sensor is None:
            return
        cadeia = self.sessao.cadeia(nome)
        self.painel_filtros.definir_sensor(nome)
        self.painel_filtros.definir_cadeia(cadeia, base.cabecalho.taxa_amostragem_hz)
        for painel in self.grade.paineis():
            painel.definir_faixa_inicial(sensor.minimo, sensor.maximo)
            if painel.tipo in {TipoGrafico.Z_E, TipoGrafico.Z_S}:
                painel.mostrar_mensagem("Clique para calcular")
            if painel.tipo in {TipoGrafico.IMPULSO, TipoGrafico.RESPOSTA_FREQ}:
                painel.mostrar_mensagem("Clique para calcular")
        self._forcar_desenho = True
        self._atualizar_status()

    def _reconstruir_processador(self, nome: str) -> None:
        """Recria o processador incremental do sensor, zerando o estado."""
        base = self.base
        if base is None:
            return
        camadas = self._camadas_para_sensor(nome)
        try:
            self._processadores[nome] = ProcessadorCadeia(camadas)
        except ErroFiltro as exc:
            log.warning("Cadeia inválida para '%s': %s", nome, exc)
            self._processadores[nome] = ProcessadorCadeia([])

    def _camadas_para_sensor(self, nome: str):
        """Obtém as camadas efetivas do sensor e garante coeficientes projetados."""
        if (
            nome == self._sensor_ativo
            and self.painel_filtros.sensor == nome
        ):
            camadas = self.painel_filtros.camadas_para_processamento()
        else:
            cadeia = self.sessao.cadeia(nome)
            camadas = list(cadeia.camadas) if cadeia is not None else []
        fs = self.fs
        for camada in camadas:
            if camada.algoritmo != "mediana" and camada.coeficientes is None:
                try:
                    garantir_coeficientes(camada, fs)
                except ErroFiltro:
                    log.warning(
                        "Coeficientes não puderam ser projetados para %s.",
                        camada.algoritmo,
                    )
        return camadas

    def _ao_cadeia_mudou(self) -> None:
        """Reinicia a saída filtrada quando a cadeia do sensor é editada."""
        if self._sensor_ativo is None:
            return
        self._reconstruir_processador(self._sensor_ativo)
        self._saidas.get(self._sensor_ativo, deque()).clear()
        for painel in self.grade.paineis():
            if painel.tipo in {
                TipoGrafico.Z_S,
                TipoGrafico.IMPULSO,
                TipoGrafico.RESPOSTA_FREQ,
            }:
                painel.marcar_desatualizado(True)
        self._forcar_desenho = True

    # ------------------------------------------------------------- toggles
    def _criar_painel(self, tipo: TipoGrafico) -> PainelGrafico:
        """Cria e conecta um painel novo do tipo indicado."""
        painel = PainelGrafico(tipo)
        painel.atualizar_solicitado.connect(
            lambda p=painel: self._ao_atualizar_painel(p)
        )
        painel.janela_alterada.connect(
            lambda _valor, p=painel: self._ao_janela_alterada(p)
        )
        painel.navegacao_alterada.connect(self._ao_navegar)
        painel.pausa_alterada.connect(lambda _p: self._atualizar_status())
        painel.check_auto.toggled.connect(self._ao_auto_alterado)
        return painel

    def _ao_auto_alterado(self, _marcado: bool) -> None:
        """Redesenha e reajusta a navegação ao ligar/desligar o auto-scroll."""
        self._forcar_desenho = True
        self._atualizar_navegacao()

    def _ao_toggle(self, tipo: TipoGrafico, marcado: bool) -> None:
        """Adiciona/remove o painel do toggle, respeitando o limite de 6."""
        if marcado:
            if self.grade.contem(tipo):
                return
            if self.grade.quantidade >= MAX_PAINEIS:
                if not confirmar(
                    self,
                    "O limite de 6 painéis foi atingido. Substituir o painel "
                    "do canto superior esquerdo pelo novo gráfico?",
                    "Limite de painéis",
                ):
                    self.barra.definir_toggle(tipo, False)
                    return
                painel = self._criar_painel(tipo)
                antigo = self.grade.substituir_superior_esquerdo(painel)
                if antigo is not None:
                    self.barra.definir_toggle(antigo, False)
                self._inicializar_painel(painel)
                return
            painel = self._criar_painel(tipo)
            self.grade.adicionar(painel)
            self._inicializar_painel(painel)
        else:
            self.grade.remover(tipo)

    def _ao_tipo_substituido(self, antigo, novo) -> None:
        """Sincroniza os toggles após substituição do painel superior esquerdo."""
        self.barra.definir_toggle(antigo, False)
        self.barra.definir_toggle(novo, True)

    def _inicializar_painel(self, painel: PainelGrafico) -> None:
        """Aplica faixa inicial, mensagem inicial e navegação ao painel novo."""
        sensor = self._sensor()
        if sensor is not None:
            painel.definir_faixa_inicial(sensor.minimo, sensor.maximo)
        self._atualizar_navegacao()
        if painel.tipo in {TipoGrafico.Z_E, TipoGrafico.Z_S}:
            QTimer.singleShot(0, lambda p=painel: self._ao_atualizar_painel(p))
        elif painel.tipo in {TipoGrafico.IMPULSO, TipoGrafico.RESPOSTA_FREQ}:
            painel.mostrar_mensagem("Clique para calcular")
        self._forcar_desenho = True

    def _ao_janela_alterada(self, painel: PainelGrafico) -> None:
        """Reage à mudança da janela de amostras de um painel."""
        self._atualizar_navegacao()
        self._forcar_desenho = True
        if painel.tipo in {
            TipoGrafico.Z_E,
            TipoGrafico.Z_S,
            TipoGrafico.IMPULSO,
            TipoGrafico.RESPOSTA_FREQ,
        }:
            painel.marcar_desatualizado(True)

    def _ao_navegar(self, valor: int) -> None:
        """Move a janela de visualização nas bases abertas do disco."""
        self._posicao_nav = int(valor)
        self._forcar_desenho = True
        self._sincronizar_sliders()
        for painel in self.grade.paineis():
            painel.check_auto.setChecked(False)
            if painel.tipo in {TipoGrafico.Z_E, TipoGrafico.Z_S}:
                painel.marcar_desatualizado(True)

    def _atualizar_navegacao(self) -> None:
        """Habilita/limita os sliders conforme o total de amostras da base."""
        total = self._total_base()
        leitor = self.sessao.leitor is not None
        self._posicao_nav = max(0, min(self._posicao_nav, max(0, total - 16)))
        for painel in self.grade.paineis():
            if painel.tipo in {TipoGrafico.T_E, TipoGrafico.T_S, TipoGrafico.Z_E, TipoGrafico.Z_S}:
                maximo = max(0, total - painel.janela())
                painel.definir_navegacao(
                    leitor, maximo, min(self._posicao_nav, maximo)
                )
            else:
                painel.definir_navegacao(False)

    def _sincronizar_sliders(self) -> None:
        """Mantém todos os sliders de navegação na mesma posição."""
        total = self._total_base()
        for painel in self.grade.paineis():
            if painel.tipo in {TipoGrafico.T_E, TipoGrafico.T_S, TipoGrafico.Z_E, TipoGrafico.Z_S}:
                maximo = max(0, total - painel.janela())
                painel.slider_nav.blockSignals(True)
                painel.slider_nav.setRange(0, maximo)
                painel.slider_nav.setValue(min(self._posicao_nav, maximo))
                painel.slider_nav.blockSignals(False)

    def _total_base(self) -> int:
        """Total de amostras disponíveis (coleta, base aberta ou cabeçalho)."""
        if self.sessao.worker is not None:
            return self.sessao.worker.total_coletado
        if self.sessao.leitor is not None:
            try:
                return self.sessao.leitor.contar()
            except ErroKna:
                return 0
        if self.base is not None:
            return self.base.cabecalho.n_amostras
        return 0

    # ------------------------------------------------------------- filtros
    def _novo_filtro(self) -> None:
        """Abre o diálogo de algoritmo e adiciona a camada ao sensor ativo."""
        if self.base is None or self._sensor_ativo is None:
            mostrar_aviso(self, "Abra uma base ou conecte uma fonte primeiro.")
            return
        dialogo = NovoFiltroDialog(self)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        algoritmo = dialogo.algoritmo()
        if algoritmo is None:
            return
        try:
            camada = criar_camada(algoritmo, self.fs)
        except ErroFiltro as exc:
            self._erro(str(exc))
            return
        self.painel_filtros.adicionar_camada(camada)

    def _abrir_popup_filtros(self) -> None:
        """Popup do botão Filtros (importar/exportar)."""
        menu = QMenu(self)
        menu.addAction("Exportar filtros", self._exportar_filtros)
        menu.addAction("Importar filtros", self._importar_filtros)
        menu.exec(self.barra.botao_filtros.mapToGlobal(
            self.barra.botao_filtros.rect().bottomLeft()
        ))

    def _exportar_filtros(self) -> None:
        """Exporta as cadeias de todos os sensores para um JSON de filtros."""
        if self.base is None:
            mostrar_aviso(self, "Não há base ativa para exportar filtros.")
            return
        if self.painel_filtros.tem_erros():
            mostrar_aviso(
                self,
                "Há cartões com parâmetros inválidos. Corrija-os antes de exportar.",
                "Exportar filtros",
            )
            return
        caminho, _ = QFileDialog.getSaveFileName(
            self, "Exportar filtros", f"filtros_{self.base.nome}.json", "JSON (*.json)"
        )
        if not caminho:
            return
        try:
            salvar_conjunto_filtros(
                self.sessao.cadeias_para_exportar(), self.fs, Path(caminho)
            )
        except ErroKna as exc:
            self._erro(str(exc))
            return
        mostrar_aviso(self, f"Filtros exportados para:\n{caminho}", "Exportar filtros")

    def _importar_filtros(self) -> None:
        """Importa um JSON de filtros e mapeia sensores para a base ativa."""
        base = self.base
        if base is None:
            mostrar_aviso(self, "Abra uma base antes de importar filtros.")
            return
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Importar filtros", "", "JSON (*.json)"
        )
        if not caminho:
            return
        try:
            conjunto = carregar_conjunto_filtros(Path(caminho))
        except ErroKna as exc:
            self._erro(str(exc))
            return
        sensores = [sensor.nome for sensor in base.cabecalho.sensores]
        dialogo = MapeamentoFiltrosDialog(conjunto, sensores, self.fs, self)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        mapeamento = dialogo.mapeamento()
        substituir = [
            nome
            for nome in mapeamento.values()
            if nome is not None and self.sessao.cadeia(nome) is not None
            and self.sessao.cadeia(nome).camadas
        ]
        if substituir and not confirmar(
            self,
            "As cadeias atuais dos sensores mapeados serão substituídas. Continuar?",
            "Importar filtros",
        ):
            return
        self.sessao.aplicar_conjunto_filtros(conjunto, mapeamento)
        self.painel_filtros.definir_cadeia(self._cadeia_ativa(), self.fs)
        for nome in list(self._processadores):
            self._reconstruir_processador(nome)
            self._saidas.get(nome, deque()).clear()
        self._forcar_desenho = True

    # -------------------------------------------------------------- dados
    def _abrir_popup_dados(self) -> None:
        """Popup do botão Dados e despacho da ação escolhida."""
        dialogo = DadosDialog(self)
        if dialogo.exec() != QDialog.DialogCode.Accepted or dialogo.acao is None:
            return
        acao = dialogo.acao
        if acao == "abrir":
            self._abrir_base()
        elif acao == "exportar":
            self._exportar_base()
        elif acao == "importar":
            self._importar_base()
        elif acao == "criar":
            self._conectar(pedir_endereco=True)
        elif acao == "salvar":
            self._salvar_base_importada()
        elif acao == "excluir":
            self._excluir_base()

    def _abrir_base(self) -> None:
        """Seleciona e abre uma base interna no modo de análise."""
        bases = self.sessao.listar_bases()
        if not bases:
            mostrar_aviso(self, "Nenhuma base interna encontrada.")
            return
        dialogo = AbrirBaseDialog(bases, self)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        info = dialogo.base_selecionada()
        if info is None:
            return
        if not self._pode_trocar_base():
            return
        try:
            self.sessao.abrir_base_interna(info)
        except ErroKna as exc:
            self._erro(str(exc))

    def _pode_trocar_base(self) -> bool:
        """Confirma o fechamento da base/coleta atual antes de trocar.

        Returns:
            ``True`` se a troca pode prosseguir.
        """
        if self.sessao.coletando:
            if not confirmar(
                self,
                "Há uma coleta em andamento. Encerrar a coleta e continuar?",
                "Trocar de base",
            ):
                return False
            self.sessao.desconectar(True, esperar=True)
        if self.base is None:
            return True
        tem_cadeias = any(c.camadas for c in self.sessao.cadeias.values())
        if not tem_cadeias:
            return confirmar(
                self,
                f"A base '{self.base.nome}' será fechada. Continuar?",
                "Fechar base",
            )
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Fechar base")
        caixa.setText(
            f"A base '{self.base.nome}' será fechada e as cadeias de filtros "
            "em memória serão perdidas."
        )
        continuar = caixa.addButton("Continuar", QMessageBox.ButtonRole.AcceptRole)
        exportar = caixa.addButton(
            "Exportar filtros antes", QMessageBox.ButtonRole.ActionRole
        )
        caixa.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        caixa.exec()
        clicado = caixa.clickedButton()
        if clicado is exportar:
            self._exportar_filtros()
            return False
        return clicado is continuar

    def _exportar_base(self) -> None:
        """Exporta a base ativa em JSON com diálogo de progresso e cancelamento."""
        base = self.base
        if base is None:
            mostrar_aviso(self, "Não há base ativa para exportar.")
            return
        if self.sessao.coletando:
            mostrar_aviso(
                self, "Finalize a coleta (Desconectar) antes de exportar a base."
            )
            return
        if not (base.pasta / "dados.sqlite").is_file():
            mostrar_aviso(self, "A base ativa ainda não foi finalizada.")
            return
        caminho, _ = QFileDialog.getSaveFileName(
            self, "Exportar base", f"{base.nome}.json", "JSON (*.json)"
        )
        if not caminho:
            return
        dialogo = DialogoProgresso("Exportar base", self)
        sinais = SinaisTarefa()

        def funcao():
            return exportar_base(
                base.pasta,
                base.cabecalho,
                Path(caminho),
                progresso=lambda p: sinais.progresso.emit(int(p * 100)),
                cancelado=lambda: dialogo.cancelado,
            )

        tarefa = Tarefa(sinais, funcao, (), {})
        self._tarefas.append(tarefa)
        sinais.progresso.connect(dialogo.atualizar)
        sinais.concluida.connect(lambda _r: (dialogo.accept(), mostrar_aviso(
            self, f"Base exportada para:\n{caminho}", "Exportar base"
        )))
        sinais.falhou.connect(
            lambda m: (
                dialogo.reject(),
                None
                if "cancel" in m.casefold()
                else self._erro(m),
            )
        )
        sinais.cancelada.connect(dialogo.reject)
        QThreadPool.globalInstance().start(tarefa)
        dialogo.exec()

    def _importar_base(self) -> None:
        """Importa um JSON externo como base efêmera, com progresso."""
        if self.sessao.coletando:
            mostrar_aviso(
                self, "Desconecte a fonte antes de importar uma base.", "Importar base"
            )
            return
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Importar base", "", "JSON (*.json)"
        )
        if not caminho:
            return
        if not self._pode_trocar_base():
            return
        dialogo = DialogoProgresso("Importar base", self)
        sinais = SinaisTarefa()

        def funcao():
            return self.sessao.importar_arquivo_base(
                Path(caminho),
                progresso=lambda p: sinais.progresso.emit(int(p * 100)),
                cancelado=lambda: dialogo.cancelado,
            )

        tarefa = Tarefa(sinais, funcao, (), {})
        self._tarefas.append(tarefa)
        sinais.progresso.connect(dialogo.atualizar)
        sinais.concluida.connect(lambda base: self._apos_importar(dialogo, base))
        sinais.falhou.connect(
            lambda m: (
                dialogo.reject(),
                None if "cancel" in m.casefold() else self._erro(m),
            )
        )
        sinais.cancelada.connect(dialogo.reject)
        QThreadPool.globalInstance().start(tarefa)
        dialogo.exec()

    def _apos_importar(self, dialogo: DialogoProgresso, base: Base) -> None:
        """Abre a base importada e explica como salvá-la ou exportá-la."""
        dialogo.accept()
        try:
            self.sessao.abrir_base_importada(base)
        except ErroKna as exc:
            self._erro(str(exc))
            return
        mostrar_aviso(
            self,
            "Base importada em modo de análise. Use Dados -> Salvar base importada "
            "para incorporá-la aos arquivos internos, ou Dados -> Exportar para "
            "guardar uma cópia JSON.",
            "Importar base",
        )

    def _salvar_base_importada(self) -> None:
        """Promove a base importada a base interna, pedindo um nome válido."""
        base = self.base
        if base is None or not base.efemera:
            mostrar_aviso(
                self,
                "A base ativa não é uma importação não salva.",
                "Salvar base importada",
            )
            return
        nome = pedir_nome_base(
            self,
            self.sessao.pasta_arquivos,
            self.sessao.novo_nome_importacao(base.nome),
        )
        if nome is None:
            return
        try:
            self.sessao.salvar_base_importada(nome)
        except ErroKna as exc:
            self._erro(str(exc))
            return
        mostrar_aviso(
            self,
            f"Base salva como '{self.base.nome}' em arquivos/.",
            "Salvar base importada",
        )

    def _excluir_base(self) -> None:
        """Exclui uma base interna após confirmação em duas etapas."""
        bases = self.sessao.listar_bases()
        if not bases:
            mostrar_aviso(self, "Nenhuma base interna encontrada.")
            return
        dialogo = AbrirBaseDialog(bases, self)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        info = dialogo.base_selecionada()
        if info is None:
            return
        if self.base is not None and self.base.nome == info.nome:
            mostrar_aviso(self, "Feche a base antes de excluí-la.")
            return
        if not confirmar_exclusao(self, info.nome):
            return
        try:
            self.sessao.excluir_base(info.nome)
        except ErroKna as exc:
            self._erro(str(exc))
            return
        mostrar_aviso(self, f"Base '{info.nome}' excluída.", "Excluir base")

    # ------------------------------------------------------------- conexão
    def _conectar(self, pedir_endereco: bool = False) -> None:
        """Inicia uma coleta a partir do IP/porta da barra ou pedindo os dados."""
        ip = self.barra.ip().strip()
        porta = self.barra.porta().strip()
        if pedir_endereco:
            if not ip:
                ip, ok = QInputDialog.getText(self, "Criar nova base", "Endereço IP:")
                if not ok:
                    return
                self.barra.campo_ip.setText(ip)
            if not porta:
                porta, ok = QInputDialog.getText(self, "Criar nova base", "Porta:")
                if not ok:
                    return
                self.barra.campo_porta.setText(porta)
        if not self._pode_trocar_base():
            return
        try:
            self.sessao.conectar(ip, porta)
        except ErroKna as exc:
            self._erro(str(exc))

    def _ao_cabecalho_fonte(self, fonte) -> None:
        """Pergunta unidades e nome da base assim que o cabeçalho chega."""
        dialogo = UnidadesDialog(fonte, self)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            self.sessao.desconectar(False, esperar=True)
            return
        self._unidades_pendentes = dialogo.unidades()
        sugestao = Path(self.barra.ip()).name if self.barra.ip() else ""
        nome = pedir_nome_base(self, self.sessao.pasta_arquivos, sugestao)
        if nome is None:
            self.sessao.desconectar(False, esperar=True)
            return
        try:
            self.sessao.configurar_base(nome, self._unidades_pendentes)
        except ErroKna as exc:
            self._erro(str(exc))

    def _reconfigurar_nome(self) -> None:
        """Pede outro nome de base quando o anterior colidiu/existia."""
        if self._unidades_pendentes is None:
            return
        nome = pedir_nome_base(self, self.sessao.pasta_arquivos)
        if nome is None:
            self.sessao.desconectar(False, esperar=True)
            return
        try:
            self.sessao.configurar_base(nome, self._unidades_pendentes)
        except ErroKna as exc:
            self._erro(str(exc))

    def _desconectar(self) -> None:
        """Confirma e encerra a coleta, finalizando a base."""
        if self.sessao.worker is None:
            return
        if not confirmar(
            self,
            "Encerrar a coleta e finalizar a base?",
            "Desconectar",
        ):
            return
        self.sessao.desconectar(True, esperar=True)

    def _ao_decisao_solicitada(self, mensagem: str) -> None:
        """Pergunta manter/descartar após queda ou violação de protocolo."""
        manter = confirmar(
            self,
            f"{mensagem}\n\nDeseja manter os dados coletados (Sim) ou descartá-los "
            "(Não)?",
            "Conexão interrompida",
        )
        self.sessao.responder_decisao(manter)

    def _ao_erro(self, mensagem: str) -> None:
        """Trata erros de configuração de base, repetindo nome ou desconectando."""
        self._erro(mensagem)
        if (
            self.sessao.estado is EstadoColeta.AGUARDANDO_NOME
            and self.sessao.worker is not None
            and self.sessao.worker.cabecalho_base is None
            and self._unidades_pendentes is not None
        ):
            texto = mensagem.casefold()
            if "nome" in texto or "existe" in texto:
                QTimer.singleShot(0, self._reconfigurar_nome)
            else:
                QTimer.singleShot(
                    0, lambda: self.sessao.desconectar(False, esperar=True)
                )

    def _ao_aviso(self, mensagem: str) -> None:
        """Mostra um aviso não bloqueante padronizado."""
        mostrar_aviso(self, mensagem)

    def _ao_aviso_tamanho(self, percentual: int) -> None:
        """Exibe o aviso de 90% do limite de 2 GiB uma única vez por base."""
        if percentual >= 90 and not self._aviso_90_mostrado:
            self._aviso_90_mostrado = True
            mostrar_aviso(
                self,
                "A base atingiu 90% do limite de 2 GiB. "
                "A coleta será interrompida em 100%.",
                "Tamanho da base",
            )

    def _ao_coleta_finalizada(self, manteve: bool, total: int) -> None:
        """Mostra o total coletado na barra de status após finalizar."""
        if manteve:
            self.statusBar().showMessage(
                f"Coleta finalizada com {total} amostras.", 5000
            )

    # ------------------------------------------------------------ análise
    def _ao_atualizar_painel(self, painel: PainelGrafico) -> None:
        """Calcula o conteúdo sob demanda do painel (espectro/impulso/resposta)."""
        base = self.base
        sensor = self._sensor()
        if base is None or sensor is None or self._sensor_ativo is None:
            painel.mostrar_mensagem("Sem dados suficientes ainda, aguarde")
            return
        sensor_nome = self._sensor_ativo
        cadeia = self.sessao.cadeia(sensor_nome)
        if cadeia is None:
            painel.mostrar_mensagem("Clique para calcular")
            return
        tipo = painel.tipo

        if tipo is TipoGrafico.Z_E:
            _indices, dados = self._janela_bruta(sensor_nome, painel.janela())
            if dados.shape[0] < FFT_MIN_AMOSTRAS:
                painel.mostrar_mensagem("Sem dados suficientes ainda, aguarde")
                return
            painel.mostrar_mensagem("Calculando espectro...")
            self._executar(
                calcular_espectro,
                dados,
                self.fs,
                ao_concluir=lambda resultado, p=painel, s=sensor_nome: self._aplicar_espectro(
                    p, s, resultado
                ),
            )
            return

        if tipo is TipoGrafico.Z_S:
            _indices, dados = self._janela_filtrada(sensor_nome, painel.janela())
            if dados.shape[0] < FFT_MIN_AMOSTRAS:
                painel.mostrar_mensagem("Sem dados suficientes ainda, aguarde")
                return
            painel.mostrar_mensagem("Calculando espectro...")
            self._executar(
                calcular_espectro,
                dados,
                self.fs,
                ao_concluir=lambda resultado, p=painel, s=sensor_nome: self._aplicar_espectro(
                    p, s, resultado
                ),
            )
            return

        if tipo in {TipoGrafico.IMPULSO, TipoGrafico.RESPOSTA_FREQ}:
            if not cadeia.tem_linear():
                painel.mostrar_mensagem("Adicione ao menos um filtro linear")
                mostrar_aviso(
                    self, "Adicione ao menos um filtro linear à cadeia."
                )
                return
            if cadeia.tem_mediana():
                mostrar_aviso(
                    self,
                    "A mediana não é linear; o cálculo considera apenas as "
                    "camadas lineares (cadeia linear equivalente).",
                    "Cadeia com mediana",
                )
            painel.mostrar_mensagem("Calculando...")
            if tipo is TipoGrafico.IMPULSO:
                self._executar(
                    tarefa_impulso,
                    cadeia,
                    self.fs,
                    ao_concluir=lambda res, p=painel, s=sensor_nome, c=cadeia: self._aplicar_impulso(
                        p, s, c, res
                    ),
                )
            else:
                self._executar(
                    tarefa_resposta_frequencia,
                    cadeia,
                    self.fs,
                    ao_concluir=lambda res, p=painel, s=sensor_nome: self._aplicar_resposta(
                        p, s, res
                    ),
                )

    def _painel_vivo(self, painel: PainelGrafico, sensor: str) -> bool:
        """Indica se o painel ainda pertence à grade e ao sensor atual."""
        return (
            self.grade.painel(painel.tipo) is painel
            and self._sensor_ativo == sensor
        )

    def _aplicar_espectro(self, painel, sensor, resultado) -> None:
        """Aplica um espectro calculado em thread ao painel correto."""
        if not self._painel_vivo(painel, sensor):
            return
        frequencias, magnitude = resultado
        painel.atualizar_espectro(frequencias, magnitude)

    def _aplicar_impulso(self, painel, sensor, cadeia, resultado) -> None:
        """Desenha a resposta ao impulso e o veredito de estabilidade."""
        if not self._painel_vivo(painel, sensor):
            return
        estabilidade = estabilidade_cadeia(cadeia, self.fs)
        painel.atualizar_impulso(resultado.valores, estabilidade.texto)
        if resultado.divergiu:
            mostrar_aviso(self, resultado.mensagem or "Resposta divergiu.")

    def _aplicar_resposta(self, painel, sensor, resultado) -> None:
        """Desenha resposta em frequência e mapa de polos/zeros."""
        if not self._painel_vivo(painel, sensor):
            return
        resposta, zeros, polos, estabilidade = resultado
        painel.atualizar_resposta_freq(
            resposta.frequencias_hz, resposta.magnitude_db
        )
        painel.atualizar_polos_zeros(zeros, polos, estabilidade)
        painel.rotulo_estado.setText(estabilidade.texto)

    def _solicitar_impulso(self) -> None:
        """Ativa o painel h[n] (se preciso) e dispara o cálculo do impulso."""
        if self.base is None or self._sensor_ativo is None:
            mostrar_aviso(self, "Abra uma base ou conecte uma fonte primeiro.")
            return
        painel = self.grade.painel(TipoGrafico.IMPULSO)
        if painel is None:
            self.barra.definir_toggle(TipoGrafico.IMPULSO, True)
            self._ao_toggle(TipoGrafico.IMPULSO, True)
            painel = self.grade.painel(TipoGrafico.IMPULSO)
        if painel is not None:
            self._ao_atualizar_painel(painel)

    def _mostrar_equacao(self) -> None:
        """Calcula a equação de diferença e abre o popup com avisos."""
        cadeia = self._cadeia_ativa()
        if cadeia is None:
            mostrar_aviso(self, "Abra uma base ou conecte uma fonte primeiro.")
            return
        if not cadeia.tem_linear():
            mostrar_aviso(self, "Não há filtros lineares na cadeia.")
            return
        try:
            for camada in cadeia.camadas:
                if camada.algoritmo != "mediana" and camada.coeficientes is None:
                    garantir_coeficientes(camada, self.fs)
            texto = equacao_diferenca(cadeia, self.fs)
        except ErroKna as exc:
            self._erro(str(exc))
            return
        avisos: list[str] = []
        if cadeia.tem_mediana():
            avisos.append(
                "A mediana não é linear; o cálculo considera apenas as camadas lineares."
            )
        if cadeia.tem_fir_e_iir():
            avisos.append(
                "Há FIR e IIR misturados; compense o atraso de grupo por conta própria."
            )
        dialogo = EquacaoDialog(texto, avisos, cadeia, self.fs, self)
        dialogo.exec()

    def _mostrar_info(self) -> None:
        """Abre o diálogo com o cabeçalho da base ativa."""
        if self.base is None:
            return
        InfoCabecalhoDialog(self.base.cabecalho, self).exec()

    # ----------------------------------------------------------- janelas de dados
    def _janela_bruta(
        self, sensor_nome: str, janela: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """Últimas amostras brutas do sensor (coleta) ou janela navegada (base).

        Returns:
            ``(indices, valores)``; vazio se não houver dados.
        """
        base = self.base
        if base is None:
            return np.empty(0, dtype=np.int64), np.empty((0, 0))
        sensores = [sensor.nome for sensor in base.cabecalho.sensores]
        if sensor_nome not in sensores:
            return np.empty(0, dtype=np.int64), np.empty((0, 0))
        indice = sensores.index(sensor_nome)
        if self.sessao.worker is not None:
            worker = self.sessao.worker
            total = worker.total_coletado
            dados = worker.ler_ultimas(janela)
            if dados.size == 0:
                return np.empty(0, dtype=np.int64), np.empty((0, 0))
            indices = np.arange(total - dados.shape[0], total, dtype=np.int64)
            return indices, dados[:, indice]
        if self.sessao.leitor is not None:
            try:
                total = self.sessao.leitor.contar()
            except ErroKna:
                return np.empty(0, dtype=np.int64), np.empty((0, 0))
            inicio = min(max(0, self._posicao_nav), max(0, total - janela))
            fim = min(total, inicio + janela)
            indices, matriz = self.sessao.leitor.ler_intervalo(inicio, fim)
            if matriz.size == 0:
                return np.empty(0, dtype=np.int64), np.empty((0, 0))
            return indices, matriz[:, indice]
        return np.empty(0, dtype=np.int64), np.empty((0, 0))

    def _janela_filtrada(
        self, sensor_nome: str, janela: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """Janela da saída filtrada, com aquecimento quando a base é do disco."""
        base = self.base
        if base is None:
            return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)
        sensores = [sensor.nome for sensor in base.cabecalho.sensores]
        if sensor_nome not in sensores:
            return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)
        indice = sensores.index(sensor_nome)
        camadas = self._camadas_para_sensor(sensor_nome)
        if self.sessao.worker is not None:
            saida = self._ler_saida(sensor_nome, janela)
            if saida.size == 0:
                return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)
            fim = self._processado
            indices = np.arange(fim - saida.size, fim, dtype=np.int64)
            return indices, saida
        if self.sessao.leitor is not None:
            try:
                total = self.sessao.leitor.contar()
            except ErroKna:
                return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)
            inicio = min(max(0, self._posicao_nav), max(0, total - janela))
            fim = min(total, inicio + janela)
            prefixo = max(0, inicio - WARMUP_FILTRO_AMOSTRAS)
            indices, matriz = self.sessao.leitor.ler_intervalo(prefixo, fim)
            if matriz.size == 0:
                return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)
            mascara = indices >= inicio
            quantidade = int(np.count_nonzero(mascara))
            try:
                filtrado = processar_com_aquecimento(
                    camadas, matriz[:, indice], quantidade
                )
            except ErroFiltro as exc:
                log.warning("Falha ao filtrar janela: %s", exc)
                return indices[mascara], matriz[mascara, indice]
            return indices[mascara], filtrado
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)

    def _adicionar_saida(self, sensor: str, dados: np.ndarray) -> None:
        """Acrescenta saída filtrada ao buffer do sensor, limitando o tamanho."""
        if dados.size == 0:
            return
        buffer = self._saidas.setdefault(sensor, deque())
        buffer.append(np.asarray(dados, dtype=np.float64))
        total = sum(bloco.size for bloco in buffer)
        while total > JANELA_EXIBICAO_MAX and buffer:
            excedente = total - JANELA_EXIBICAO_MAX
            primeiro = buffer[0]
            if primeiro.size <= excedente:
                buffer.popleft()
                total -= primeiro.size
            else:
                buffer[0] = primeiro[excedente:]
                total -= excedente

    def _ler_saida(self, sensor: str, quantidade: int) -> np.ndarray:
        """Copia as últimas ``quantidade`` amostras filtradas do sensor."""
        buffer = self._saidas.get(sensor)
        if not buffer or quantidade <= 0:
            return np.empty(0, dtype=np.float64)
        partes: list[np.ndarray] = []
        faltam = quantidade
        for bloco in reversed(buffer):
            if faltam <= 0:
                break
            if bloco.size <= faltam:
                partes.append(bloco)
                faltam -= bloco.size
            else:
                partes.append(bloco[-faltam:])
                faltam = 0
        partes.reverse()
        return np.concatenate(partes) if partes else np.empty(0)

    # ---------------------------------------------------------------- tempo
    def _processar_novos(self) -> None:
        """Aplica a cadeia somente às amostras novas de cada sensor."""
        if self.sessao.worker is None or self.base is None:
            return
        total = self.sessao.worker.total_coletado
        pendentes = total - self._processado
        if pendentes <= 0:
            return
        dados = self.sessao.worker.ler_ultimas(pendentes)
        if dados.size == 0:
            self._processado = total
            return
        if dados.shape[0] < pendentes:
            self._processado = total - dados.shape[0]
        nomes = [sensor.nome for sensor in self.base.cabecalho.sensores]
        for indice, nome in enumerate(nomes):
            processador = self._processadores.get(nome)
            if processador is None:
                continue
            try:
                saida = processador.processar(dados[:, indice])
            except Exception:
                log.exception("Falha ao processar amostras do sensor '%s'", nome)
                continue
            self._adicionar_saida(nome, saida)
        self._processado = total

    def _tick(self) -> None:
        """Ciclo de 10 Hz: processa amostras novas e redesenha os painéis."""
        try:
            self._processar_novos()
            self._atualizar_paineis_tempo()
        except Exception:
            log.exception("Falha no ciclo de atualização dos gráficos")
        self._atualizar_status()

    def _atualizar_paineis_tempo(self) -> None:
        """Atualiza os painéis T_e/T_s, com decimação acima do limite."""
        base = self.base
        if base is None:
            return
        sensor = self._sensor()
        if sensor is None or self._sensor_ativo is None:
            return
        salvo = self.sessao.leitor is not None
        if salvo and not self._forcar_desenho:
            return
        lento = any(
            p.tipo in {TipoGrafico.T_E, TipoGrafico.T_S}
            and p.janela() > LIMITE_DECIMACAO
            for p in self.grade.paineis()
        )
        self._contador_tick += 1
        if not self._forcar_desenho and lento and self._contador_tick % 5 != 0:
            return

        for painel in self.grade.paineis():
            if painel.pausado:
                continue
            if painel.tipo not in {TipoGrafico.T_E, TipoGrafico.T_S}:
                continue
            if not painel.auto_scroll and not self._forcar_desenho:
                continue
            try:
                if painel.tipo is TipoGrafico.T_E:
                    indices, dados = self._janela_bruta(
                        self._sensor_ativo, painel.janela()
                    )
                    papel = "valor bruto"
                else:
                    indices, dados = self._janela_filtrada(
                        self._sensor_ativo, painel.janela()
                    )
                    papel = "valor filtrado"
                if dados.size < 32:
                    if not painel.pausado:
                        painel.mostrar_mensagem("Sem dados suficientes ainda, aguarde")
                    continue
                tempo = indices.astype(np.float64) / self.fs
                if lento and dados.size > LIMITE_DECIMACAO:
                    tempo, dados = decimar(tempo, dados)
                painel.atualizar_tempo(tempo, dados, "tempo (s)", papel)
            except ErroKna as exc:
                log.warning("Falha ao preparar painel: %s", exc)
        if self._forcar_desenho:
            self._forcar_desenho = False

    def _atualizar_status(self) -> None:
        """Atualiza a barra de status (estado, sensor, fs, amostras, tamanho)."""
        base = self.base
        if base is not None and self.sessao.worker is None:
            estado = f"Base aberta: {base.nome}"
        else:
            estado = self.sessao.estado.value
            if base is not None:
                estado += f" — Base: {base.nome}"
        pausados = sum(1 for p in self.grade.paineis() if p.pausado)
        if pausados:
            estado += f" — Pausado ({pausados})"
        self.status_estado.setText(estado)
        total_sensores = len(base.cabecalho.sensores) if base is not None else 0
        self.status_sensor.setText(
            f"Sensor: {self._sensor_ativo or '—'} ({total_sensores} sensores)"
        )
        fs = self.fs
        self.status_fs.setText(f"fs: {fs:g} Hz" if fs else "fs: —")
        total = self._total_base()
        if fs > 0:
            segundos = total / fs
            minutos = int(segundos // 60)
            resto = int(segundos % 60)
            texto_tempo = f" ({minutos:02d}:{resto:02d})"
        else:
            texto_tempo = ""
        self.status_amostras.setText(f"Amostras: {total}{texto_tempo}")
        tamanho = 0
        if self.sessao.worker is not None:
            tamanho = int(
                self.sessao.worker.percentual_base * (2 * 1024**3)
            )
        elif base is not None:
            caminho = base.pasta / "dados.sqlite"
            try:
                tamanho = caminho.stat().st_size
            except OSError:
                tamanho = 0
        self.status_tamanho.setText(f"Base: {self._formatar_tamanho(tamanho)}")

    def _pausar_foco(self) -> None:
        """Atalho da barra de espaço: pausa o painel que contém o foco."""
        widget = QApplication.focusWidget()
        if isinstance(widget, (QLineEdit,)):
            return
        from PySide6.QtWidgets import QAbstractSpinBox, QComboBox

        if isinstance(widget, (QAbstractSpinBox, QComboBox)):
            return
        while widget is not None:
            if isinstance(widget, PainelGrafico):
                widget.botao_pausa.toggle()
                return
            widget = widget.parentWidget()

    # --------------------------------------------------------------- fechamento
    def closeEvent(self, evento) -> None:
        """Confirma o destino da coleta/cadeias antes de fechar a janela."""
        if self.sessao.worker is not None:
            caixa = QMessageBox(self)
            caixa.setWindowTitle("Sair")
            caixa.setText(
                "Há uma coleta em andamento. Deseja finalizar a base ou descartar "
                "os dados?"
            )
            finalizar = caixa.addButton(
                "Finalizar base", QMessageBox.ButtonRole.AcceptRole
            )
            descartar = caixa.addButton(
                "Descartar dados", QMessageBox.ButtonRole.DestructiveRole
            )
            caixa.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
            caixa.exec()
            clicado = caixa.clickedButton()
            if clicado is finalizar:
                self.sessao.desconectar(True, esperar=True)
            elif clicado is descartar:
                self.sessao.desconectar(False, esperar=True)
            else:
                evento.ignore()
                return
        if self.sessao.worker is None and self.base is not None:
            if any(c.camadas for c in self.sessao.cadeias.values()):
                if not confirmar(
                    self,
                    "As cadeias de filtros em memória serão perdidas ao sair. "
                    "Deseja sair mesmo assim?",
                    "Sair",
                ):
                    evento.ignore()
                    return
        try:
            self.sessao.fechar_base()
        except ErroKna:
            log.exception("Falha ao fechar a base ao sair")
        self.timer.stop()
        super().closeEvent(evento)
