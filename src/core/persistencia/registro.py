"""Listagem, validação de nomes, abertura e exclusão de bases internas."""

from __future__ import annotations

import logging
import shutil
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from core.erros import ErroBase, ErroNomeBase
from core.persistencia.cabecalho import ARQUIVO_CABECALHO, carregar_cabecalho

NOME_DADOS = "dados.sqlite"
NOME_DADOS_TMP = "dados.sqlite.tmp"
PASTA_TEMPORARIOS = ".temporarios"
log = logging.getLogger(__name__)

_PROIBIDOS = set('<>:"/\\|?*\x00')
_RESERVADOS_WINDOWS = {
    "CON", "PRN", "AUX", "NUL",
    *{f"COM{i}" for i in range(1, 10)},
    *{f"LPT{i}" for i in range(1, 10)},
}


@dataclass(frozen=True)
class InfoBase:
    """Resumo de uma base interna exibido no diálogo de abrir/excluir."""

    nome: str
    pasta: Path
    criado_em: str
    taxa_amostragem_hz: float
    n_sensores: int
    n_amostras: int
    tamanho_bytes: int


def _nome_limpo(nome: str) -> str:
    """Remove espaços nas pontas e pontos finais do nome."""
    return nome.strip().rstrip(".").strip()


def validar_nome_base(nome: str) -> str:
    """Valida e normaliza o nome de uma base nova.

    O nome pode ter até 80 caracteres e usar letras, dígitos, espaço, ``_``,
    ``-``, ponto e parênteses. Caracteres proibidos pelo sistema de arquivos
    e nomes reservados do Windows são rejeitados.

    Returns:
        O nome limpo, pronto para uso como diretório.

    Raises:
        ErroNomeBase: Se o nome for vazio, longo demais ou contiver
            caracteres/termos não permitidos.
    """
    if not isinstance(nome, str):
        raise ErroNomeBase("O nome da base deve ser um texto.")
    limpo = _nome_limpo(nome)
    if not limpo:
        raise ErroNomeBase("O nome da base não pode ficar vazio.")
    if len(limpo) > 80:
        raise ErroNomeBase("O nome da base deve ter no máximo 80 caracteres.")
    for caractere in limpo:
        if ord(caractere) < 32 or ord(caractere) == 127:
            raise ErroNomeBase("O nome da base não pode conter caracteres de controle.")
        if caractere in _PROIBIDOS:
            raise ErroNomeBase(
                "O nome da base contém caractere proibido. "
                'Evite < > : " / \\ | ? *.'
            )
        if not (caractere.isalnum() or caractere in " _-.()"):
            raise ErroNomeBase(
                "O nome da base só pode conter letras, dígitos, espaço, "
                "_, -, ponto e parênteses."
            )
    if limpo.split(".")[0].strip().upper() in _RESERVADOS_WINDOWS:
        raise ErroNomeBase("O nome da base é reservado pelo Windows.")
    return limpo


def sanitizar_nome(nome: str) -> str:
    """Sanitiza um nome vindo de arquivo externo para uso como diretório."""
    texto = unicodedata.normalize("NFKC", nome or "").strip()
    caracteres = []
    for caractere in texto:
        if ord(caractere) < 32 or ord(caractere) == 127:
            continue
        if caractere.isalnum() or caractere in " _-.()":
            caracteres.append(caractere)
        else:
            caracteres.append("_")
    limpo = _nome_limpo("".join(caracteres))
    if not limpo:
        limpo = "base_importada"
    limpo = limpo[:80].strip().rstrip(".").strip() or "base_importada"
    if limpo.split(".")[0].strip().upper() in _RESERVADOS_WINDOWS:
        limpo = "_" + limpo
    return limpo


def pasta_base(nome: str, pasta_arquivos: Path) -> Path:
    """Caminho da pasta de uma base dentro de ``arquivos/``."""
    return Path(pasta_arquivos) / nome


def nome_existe(nome: str, pasta_arquivos: Path) -> bool:
    """Verifica se já existe diretório de base com o nome (sem diferenciar caixa)."""
    raiz = Path(pasta_arquivos)
    if not raiz.is_dir():
        return False
    alvo = _nome_limpo(nome).casefold()
    for entrada in raiz.iterdir():
        if entrada.is_dir() and entrada.name.casefold() == alvo:
            return True
    return False


def garantir_nome_livre(nome: str, pasta_arquivos: Path) -> str:
    """Valida o nome e garante que não colide com uma base existente.

    Raises:
        ErroNomeBase: Se o nome for inválido ou já existir.
    """
    limpo = validar_nome_base(nome)
    if nome_existe(limpo, pasta_arquivos):
        raise ErroNomeBase(f"Já existe uma base chamada '{limpo}'.")
    return limpo


