"""Worker de coleta: socket TCP, framing, parser, buffer e escrita SQLite."""

from __future__ import annotations

import logging
import shutil
import socket
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Signal

from core.erros import ErroBase, ErroCabecalho, ErroKna, ErroProtocolo
from core.modelo import Cabecalho, Sensor
from core.persistencia.cabecalho import criar_cabecalho
from core.persistencia.registro import garantir_nome_livre, pasta_base
from core.persistencia.repositorio import EscritorSQLite
from core.protocolo.framing import AcumuladorMensagens
from core.protocolo.mensagens import CabecalhoFonte, parse_cabecalho, parse_lote
from infra.constantes import (
    ATUALIZACAO_GRAFICOS_MS,
    DESCARTE_BUFFER_PENDENTE_S,
    JANELA_EXIBICAO_MAX,
    LIMIAR_AVISO_TAMANHO,
    LIMIAR_PARADA_TAMANHO,
    TAMANHO_MAX_CABECALHO_BYTES,
    TAMANHO_MAX_MENSAGEM_BYTES,
    TAMANHO_MAX_BASE_BYTES,
    TIMEOUT_CABECALHO_S,
    TIMEOUT_SOCKET_S,
)

log = logging.getLogger(__name__)


class ColetaWorker(QThread):
    """Thread de coleta: conecta, lê o cabeçalho, processa lotes e grava.

    Sinais emitidos para a UI:
        cabecalho_recebido: Cabeçalho da fonte validado.
        base_iniciada: Cabeçalho interno criado e base pronta para coleta.
        erro: Falha de rede/domínio.
        erro_protocolo: Violação do protocolo (pode exigir decisão).
        conexao_perdida: A fonte encerrou a conexão.
        falha_configuracao: Não foi possível criar a base.
        aviso_tamanho: Base atingiu o limiar de aviso (90%).
        limite_atingido: Base atingiu o limite de 2 GiB.
        buffer_atualizado: Há amostras novas para os gráficos.
        finalizado: Coleta encerrada; indica se a base foi mantida e o total.
    """

    cabecalho_recebido = Signal(object)
    base_iniciada = Signal(object)
    erro = Signal(str)
    erro_protocolo = Signal(str)
    conexao_perdida = Signal(str)
    falha_configuracao = Signal(str)
    aviso_tamanho = Signal(int)
    limite_atingido = Signal()
    buffer_atualizado = Signal()
    finalizado = Signal(bool, int)

    def __init__(
        self,
        ip: str,
        porta: int,
        pasta_arquivos: Path,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._ip = ip
        self._porta = int(porta)
        self._pasta_arquivos = Path(pasta_arquivos)
        self._lock = threading.RLock()
        self._config_pendente: tuple[str, dict[str, str]] | None = None
        self._pedido_parada = False
        self._manter_ao_parar = True
        self._decisao: bool | None = None
        self._precisa_decisao = False
        self._cabecalho_fonte: CabecalhoFonte | None = None
        self._cabecalho_base: Cabecalho | None = None
        self._pasta_base: Path | None = None
        self._escritor: EscritorSQLite | None = None
        self._proximo_n = 0
        self._pendentes: list[tuple[float | int, ...]] = []
        self._ultimo_descarte = time.monotonic()
        self._buffer: deque[np.ndarray] = deque()
        self._buffer_amostras = 0
        self._total_recebido = 0
        self._aviso_90 = False
        self._parada_por_limite = False
        self._ultimo_sinal_buffer = 0.0

    # ------------------------------------------------------------------ API
    @property
    def cabecalho_fonte(self) -> CabecalhoFonte | None:
        """Cabeçalho recebido da fonte, ou ``None`` antes da validação."""
        with self._lock:
            return self._cabecalho_fonte

    @property
    def cabecalho_base(self) -> Cabecalho | None:
        """Cabeçalho interno da base em criação, se ela já foi iniciada."""
        with self._lock:
            return self._cabecalho_base

    @property
    def pasta_base(self) -> Path | None:
        """Pasta da base em criação, se ela já foi iniciada."""
        with self._lock:
            return self._pasta_base

    @property
    def total_coletado(self) -> int:
        """Quantidade de amostras efetivamente gravadas na base."""
        with self._lock:
            return self._proximo_n

    @property
    def total_recebido(self) -> int:
        """Quantidade de amostras recebidas, incluindo o buffer pré-base."""
        with self._lock:
            return self._total_recebido

    @property
    def percentual_base(self) -> float:
        """Fração do limite de 2 GiB já ocupada pelo arquivo temporário."""
        with self._lock:
            if self._escritor is None:
                return 0.0
            return self._escritor.tamanho_bytes() / TAMANHO_MAX_BASE_BYTES

    def configurar_base(self, nome: str, unidades: dict[str, str]) -> None:
        """Agenda a criação da base; o worker a executa na próxima iteração."""
        with self._lock:
            self._config_pendente = (nome, dict(unidades))

    def definir_decisao(self, manter: bool) -> None:
        """Responde à pergunta "manter ou descartar" feita pela UI."""
        with self._lock:
            self._decisao = bool(manter)

    def solicitar_parada(self, manter: bool = True) -> None:
        """Pede o encerramento da coleta, mantendo ou descartando a base."""
        with self._lock:
            self._pedido_parada = True
            self._manter_ao_parar = bool(manter)
            if self._decisao is None:
                self._decisao = bool(manter)

    def __nota_decisao_pendente(self) -> None:
        with self._lock:
            self._precisa_decisao = self._escritor is not None

    def ler_ultimas(self, quantidade: int) -> np.ndarray:
        """Copia as últimas ``quantidade`` amostras do buffer de exibição.

        Returns:
            Matriz ``(n, n_sensores)``; vazia se não houver amostras.
        """
        with self._lock:
            if quantidade <= 0 or self._buffer_amostras == 0:
                return np.empty((0, 0), dtype=np.float64)
            quantidade = min(int(quantidade), self._buffer_amostras)
            partes: list[np.ndarray] = []
            faltam = quantidade
            for bloco in reversed(self._buffer):
                if faltam <= 0:
                    break
                if bloco.shape[0] <= faltam:
                    partes.append(bloco)
                    faltam -= bloco.shape[0]
                else:
                    partes.append(bloco[-faltam:])
                    faltam = 0
            if not partes:
                return np.empty((0, 0), dtype=np.float64)
            partes.reverse()
            return np.concatenate(partes, axis=0)

    # ------------------------------------------------------------ thread
    def run(self) -> None:
        """Corpo da thread: conecta, lê cabeçalho, coleta e finaliza a base."""
        manter = True
        total = 0
        sock: socket.socket | None = None
        try:
            sock = self._conectar()
            if sock is None:
                return
            resultado = self._ler_cabecalho(sock)
            if resultado is None:
                return
            fonte, acumulador = resultado
            with self._lock:
                self._cabecalho_fonte = fonte
            self.cabecalho_recebido.emit(fonte)
            self._laco_coleta(sock, fonte, acumulador)
        except ErroCabecalho as exc:
            log.error("Cabeçalho inválido: %s", exc)
            self.__nota_decisao_pendente()
            self.erro_protocolo.emit(str(exc))
        except ErroProtocolo as exc:
            log.error("Violação de protocolo: %s", exc)
            self.__nota_decisao_pendente()
            self.erro_protocolo.emit(str(exc))
        except ConnectionError as exc:
            log.error("Falha de conexão: %s", exc)
            self.erro.emit(str(exc))
        except OSError as exc:
            log.error("Falha de rede: %s", exc)
            self.erro.emit(f"Falha de rede: {exc}")
        except ErroKna as exc:
            log.error("Erro de domínio na coleta: %s", exc)
            self.erro.emit(str(exc))
        except Exception as exc:  # nunca silenciar
            log.exception("Erro inesperado na coleta")
            self.erro.emit(f"Erro inesperado na coleta: {exc}")
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    log.debug("Falha ao fechar socket", exc_info=True)

            with self._lock:
                escritor = self._escritor
                pasta = self._pasta_base
                precisa = self._precisa_decisao
            if escritor is not None:
                if precisa:
                    with self._lock:
                        while self._decisao is None:
                            self._lock.release()
                            self.msleep(20)
                            self._lock.acquire()
                        manter = bool(self._decisao)
                else:
                    with self._lock:
                        manter = bool(self._manter_ao_parar)
                try:
                    if manter:
                        total = escritor.finalizar()
                        log.info("Base finalizada com %d amostras.", total)
                    else:
                        escritor.descartar()
                        if pasta is not None:
                            shutil.rmtree(pasta, ignore_errors=True)
                        total = 0
                        log.info("Base descartada pelo usuário.")
                except ErroBase as exc:
                    log.exception("Falha ao finalizar a base")
                    self.erro.emit(str(exc))
                    total = escritor.total
            self.finalizado.emit(bool(manter and escritor is not None), int(total))

    def _conectar(self) -> socket.socket | None:
        """Abre o socket TCP com timeout e devolve ``None`` em falha."""
        try:
            sock = socket.create_connection(
                (self._ip, self._porta), timeout=TIMEOUT_CABECALHO_S
            )
            sock.settimeout(TIMEOUT_SOCKET_S)
            return sock
        except OSError as exc:
            log.error("Conexão recusada/falhou: %s", exc)
            self.erro.emit(f"Não foi possível conectar a {self._ip}:{self._porta}: {exc}")
            return None

    def _ler_cabecalho(
        self, sock: socket.socket
    ) -> tuple[CabecalhoFonte, AcumuladorMensagens] | None:
        """Lê e valida a primeira mensagem, respeitando o timeout do cabeçalho."""
        acumulador = AcumuladorMensagens(TAMANHO_MAX_CABECALHO_BYTES)
        prazo = time.monotonic() + TIMEOUT_CABECALHO_S
        while True:
            with self._lock:
                if self._pedido_parada:
                    return None
            if time.monotonic() > prazo:
                raise ErroCabecalho(
                    "Tempo esgotado aguardando o cabeçalho da fonte."
                )
            try:
                dados = sock.recv(65536)
            except socket.timeout:
                continue
            if not dados:
                raise ErroCabecalho(
                    "A fonte encerrou a conexão antes de enviar o cabeçalho."
                )
            acumulador.alimentar(dados)
            texto = acumulador.proxima()
            if texto is None:
                continue
            return parse_cabecalho(texto), acumulador

    def _laco_coleta(
        self,
        sock: socket.socket,
        fonte: CabecalhoFonte,
        acumulador: AcumuladorMensagens,
    ) -> None:
        """Recebe bytes continuamente, separa lotes e trata quedas de conexão."""
        acumulador.definir_limite(TAMANHO_MAX_MENSAGEM_BYTES)
        while True:
            with self._lock:
                if self._pedido_parada:
                    return
            self._processar_configuracao(fonte)
            with self._lock:
                if self._parada_por_limite:
                    return
            try:
                dados = sock.recv(65536)
            except socket.timeout:
                self._talvez_emitir_buffer()
                continue
            except OSError as exc:
                log.error("Queda de conexão: %s", exc)
                self._marcar_perda("A conexão foi encerrada pela fonte.")
                return
            if not dados:
                self._marcar_perda("A fonte encerrou a conexão.")
                return

            acumulador.alimentar(dados)
            while True:
                texto = acumulador.proxima()
                if texto is None:
                    break
                self._processar_mensagem(texto, fonte)
                with self._lock:
                    if self._parada_por_limite or self._pedido_parada:
                        return
            self._talvez_emitir_buffer()

    def _processar_mensagem(self, texto: str, fonte: CabecalhoFonte) -> None:
        """Interpreta uma mensagem pós-cabeçalho como lote de amostras.

        Raises:
            ErroProtocolo: Se a mensagem não for um lote válido ou se for um
                segundo cabeçalho na mesma conexão.
        """
        import json

        try:
            bruto = json.loads(texto)
        except json.JSONDecodeError as exc:
            raise ErroProtocolo("Mensagem recebida não é JSON válido.") from exc
        if isinstance(bruto, dict) and "sensores" in bruto:
            raise ErroProtocolo(
                "A fonte enviou um segundo cabeçalho na mesma conexão."
            )
        lote = parse_lote(texto, fonte.sensores)
        self._receber_lote(lote)

    def _receber_lote(self, lote: list[tuple[float | int, ...]]) -> None:
        """Grava o lote (ou o guarda em memória) e controla limites de tamanho."""
        with self._lock:
            self._total_recebido += len(lote)
            configurado = self._escritor is not None
            if not configurado:
                self._pendentes.extend(lote)
                agora = time.monotonic()
                if agora - self._ultimo_descarte >= DESCARTE_BUFFER_PENDENTE_S:
                    self._pendentes.clear()
                    self._ultimo_descarte = agora
                return
            escritor = self._escritor
        linhas = [
            (self._proximo_n + indice, *amostra)
            for indice, amostra in enumerate(lote)
        ]
        escritor.inserir(linhas)
        with self._lock:
            self._proximo_n += len(lote)
            self._adicionar_buffer(np.asarray(lote, dtype=np.float64))
            tamanho = escritor.tamanho_bytes()
        fracao = tamanho / TAMANHO_MAX_BASE_BYTES
        if fracao >= LIMIAR_AVISO_TAMANHO and not self._aviso_90:
            with self._lock:
                self._aviso_90 = True
            self.aviso_tamanho.emit(90)
        if fracao >= LIMIAR_PARADA_TAMANHO:
            with self._lock:
                self._parada_por_limite = True
            self.limite_atingido.emit()

    def _processar_configuracao(self, fonte: CabecalhoFonte) -> None:
        """Consome uma configuração pendente de nome/unidades e cria a base."""
        with self._lock:
            config = self._config_pendente
            self._config_pendente = None
        if config is None:
            return
        nome, unidades = config
        try:
            self._criar_base(nome, unidades, fonte)
        except ErroKna as exc:
            log.error("Falha ao criar base: %s", exc)
            self.falha_configuracao.emit(str(exc))
        except Exception as exc:
            log.exception("Erro inesperado ao criar base")
            self.falha_configuracao.emit(f"Erro ao criar a base: {exc}")

    def _criar_base(
        self, nome: str, unidades: dict[str, str], fonte: CabecalhoFonte
    ) -> None:
        """Cria cabeçalho/pasta/SQLite e grava o buffer acumulado antes da base."""
        nome = garantir_nome_livre(nome, self._pasta_arquivos)
        sensores: list[Sensor] = []
        for sensor in fonte.sensores:
            unidade = unidades.get(sensor.nome)
            if unidade is not None and not unidade.strip():
                unidade = None
            sensores.append(sensor.com(unidade=unidade))
        cabecalho = criar_cabecalho(
            nome=nome,
            taxa_amostragem_hz=fonte.taxa_amostragem_hz,
            sensores=sensores,
            origem={"tipo": "tcp", "ip": self._ip, "porta": self._porta},
        )
        pasta = pasta_base(nome, self._pasta_arquivos)
        escritor = EscritorSQLite(pasta, cabecalho)
        try:
            escritor.criar()
            with self._lock:
                pendentes = list(self._pendentes)
            if pendentes:
                linhas = [(indice, *amostra) for indice, amostra in enumerate(pendentes)]
                escritor.inserir(linhas)
            with self._lock:
                self._escritor = escritor
                self._pasta_base = pasta
                self._cabecalho_base = cabecalho
                self._proximo_n = len(pendentes)
                self._pendentes.clear()
                if pendentes:
                    self._adicionar_buffer(np.asarray(pendentes, dtype=np.float64))
        except Exception:
            escritor.descartar()
            shutil.rmtree(pasta, ignore_errors=True)
            raise
        log.info("Base '%s' criada em '%s'.", nome, pasta)
        self.base_iniciada.emit(cabecalho)

    def _adicionar_buffer(self, bloco: np.ndarray) -> None:
        """Acrescenta amostras ao ring buffer de exibição, descartando o excedente."""
        if bloco.size == 0:
            return
        self._buffer.append(bloco)
        self._buffer_amostras += bloco.shape[0]
        while self._buffer_amostras > JANELA_EXIBICAO_MAX and self._buffer:
            excedente = self._buffer_amostras - JANELA_EXIBICAO_MAX
            primeiro = self._buffer[0]
            if primeiro.shape[0] <= excedente:
                self._buffer.popleft()
                self._buffer_amostras -= primeiro.shape[0]
            else:
                self._buffer[0] = primeiro[excedente:]
                self._buffer_amostras -= excedente

    def _talvez_emitir_buffer(self) -> None:
        """Emite ``buffer_atualizado`` no máximo na taxa dos gráficos."""
        agora = time.monotonic()
        if (agora - self._ultimo_sinal_buffer) * 1000.0 < ATUALIZACAO_GRAFICOS_MS:
            return
        self._ultimo_sinal_buffer = agora
        if self._buffer_amostras:
            self.buffer_atualizado.emit()

    def _marcar_perda(self, mensagem: str) -> None:
        """Registra que a conexão caiu e sinaliza à UI para decidir manter/descartar."""
        with self._lock:
            self._precisa_decisao = self._escritor is not None
        self.conexao_perdida.emit(mensagem)
