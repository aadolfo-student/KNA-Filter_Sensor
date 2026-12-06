"""Grade de painéis com árvore de divisão (QSplitter) conforme a regra do plano."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from core.modelo import TipoGrafico
from ui.painel_grafico import PainelGrafico


class _Folha:
    """Nó folha da árvore de painéis: contém exatamente um gráfico."""

    def __init__(self, painel: PainelGrafico) -> None:
        self.painel = painel
        self.pai: "_Divisao | None" = None

    @property
    def tipo(self) -> TipoGrafico:
        return self.painel.tipo


class _Divisao:
    """Nó interno da árvore: um ``QSplitter`` com dois filhos."""

    def __init__(
        self,
        splitter: QSplitter,
        primeiro,
        segundo,
        pai: "_Divisao | None",
    ) -> None:
        self.splitter = splitter
        self.primeiro = primeiro
        self.segundo = segundo
        self.pai = pai


class GradePaineis(QWidget):
    """Grade de painéis implementada como árvore binária de ``QSplitter``.

    Ao adicionar, escolhe a folha de maior área (empate pelo canto superior
    esquerdo) e a divide; ao remover, a folha-irmã ocupa o espaço do pai.
    """

    tipo_removido = Signal(object)
    tipo_substituido = Signal(object, object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._raiz = None
        self._por_tipo: dict[TipoGrafico, _Folha] = {}
        self._contador = 0

    # -------------------------------------------------------------- consulta
    @property
    def quantidade(self) -> int:
        """Número de painéis visíveis."""
        return len(self._por_tipo)

    def contem(self, tipo: TipoGrafico) -> bool:
        """Indica se há um painel daquele tipo na grade."""
        return tipo in self._por_tipo

    def painel(self, tipo: TipoGrafico) -> PainelGrafico | None:
        """Devolve o painel do tipo, ou ``None``."""
        folha = self._por_tipo.get(tipo)
        return folha.painel if folha is not None else None

    def paineis(self) -> list[PainelGrafico]:
        """Painéis em ordem de árvore (primeiro filho antes do segundo)."""
        return [folha.painel for folha in self._folhas_em_ordem()]

    def _folhas_em_ordem(self) -> list[_Folha]:
        """Percorre a árvore em profundidade e devolve as folhas em ordem."""
        resultado: list[_Folha] = []

        def visitar(no) -> None:
            if no is None:
                return
            if isinstance(no, _Folha):
                resultado.append(no)
                return
            visitar(no.primeiro)
            visitar(no.segundo)

        visitar(self._raiz)
        return resultado

    # ------------------------------------------------------------- inserção
    def adicionar(self, painel: PainelGrafico) -> None:
        """Insere um painel, dividindo a folha-alvo conforme a regra do plano."""
        folha = _Folha(painel)
        if self._raiz is None:
            self._layout.addWidget(painel)
            self._raiz = folha
            self._por_tipo[painel.tipo] = folha
            self._contador += 1
            painel.show()
            return

        alvo = self._escolher_alvo()
        horizontal = len(self._por_tipo) == 1 or not self._largo(alvo)
        orientacao = Qt.Orientation.Vertical if horizontal else Qt.Orientation.Horizontal
        self._dividir(alvo, folha, orientacao)
        self._por_tipo[painel.tipo] = folha
        self._contador += 1
        painel.show()

    def _largo(self, folha: _Folha) -> bool:
        """Indica se o painel é mais largo que alto."""
        largura = max(1, folha.painel.width())
        altura = max(1, folha.painel.height())
        return largura >= altura

    def _escolher_alvo(self) -> _Folha:
        """Escolhe a folha de maior área; empates pelo canto superior esquerdo."""
        melhor = None
        melhor_chave = None
        for ordem, folha in enumerate(self._folhas_em_ordem()):
            area = max(1, folha.painel.width()) * max(1, folha.painel.height())
            ponto: QPoint = folha.painel.mapTo(self, QPoint(0, 0))
            chave = (-area, ponto.y(), ponto.x(), ordem)
            if melhor_chave is None or chave < melhor_chave:
                melhor_chave = chave
                melhor = folha
        assert melhor is not None
        return melhor

    def _dividir(self, alvo: _Folha, nova: _Folha, orientacao: Qt.Orientation) -> None:
        """Substitui a folha-alvo por um splitter com ela e o novo painel."""
        splitter = QSplitter(orientacao)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(4)

        container = alvo.painel.parentWidget()
        if isinstance(container, QSplitter):
            indice = container.indexOf(alvo.painel)
            container.insertWidget(indice, splitter)
        elif container is self:
            indice = self._layout.indexOf(alvo.painel)
            self._layout.removeWidget(alvo.painel)
            self._layout.insertWidget(indice, splitter)
        else:
            raise RuntimeError("Painel-alvo não pertence à grade.")

        splitter.addWidget(alvo.painel)
        splitter.addWidget(nova.painel)
        splitter.setSizes([1, 1])

        divisao = _Divisao(splitter, alvo, nova, alvo.pai)
        alvo.pai = divisao
        nova.pai = divisao
        if divisao.pai is None:
            self._raiz = divisao
        else:
            self._substituir_filho(divisao.pai, alvo, divisao)

    @staticmethod
    def _substituir_filho(divisao: _Divisao, antigo, novo) -> None:
        if divisao.primeiro is antigo:
            divisao.primeiro = novo
        elif divisao.segundo is antigo:
            divisao.segundo = novo
        else:
            raise RuntimeError("Árvore de painéis inconsistente.")

    # --------------------------------------------------------------- remoção
    def remover(self, tipo: TipoGrafico) -> bool:
        """Remove o painel do tipo e faz a folha-irmã ocupar o espaço do pai.

        Returns:
            ``True`` se o painel existia e foi removido.
        """
        folha = self._por_tipo.pop(tipo, None)
        if folha is None:
            return False
        painel = folha.painel
        if folha.pai is None:
            self._layout.removeWidget(painel)
            self._raiz = None
            painel.setParent(None)
            painel.deleteLater()
            self.tipo_removido.emit(tipo)
            return True

        divisao = folha.pai
        irmao = divisao.segundo if divisao.primeiro is folha else divisao.primeiro
        irmao_painel = self._widget_de(irmao)
        splitter = divisao.splitter
        irmao_painel.setParent(None)

        container = splitter.parentWidget()
        if isinstance(container, QSplitter):
            indice = container.indexOf(splitter)
            container.insertWidget(indice, irmao_painel)
        elif container is self:
            indice = self._layout.indexOf(splitter)
            self._layout.removeWidget(splitter)
            self._layout.insertWidget(indice, irmao_painel)
        else:
            raise RuntimeError("Splitter não pertence à grade.")

        irmao.pai = divisao.pai
        if divisao.pai is None:
            self._raiz = irmao
        else:
            self._substituir_filho(divisao.pai, divisao, irmao)
        irmao_painel.show()
        painel.setParent(None)
        painel.deleteLater()
        splitter.deleteLater()
        self.tipo_removido.emit(tipo)
        return True

    @staticmethod
    def _widget_de(no):
        return no.painel if isinstance(no, _Folha) else no.splitter

    # ----------------------------------------------------------- substituição
    def substituir_superior_esquerdo(self, painel: PainelGrafico) -> TipoGrafico | None:
        """Substitui o painel do canto superior esquerdo (salvaguarda de 6 painéis).

        Returns:
            O tipo do painel removido, ou ``None`` se a grade estiver vazia.
        """
        folhas = self._folhas_em_ordem()
        if not folhas:
            return None
        folha = folhas[0]
        antigo = folha.painel
        tipo_antigo = antigo.tipo
        container = antigo.parentWidget()
        if isinstance(container, QSplitter):
            indice = container.indexOf(antigo)
            container.replaceWidget(indice, painel)
        elif container is self:
            self._layout.replaceWidget(antigo, painel)
        else:
            return None
        antigo.setParent(None)
        antigo.deleteLater()
        self._por_tipo.pop(tipo_antigo, None)
        folha.painel = painel
        self._por_tipo[painel.tipo] = folha
        painel.show()
        self.tipo_substituido.emit(tipo_antigo, painel.tipo)
        return tipo_antigo

    # ----------------------------------------------------------------- limpeza
    def limpar(self) -> None:
        """Remove todos os painéis da grade."""
        for tipo in list(self._por_tipo):
            self.remover(tipo)
