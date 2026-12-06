"""Ciclo de vida da sessão: base ativa, conexão, cadeias e arquivos."""

from __future__ import annotations

import ipaddress
import logging
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from core.erros import ErroBase, ErroKna, ErroNomeBase, ErroRede
from core.filtros.cadeia import ConjuntoFiltros
from core.modelo import Base, CadeiaFiltros, EstadoColeta
from core.persistencia.cabecalho import salvar_cabecalho
from core.persistencia.importacao import importar_base_json
from core.persistencia.registro import (
    InfoBase,
    abrir_base_info,
    excluir_base as excluir_pasta_base,
    limpar_bases_incompletas,
    limpar_temporarios,
    mover_base_efemera,
    sanitizar_nome,
)
from core.persistencia.repositorio import LeitorSQLite
from infra import caminhos
from servicos.coleta import ColetaWorker

log = logging.getLogger(__name__)


class SessaoColeta(QObject):
    """Orquestra o ciclo de vida da base ativa e da conexão TCP.

    Mantém o estado de coleta, o worker ativo, a base aberta, o leitor
    somente leitura e as cadeias de filtros em memória. A UI apenas reage aos
    sinais e delega ações a este serviço.
    """

    estado_alterado = Signal(object)
    base_alterada = Signal(object)
    cadeias_alteradas = Signal()
    erro = Signal(str)
    aviso = Signal(str)
    aviso_tamanho = Signal(int)
    decisao_solicitada = Signal(str)
    cabecalho_fonte_recebido = Signal(object)
    coleta_finalizada = Signal(bool, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.pasta_arquivos = caminhos.pasta_arquivos()
        self.pasta_temporarios = caminhos.pasta_temporarios()
        caminhos.garantir_pastas()
        self._estado = EstadoColeta.DESCONECTADO
        self._worker: ColetaWorker | None = None
        self._base: Base | None = None
        self._leitor: LeitorSQLite | None = None
        self._cadeias: dict[str, CadeiaFiltros] = {}
        self._aguardando_decisao = False

    # ---------------------------------------------------------------- estado
    @property
    def estado(self) -> EstadoColeta:
        """Estado atual do ciclo de coleta."""
        return self._estado

    @property
    def base(self) -> Base | None:
        """Base ativa (em coleta, aberta do disco ou importada)."""
        return self._base

    @property
    def leitor(self) -> LeitorSQLite | None:
        """Conexão somente leitura da base ativa, quando disponível."""
        return self._leitor

    @property
    def worker(self) -> ColetaWorker | None:
        """Worker de coleta em execução, ou ``None``."""
        return self._worker

    @property
    def coletando(self) -> bool:
        """Indica se há uma sessão de coleta em andamento ou em finalização."""
        return self._estado in {
            EstadoColeta.AGUARDANDO_CABECALHO,
            EstadoColeta.AGUARDANDO_NOME,
            EstadoColeta.COLETANDO,
            EstadoColeta.FINALIZANDO,
        }

    def _definir_estado(self, estado: EstadoColeta) -> None:
        """Atualiza o estado e emite ``estado_alterado`` apenas quando muda."""
        if estado is self._estado:
            return
        self._estado = estado
        self.estado_alterado.emit(estado)

    @property
    def cadeias(self) -> dict[str, CadeiaFiltros]:
        """Cadeias de filtros por nome de sensor (apenas em memória)."""
        return self._cadeias

    def cadeia(self, sensor: str) -> CadeiaFiltros | None:
        """Devolve a cadeia do sensor, ou ``None`` se ele não existir."""
        return self._cadeias.get(sensor)

    def _reconstruir_cadeias(self) -> None:
        """Recria cadeias vazias para todos os sensores da base ativa."""
        self._cadeias = {}
        if self._base is not None:
            for sensor in self._base.cabecalho.sensores:
                self._cadeias[sensor.nome] = CadeiaFiltros(sensor.nome)
        self.cadeias_alteradas.emit()

    # ------------------------------------------------------------ inicialização
    def limpar_na_inicializacao(self) -> None:
        """Descarta temporários e bases incompletas deixadas por execuções anteriores."""
        limpar_temporarios(self.pasta_arquivos)
        removidas = limpar_bases_incompletas(self.pasta_arquivos)
        if removidas:
            log.info("Bases incompletas removidas: %s", ", ".join(removidas))

    # --------------------------------------------------------------- conexão
    @staticmethod
    def validar_endereco(ip: str, porta_texto: str) -> tuple[str, int]:
        """Valida IP (IPv4/IPv6) e porta (1–65535) informados na barra.

        Raises:
            ErroRede: Se o IP ou a porta forem inválidos.
        """
        try:
            endereco = ipaddress.ip_address(ip.strip())
        except ValueError as exc:
            raise ErroRede("Endereço IP inválido.") from exc
        try:
            porta = int(porta_texto.strip())
        except (TypeError, ValueError) as exc:
            raise ErroRede("Porta inválida: informe um inteiro entre 1 e 65535.") from exc
        if not 1 <= porta <= 65535:
            raise ErroRede("Porta inválida: informe um inteiro entre 1 e 65535.")
        return str(endereco), porta

    def conectar(self, ip: str, porta_texto: str) -> None:
        """Cria o worker de coleta para o endereço informado e o inicia.

        Raises:
            ErroRede: Se já houver conexão ativa ou o endereço for inválido.
        """
        if self._worker is not None:
            raise ErroRede("Já existe uma conexão ou coleta em andamento.")
        endereco, porta = self.validar_endereco(ip, porta_texto)
        self._fechar_base_sem_worker()
        self._worker = ColetaWorker(endereco, porta, self.pasta_arquivos)
        worker = self._worker
        worker.cabecalho_recebido.connect(self._ao_cabecalho)
        worker.base_iniciada.connect(self._ao_base_iniciada)
        worker.erro.connect(self._ao_erro)
        worker.erro_protocolo.connect(self._ao_erro_protocolo)
        worker.conexao_perdida.connect(self._ao_conexao_perdida)
        worker.falha_configuracao.connect(self._ao_falha_configuracao)
        worker.aviso_tamanho.connect(self.aviso_tamanho.emit)
        worker.limite_atingido.connect(self._ao_limite_atingido)
        worker.finalizado.connect(self._ao_finalizado)
        self._definir_estado(EstadoColeta.CONECTANDO)
        worker.start()

    def configurar_base(self, nome: str, unidades: dict[str, str]) -> None:
        """Envia ao worker o nome e as unidades escolhidos pelo usuário.

        Raises:
            ErroRede: Se não houver worker ativo.
        """
        if self._worker is None:
            raise ErroRede("Nenhuma conexão ativa para configurar a base.")
        self._worker.configurar_base(nome, unidades)

    def _ao_cabecalho(self, fonte) -> None:
        """Reage ao cabeçalho válido: aguarda nome/unidades do usuário."""
        self._definir_estado(EstadoColeta.AGUARDANDO_NOME)
        self.cabecalho_fonte_recebido.emit(fonte)

    def _ao_base_iniciada(self, cabecalho) -> None:
        """Publica a base recém-criada e entra no estado ``Coletando``."""
        if self._worker is None:
            return
        pasta = self._worker.pasta_base
        if pasta is None:
            return
        self._base = Base(
            nome=cabecalho.nome,
            pasta=Path(pasta),
            cabecalho=cabecalho,
            efemera=False,
        )
        self._reconstruir_cadeias()
        self._definir_estado(EstadoColeta.COLETANDO)
        self.base_alterada.emit(self._base)

    def _ao_falha_configuracao(self, mensagem: str) -> None:
        """Propaga a falha ao criar a base e volta a aguardar nome."""
        self.erro.emit(mensagem)
        self._definir_estado(EstadoColeta.AGUARDANDO_NOME)

    def _ao_erro(self, mensagem: str) -> None:
        """Propaga um erro genérico do worker para a UI."""
        log.error("Erro na coleta: %s", mensagem)
        self.erro.emit(mensagem)

    def _ao_erro_protocolo(self, mensagem: str) -> None:
        """Propaga erro de protocolo e, se já há base, pergunta manter/descartar."""
        log.error("Erro de protocolo: %s", mensagem)
        self.erro.emit(mensagem)
        if self._worker is not None and self._worker.cabecalho_base is not None:
            self._aguardando_decisao = True
            self._definir_estado(EstadoColeta.FINALIZANDO)
            self.decisao_solicitada.emit(mensagem)

    def _ao_conexao_perdida(self, mensagem: str) -> None:
        """Trata o fechamento inesperado do socket (manter/descartar a base)."""
        log.warning("Conexão perdida: %s", mensagem)
        if self._worker is not None and self._worker.cabecalho_base is not None:
            self._aguardando_decisao = True
            self._definir_estado(EstadoColeta.FINALIZANDO)
            self.decisao_solicitada.emit(mensagem)
        else:
            self._definir_estado(EstadoColeta.FINALIZANDO)

    def _ao_limite_atingido(self) -> None:
        """Avisa que a base atingiu 2 GiB e inicia a finalização."""
        self.aviso.emit(
            "A base atingiu 2 GiB; a coleta foi interrompida e será finalizada."
        )
        self._definir_estado(EstadoColeta.FINALIZANDO)

    def responder_decisao(self, manter: bool) -> None:
        """Encaminha ao worker a escolha de manter ou descartar os dados."""
        if self._worker is not None:
            self._aguardando_decisao = False
            self._worker.definir_decisao(manter)
            self._definir_estado(EstadoColeta.FINALIZANDO)

    def desconectar(self, manter: bool = True, esperar: bool = True) -> None:
        """Encerra a coleta, opcionalmente aguardando o fim da thread.

        Args:
            manter: Se ``True``, finaliza e mantém a base; se ``False``,
                descarta os dados coletados.
            esperar: Se ``True``, bloqueia até o worker terminar (com timeout).
        """
        worker = self._worker
        if worker is None:
            self._fechar_base_sem_worker()
            return
        self._definir_estado(EstadoColeta.FINALIZANDO)
        worker.solicitar_parada(manter)
        if esperar:
            worker.wait(10_000)
        if not worker.isRunning():
            self._ao_finalizado(manter, worker.total_coletado if manter else 0)
        else:
            log.warning("Worker de coleta ainda em execução após solicitação de parada.")

    def _ao_finalizado(self, manteve: bool, total: int) -> None:
        """Libera o worker e abre (ou fecha) a base conforme a decisão."""
        if self._worker is None:
            return
        worker = self._worker
        self._worker = None
        if worker is not None:
            if worker.isRunning():
                worker.wait(1000)
            worker.deleteLater()
        if manteve and worker is not None:
            pasta = worker.pasta_base
            cabecalho = worker.cabecalho_base
            if (
                pasta is not None
                and cabecalho is not None
                and (Path(pasta) / "dados.sqlite").is_file()
            ):
                cabecalho.n_amostras = total
                self._fechar_leitor()
                try:
                    self._base = Base(
                        nome=cabecalho.nome,
                        pasta=Path(pasta),
                        cabecalho=cabecalho,
                        efemera=False,
                    )
                    self._leitor = LeitorSQLite(
                        self._base.pasta, self._base.cabecalho
                    )
                except ErroKna as exc:
                    log.exception("Falha ao abrir a base finalizada")
                    self.erro.emit(str(exc))
                    self._base = None
            else:
                self._base = None
        else:
            self._fechar_leitor()
            self._base = None
        if self._base is None:
            self._cadeias = {}
        self._definir_estado(EstadoColeta.DESCONECTADO)
        self.base_alterada.emit(self._base)
        self.coleta_finalizada.emit(manteve, total)

    # ---------------------------------------------------------------- bases
    def listar_bases(self) -> list[InfoBase]:
        """Lista as bases internas válidas em ``arquivos/``."""
        from core.persistencia.registro import listar_bases

        return listar_bases(self.pasta_arquivos)

    def _fechar_leitor(self) -> None:
        """Fecha a conexão de leitura, se estiver aberta."""
        if self._leitor is not None:
            self._leitor.fechar()
            self._leitor = None

    def _fechar_base_sem_worker(self) -> None:
        """Fecha a base ativa e remove a pasta se ela for efêmera."""
        self._fechar_leitor()
        base = self._base
        self._base = None
        if base is not None and base.efemera:
            shutil.rmtree(base.pasta, ignore_errors=True)
        self._reconstruir_cadeias()
        self.base_alterada.emit(None)

    def abrir_base_interna(self, info: InfoBase) -> Base:
        """Abre uma base já salva em ``arquivos/`` para análise.

        Raises:
            ErroBase: Se houver coleta em andamento ou a base estiver
                incompleta.
        """
        if self._worker is not None:
            raise ErroBase("Desconecte a fonte antes de abrir outra base.")
        pasta, cabecalho = abrir_base_info(info)
        self._fechar_base_sem_worker()
        leitor = LeitorSQLite(pasta, cabecalho)
        self._base = Base(
            nome=cabecalho.nome,
            pasta=Path(pasta),
            cabecalho=cabecalho,
            efemera=False,
        )
        self._leitor = leitor
        self._reconstruir_cadeias()
        self._definir_estado(EstadoColeta.DESCONECTADO)
        self.base_alterada.emit(self._base)
        return self._base

    def abrir_base_importada(self, base: Base) -> Base:
        """Abre uma base efêmera recém-importada para análise.

        Raises:
            ErroBase: Se houver coleta em andamento.
        """
        if self._worker is not None:
            raise ErroBase("Desconecte a fonte antes de importar uma base.")
        self._fechar_base_sem_worker()
        leitor = LeitorSQLite(base.pasta, base.cabecalho)
        self._base = base
        self._leitor = leitor
        self._reconstruir_cadeias()
        self._definir_estado(EstadoColeta.DESCONECTADO)
        self.base_alterada.emit(base)
        return base

    def salvar_base_importada(self, nome: str) -> Base:
        """Move a base efêmera para ``arquivos/<nome>`` e a torna interna.

        Raises:
            ErroBase: Se a base ativa não for uma importação não salva ou a
                movimentação falhar.
        """
        if self._base is None or not self._base.efemera:
            raise ErroBase("A base ativa não é uma importação não salva.")
        destino = mover_base_efemera(self._base.pasta, nome, self.pasta_arquivos)
        cabecalho = self._base.cabecalho
        cabecalho.nome = destino.name
        salvar_cabecalho(destino / "cabecalho.json", cabecalho)
        self._fechar_leitor()
        self._base = Base(
            nome=cabecalho.nome,
            pasta=destino,
            cabecalho=cabecalho,
            efemera=False,
        )
        self._leitor = LeitorSQLite(destino, cabecalho)
        self.base_alterada.emit(self._base)
        return self._base

    def excluir_base(self, nome: str) -> None:
        """Exclui permanentemente uma base interna (não pode ser a base aberta).

        Raises:
            ErroBase: Se a base estiver aberta ou não existir.
        """
        if self._base is not None and self._base.nome.casefold() == nome.strip().casefold():
            raise ErroBase("Não é possível excluir a base que está aberta.")
        excluir_pasta_base(nome, self.pasta_arquivos)
        log.info("Base '%s' excluída.", nome)

    def fechar_base(self) -> None:
        """Fecha a base ativa (descartando-a se for efêmera).

        Raises:
            ErroBase: Se houver coleta em andamento.
        """
        if self._worker is not None:
            raise ErroBase("Desconecte a fonte antes de fechar a base.")
        self._fechar_base_sem_worker()
        self._definir_estado(EstadoColeta.DESCONECTADO)

    # -------------------------------------------------------------- filtros
    def aplicar_conjunto_filtros(
        self, conjunto: ConjuntoFiltros, mapeamento: dict[str, str | None]
    ) -> None:
        """Substitui cadeias dos sensores mapeados pelas cadeias importadas.

        Args:
            conjunto: Conjunto lido do JSON de filtros.
            mapeamento: ``sensor_do_arquivo -> sensor_da_base``; ``None``
                descarta aquela cadeia.
        """
        for nome_arquivo, nome_base in mapeamento.items():
            if nome_base is None:
                continue
            cadeia = self._cadeias.get(nome_base)
            if cadeia is None:
                continue
            origem = next(
                (c for c in conjunto.cadeias if c.sensor == nome_arquivo), None
            )
            if origem is None:
                continue
            cadeia.camadas = [camada.copiar() for camada in origem.camadas]
        self.cadeias_alteradas.emit()

    def cadeias_para_exportar(self) -> list[CadeiaFiltros]:
        """Devolve todas as cadeias da base ativa para exportação."""
        return list(self._cadeias.values())

    def importar_arquivo_base(
        self, caminho: Path, progresso=None, cancelado=None
    ) -> Base:
        """Importa um JSON externo em uma base efêmera (executado em thread)."""
        return importar_base_json(
            caminho, self.pasta_temporarios, progresso=progresso, cancelado=cancelado
        )

    def novo_nome_importacao(self, desejado: str) -> str:
        """Sanitiza um nome vindo do arquivo importado para sugerir ao usuário."""
        return sanitizar_nome(desejado)