def _tamanho_pasta(pasta: Path) -> int:
    """Soma o tamanho dos arquivos diretamente dentro da pasta da base."""
    total = 0
    try:
        for arquivo in pasta.iterdir():
            if arquivo.is_file():
                total += arquivo.stat().st_size
    except OSError:
        log.debug("Falha ao calcular tamanho da base", exc_info=True)
    return total


def listar_bases(pasta_arquivos: Path) -> list[InfoBase]:
    """Varre ``arquivos/`` e devolve as bases válidas, mais recentes primeiro.

    Uma base é válida quando possui ``cabecalho.json`` legível e
    ``dados.sqlite``. Pastas incompletas e ``.temporarios`` são ignoradas.
    """
    raiz = Path(pasta_arquivos)
    if not raiz.is_dir():
        return []
    bases: list[InfoBase] = []
    for entrada in raiz.iterdir():
        if not entrada.is_dir() or entrada.name == PASTA_TEMPORARIOS:
            continue
        try:
            cabecalho = carregar_cabecalho(entrada / ARQUIVO_CABECALHO)
        except ErroBase:
            continue
        if not (entrada / NOME_DADOS).is_file():
            continue
        bases.append(
            InfoBase(
                nome=cabecalho.nome,
                pasta=entrada,
                criado_em=cabecalho.criado_em,
                taxa_amostragem_hz=cabecalho.taxa_amostragem_hz,
                n_sensores=len(cabecalho.sensores),
                n_amostras=cabecalho.n_amostras,
                tamanho_bytes=_tamanho_pasta(entrada),
            )
        )
    bases.sort(key=lambda info: info.criado_em, reverse=True)
    return bases


def abrir_base_info(info: InfoBase) -> tuple[Path, object]:
    """Recarrega o cabeçalho e confirma que o SQLite da base existe.

    Returns:
        ``(pasta, cabecalho)`` da base selecionada.

    Raises:
        ErroBase: Se o cabeçalho for inválido ou ``dados.sqlite`` faltar.
    """
    cabecalho = carregar_cabecalho(info.pasta / ARQUIVO_CABECALHO)
    if not (info.pasta / NOME_DADOS).is_file():
        raise ErroBase(f"A base '{info.nome}' está incompleta.")
    return info.pasta, cabecalho


def excluir_base(nome: str, pasta_arquivos: Path) -> None:
    """Apaga permanentemente a pasta de uma base interna.

    Raises:
        ErroBase: Se a base não existir ou não puder ser removida.
    """
    limpo = validar_nome_base(nome)
    raiz = Path(pasta_arquivos)
    destino = None
    if raiz.is_dir():
        for entrada in raiz.iterdir():
            if entrada.is_dir() and entrada.name.casefold() == limpo.casefold():
                destino = entrada
                break
    if destino is None:
        raise ErroBase(f"A base '{limpo}' não existe.")
    try:
        shutil.rmtree(destino)
    except OSError as exc:
        raise ErroBase(f"Falha ao excluir a base '{limpo}': {exc}") from exc


def limpar_bases_incompletas(pasta_arquivos: Path) -> list[str]:
    """Remove pastas com ``dados.sqlite.tmp`` e sem ``dados.sqlite``."""
    raiz = Path(pasta_arquivos)
    removidas: list[str] = []
    if not raiz.is_dir():
        return removidas
    for entrada in raiz.iterdir():
        if not entrada.is_dir() or entrada.name == PASTA_TEMPORARIOS:
            continue
        if (entrada / NOME_DADOS_TMP).exists() and not (entrada / NOME_DADOS).exists():
            try:
                shutil.rmtree(entrada)
                removidas.append(entrada.name)
            except OSError:
                log.debug("Falha ao remover base incompleta '%s'", entrada, exc_info=True)
    return removidas


def limpar_temporarios(pasta_arquivos: Path) -> None:
    """Remove e recria ``arquivos/.temporarios/`` na inicialização."""
    raiz = Path(pasta_arquivos) / PASTA_TEMPORARIOS
    if raiz.is_dir():
        try:
            shutil.rmtree(raiz)
        except OSError:
            log.debug("Falha ao limpar temporários", exc_info=True)
    raiz.mkdir(parents=True, exist_ok=True)


def mover_base_efemera(pasta_efemera: Path, nome: str, pasta_arquivos: Path) -> Path:
    """Promove uma base efêmera importada a base interna com o nome dado.

    Returns:
        O caminho da pasta definitiva.

    Raises:
        ErroNomeBase: Se o nome for inválido ou já existir.
        ErroBase: Se a movimentação no disco falhar.
    """
    limpo = garantir_nome_livre(nome, pasta_arquivos)
    destino = pasta_base(limpo, pasta_arquivos)
    if destino.exists():
        raise ErroNomeBase(f"Já existe uma base chamada '{limpo}'.")
    try:
        shutil.move(str(pasta_efemera), str(destino))
    except OSError as exc:
        raise ErroBase(f"Falha ao salvar a base '{limpo}': {exc}") from exc
    return destino
