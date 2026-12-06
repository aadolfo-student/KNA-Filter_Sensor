"""Exceções de domínio do KNA Filter Sensor (mensagens em PT-BR)."""

from __future__ import annotations


class ErroKna(Exception):
    """Base de todos os erros de domínio."""


class ErroProtocolo(ErroKna):
    """Violação do protocolo de framing ou das mensagens."""


class ErroCabecalho(ErroProtocolo):
    """Cabeçalho da fonte ausente ou inválido."""


class ErroLote(ErroProtocolo):
    """Lote de amostras inválido."""


class ErroRede(ErroKna):
    """Falha de conexão TCP."""


class ErroBase(ErroKna):
    """Base de dados inválida, corrompida ou inacessível."""


class ErroNomeBase(ErroBase):
    """Nome de base inválido ou já existente."""


class ErroFiltro(ErroKna):
    """Parâmetros ou coeficientes de filtro inválidos."""


class ErroImportacao(ErroKna):
    """Arquivo externo de base inválido."""


class ErroExportacao(ErroKna):
    """Falha ao exportar uma base."""


class ExportacaoCancelada(ErroExportacao):
    """Exportação cancelada pelo usuário."""


class ImportacaoCancelada(ErroImportacao):
    """Importação cancelada pelo usuário."""


class ErroLimite(ErroKna):
    """Limite de recursos (tamanho, quantidade) atingido."""
