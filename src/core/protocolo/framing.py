"""Acumulador de bytes e separação de mensagens pelo delimitador ``\\n\\n``."""

from __future__ import annotations

import json

from core.erros import ErroProtocolo
from infra.constantes import TAMANHO_MAX_CABECALHO_BYTES

DELIMITADOR = b"\n\n"


class AcumuladorMensagens:
    """Acumula bytes e devolve mensagens JSON delimitadas.

    Se o trecho delimitado ainda não for JSON válido, o acumulador não o descarta:
    procura o próximo delimitador e, se nenhum candidato for válido, aguarda mais
    bytes. Isso protege contra ``\\n\\n`` acidental dentro de JSON identado.
    """

    def __init__(self, tamanho_max: int = TAMANHO_MAX_CABECALHO_BYTES) -> None:
        self._buffer = bytearray()
        self._tamanho_max = tamanho_max

    @property
    def tamanho(self) -> int:
        """Quantidade de bytes atualmente acumulados e ainda não consumidos."""
        return len(self._buffer)

    def definir_limite(self, tamanho_max: int) -> None:
        """Define o tamanho máximo do acumulador entre mensagens.

        Chamado ao passar do cabeçalho para os lotes, cujo limite é maior.
        """
        self._tamanho_max = tamanho_max

    def reiniciar(self) -> None:
        """Descarta todo o conteúdo acumulado (ex.: ao encerrar a conexão)."""
        self._buffer.clear()

    def alimentar(self, dados: bytes) -> None:
        """Acrescenta um bloco de bytes lido do socket ao acumulador."""
        if dados:
            self._buffer.extend(dados)

    def proxima(self) -> str | None:
        """Extrai a próxima mensagem JSON completa, se já existir.

        Remove do buffer o trecho consumido, inclusive o delimitador.

        Returns:
            O texto JSON (sem espaços nas pontas) ou ``None`` se ainda não há
            um trecho delimitado que seja JSON válido.

        Raises:
            ErroProtocolo: Se o acumulador ultrapassar o tamanho máximo sem
                encontrar um delimitador válido.
        """
        inicio = 0
        while True:
            indice = self._buffer.find(DELIMITADOR, inicio)
            if indice < 0:
                if len(self._buffer) > self._tamanho_max:
                    raise ErroProtocolo(
                        "Mensagem excedeu o tamanho máximo permitido pelo protocolo."
                    )
                return None
            trecho = bytes(self._buffer[:indice])
            try:
                texto = trecho.decode("utf-8").strip()
            except UnicodeDecodeError:
                inicio = indice + len(DELIMITADOR)
                continue
            if texto:
                try:
                    json.loads(texto)
                except json.JSONDecodeError:
                    inicio = indice + len(DELIMITADOR)
                    continue
            del self._buffer[: indice + len(DELIMITADOR)]
            if texto:
                return texto
            inicio = 0
