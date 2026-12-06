"""Cascata resultante: H(z), equação de diferença, impulso e estabilidade."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np
from scipy import signal

from core.erros import ErroFiltro, ErroImportacao
from core.modelo import CadeiaFiltros, CamadaFiltro, TipoFiltro
from infra.constantes import (
    FFT_PONTOS_RESPOSTA,
    IMPULSO_DECAIMENTO_AMOSTRAS,
    IMPULSO_LIMIAR_RELATIVO,
    IMPULSO_MAX_AMOSTRAS,
    IMPULSO_MIN_AMOSTRAS,
    TOLERANCIA_ESTABILIDADE,
    VERSAO_SCHEMA,
)
from core.filtros.catalogo import ALGORITMOS, obter_meta
from core.filtros.projeto import garantir_coeficientes, normalizar_b_a, projetar
from core.filtros.streaming import ProcessadorCadeia


@dataclass(frozen=True)
class Estabilidade:
    """Veredito BIBO da cadeia e seus polos.

    Attributes:
        estavel: ``True`` quando ``max(|polo|) < 1 - TOLERANCIA_ESTABILIDADE``.
        maior_polo: Maior magnitude de polo (0 quando não há polos).
        polos: Polos da função de transferência combinada.
        texto: Frase pronta em PT-BR para exibição na interface.
    """

    estavel: bool
    maior_polo: float
    polos: tuple[complex, ...]
    texto: str


@dataclass(frozen=True)
class RespostaImpulso:
    """Resposta ao impulso calculada pela mesma recorrência do streaming.

    Attributes:
        valores: Amostras ``h[n]`` até a convergência ou o limite.
        divergiu: ``True`` se a resposta não decaiu ou gerou ``inf``/``NaN``.
        mensagem: Aviso para a UI quando ``divergiu`` é verdadeiro.
    """

    valores: np.ndarray
    divergiu: bool
    mensagem: str | None = None


@dataclass(frozen=True)
class RespostaFrequencia:
    """Magnitude de ``H(e^{jω})`` em dB, amostrada de 0 a ``fs/2``."""

    frequencias_hz: np.ndarray
    magnitude_db: np.ndarray


@dataclass
class ConjuntoFiltros:
    """Conjunto de cadeias exportado/importado em um único JSON de filtros."""

    taxa_amostragem_hz: float
    cadeias: list[CadeiaFiltros] = field(default_factory=list)


def camadas_lineares(cadeia: CadeiaFiltros) -> list[CamadaFiltro]:
    """Devolve as camadas que participam dos cálculos lineares (sem mediana)."""
    return [camada for camada in cadeia.camadas if camada.algoritmo != "mediana"]


def tf_da_camada(
    camada: CamadaFiltro, fs: float | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Converte uma camada linear em ``(b, a)`` normalizados.

    Coeficientes SOS são convertidos com ``scipy.signal.sos2tf``. Se a camada
    ainda não tem coeficientes e ``fs`` é fornecida, o projeto é feito antes.

    Raises:
        ErroFiltro: Para a mediana, camada sem coeficientes ou formato
            desconhecido.
    """
    if camada.algoritmo == "mediana":
        raise ErroFiltro("A mediana não é um sistema linear.")
    if not isinstance(camada.coeficientes, dict):
        if fs is None:
            raise ErroFiltro(
                f"O filtro '{camada.algoritmo}' ainda não possui coeficientes."
            )
        camada.coeficientes = projetar(camada, fs)
    coeficientes = camada.coeficientes
    formato = coeficientes.get("formato")
    if formato == "sos":
        b, a = signal.sos2tf(np.asarray(coeficientes.get("sos"), dtype=np.float64))
        return normalizar_b_a(b, a)
    if formato == "tf":
        return normalizar_b_a(coeficientes.get("b"), coeficientes.get("a"))
    raise ErroFiltro(
        f"O filtro '{camada.algoritmo}' não possui coeficientes lineares válidos."
    )


def coeficientes_combinados(
    cadeia: CadeiaFiltros, fs: float | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Multiplica os polinômios das camadas lineares da cascata.

    Returns:
        ``(B, A)`` normalizados por ``A[0]``, representando
        ``H(z) = B(z)/A(z)``.

    Raises:
        ErroFiltro: Se não houver camada linear ou alguma camada não tiver
            coeficientes lineares válidos.
    """
    lineares = camadas_lineares(cadeia)
    if not lineares:
        raise ErroFiltro("Não há filtros lineares na cadeia.")
    b_total = np.array([1.0], dtype=np.float64)
    a_total = np.array([1.0], dtype=np.float64)
    for camada in lineares:
        b, a = tf_da_camada(camada, fs)
        b_total = np.polymul(b_total, b)
        a_total = np.polymul(a_total, a)
    return normalizar_b_a(b_total, a_total)


def polos_cadeia(cadeia: CadeiaFiltros, fs: float | None = None) -> np.ndarray:
    """Calcula as raízes do denominador combinado (polos de ``H(z)``)."""
    _, a = coeficientes_combinados(cadeia, fs)
    if a.size <= 1:
        return np.empty(0, dtype=np.complex128)
    return np.roots(a)


def zeros_cadeia(cadeia: CadeiaFiltros, fs: float | None = None) -> np.ndarray:
    """Calcula as raízes do numerador combinado (zeros de ``H(z)``)."""
    b, _ = coeficientes_combinados(cadeia, fs)
    if b.size <= 1:
        return np.empty(0, dtype=np.complex128)
    return np.roots(b)


def _texto_estabilidade(estavel: bool, maior: float) -> str:
    """Monta a frase de veredito exibida junto ao impulso/polos."""
    if estavel:
        return f"Estável (BIBO) — maior polo: {maior:.6g}"
    return f"Instável — maior polo: {maior:.6g}"


def avaliar_estabilidade(polos: np.ndarray) -> Estabilidade:
    """Classifica a cadeia como estável/instável a partir dos polos.

    Um sistema é considerado estável (BIBO) quando todos os polos estão
    estritamente dentro do círculo unitário, com a tolerância configurada.
    """
    if polos.size == 0:
        return Estabilidade(True, 0.0, (), _texto_estabilidade(True, 0.0))
    maior = float(np.max(np.abs(polos)))
    estavel = maior < 1.0 - TOLERANCIA_ESTABILIDADE
    return Estabilidade(
        estavel=estavel,
        maior_polo=maior,
        polos=tuple(complex(p) for p in polos),
        texto=_texto_estabilidade(estavel, maior),
    )


def estabilidade_cadeia(
    cadeia: CadeiaFiltros, fs: float | None = None
) -> Estabilidade:
    """Atalho para calcular polos e avaliar a estabilidade da cadeia."""
    return avaliar_estabilidade(polos_cadeia(cadeia, fs))


def _comprimento_fir(cadeia: CadeiaFiltros, fs: float | None) -> int | None:
    """Comprimento exato da resposta ao impulso para cadeias só FIR.

    Devolve ``None`` quando há qualquer camada IIR, pois nesse caso o
    comprimento é determinado pela convergência.
    """
    lineares = camadas_lineares(cadeia)
    if not lineares:
        return None
    if any(camada.algoritmo != "media_movel" for camada in lineares):
        return None
    total = 0
    for camada in lineares:
        b, _ = tf_da_camada(camada, fs)
        total += b.size
    return max(1, total - (len(lineares) - 1))


def resposta_impulso(
    cadeia: CadeiaFiltros,
    fs: float | None = None,
    limite: int = IMPULSO_MAX_AMOSTRAS,
) -> RespostaImpulso:
    """Calcula ``h[n]`` alimentando um impulso unitário na cadeia linear.

    Cadeias apenas FIR usam o comprimento exato; cadeias com IIR crescem até
    o decaimento relativo ou até ``limite`` amostras. A mediana é ignorada
    (cadeia linear equivalente).

    Raises:
        ErroFiltro: Se não houver camada linear.
    """
    lineares = camadas_lineares(cadeia)
    if not lineares:
        raise ErroFiltro("Não há filtros lineares na cadeia.")

    processador = ProcessadorCadeia(lineares)
    comprimento_fir = _comprimento_fir(cadeia, fs)
    if comprimento_fir is not None:
        valores = np.empty(comprimento_fir, dtype=np.float64)
        for indice in range(comprimento_fir):
            entrada = 1.0 if indice == 0 else 0.0
            valores[indice] = processador.processar_amostra(entrada)
        return RespostaImpulso(valores, divergiu=False)

    limite = max(IMPULSO_MIN_AMOSTRAS, int(limite))
    valores: list[float] = []
    maior = 0.0
    divergiu = False
    convergiu = False
    for indice in range(limite):
        entrada = 1.0 if indice == 0 else 0.0
        amostra = processador.processar_amostra(entrada)
        if not math.isfinite(amostra):
            divergiu = True
            break
        valores.append(amostra)
        maior = max(maior, abs(amostra))
        if indice + 1 >= IMPULSO_MIN_AMOSTRAS and maior > 0.0:
            janela = valores[-IMPULSO_DECAIMENTO_AMOSTRAS:]
            if all(abs(valor) < IMPULSO_LIMIAR_RELATIVO * maior for valor in janela):
                convergiu = True
                break
        elif indice + 1 >= IMPULSO_MIN_AMOSTRAS and maior == 0.0:
            convergiu = True
            break
    if not convergiu and not divergiu and len(valores) >= limite:
        divergiu = True
    mensagem = None
    if divergiu:
        mensagem = (
            "resposta divergiu: o filtro é instável ou tem decaimento muito lento"
        )
    return RespostaImpulso(np.asarray(valores, dtype=np.float64), divergiu, mensagem)


def resposta_frequencia(
    cadeia: CadeiaFiltros,
    fs: float,
    worN: int = FFT_PONTOS_RESPOSTA,
) -> RespostaFrequencia:
    """Calcula ``20*log10(|H|)`` da cadeia linear em ``worN`` pontos."""
    b, a = coeficientes_combinados(cadeia, fs)
    frequencias, resposta = signal.freqz(b, a, worN=worN, fs=fs)
    with np.errstate(divide="ignore"):
        magnitude = 20.0 * np.log10(np.abs(resposta))
    return RespostaFrequencia(
        frequencias_hz=np.asarray(frequencias, dtype=np.float64),
        magnitude_db=np.asarray(magnitude, dtype=np.float64),
    )


def equacao_diferenca(cadeia: CadeiaFiltros, fs: float | None = None) -> str:
    """Monta a equação de diferença da cadeia linear em forma de soma.

    O texto segue ``y[n] = Σ b_k·x[n-k] − Σ a_k·y[n-k]`` com ``a0 = 1`` e
    coeficientes formatados com 6 dígitos significativos.
    """
    b, a = coeficientes_combinados(cadeia, fs)

    def termos(coeficientes, nome, sinal_inicial: float = 1.0) -> str:
        partes: list[str] = []
        for indice, coeficiente in enumerate(coeficientes):
            valor = float(coeficiente) * sinal_inicial
            if abs(valor) < 1e-15:
                continue
            modulo = abs(valor)
            fator = "" if abs(modulo - 1.0) < 1e-12 else f"{modulo:.6g}·"
            termo = f"{fator}{nome}[n" + ("]" if indice == 0 else f"-{indice}]")
            if not partes:
                partes.append(("-" if valor < 0 else "") + termo)
            else:
                partes.append((" + " if valor > 0 else " - ") + termo)
        return "".join(partes)

    lado_direito = termos(b, "x")
    if not lado_direito:
        lado_direito = "0"
    lado_esquerdo = termos(a[1:], "y", sinal_inicial=-1.0) if a.size > 1 else ""
    return f"y[n] = {lado_direito}{lado_esquerdo}\n\na0 = 1"


def _formatar_numero(valor: float) -> str:
    """Formata um número com 6 dígitos significativos."""
    return f"{valor:.6g}"


def _formatar_complexo(valor: complex) -> str:
    """Formata um número complexo no padrão ``a + bj``, omitindo partes nulas."""
    real = 0.0 if abs(valor.real) < 1e-12 else valor.real
    imag = 0.0 if abs(valor.imag) < 1e-12 else valor.imag
    if imag == 0.0:
        return _formatar_numero(real)
    sinal = "+" if imag >= 0 else "-"
    return f"{_formatar_numero(real)} {sinal} {_formatar_numero(abs(imag))}j"


def fatorar_cadeia(cadeia: CadeiaFiltros, fs: float | None = None) -> str:
    """Forma fatorada e raízes, usando ``sympy`` para a expressão simbólica.

    Returns:
        Texto com ``H(z)`` fatorada, a lista de zeros e a lista de polos.
    """
    import sympy as sp

    b, a = coeficientes_combinados(cadeia, fs)
    zeros = zeros_cadeia(cadeia, fs)
    polos = polos_cadeia(cadeia, fs)
    simbolo = sp.symbols("z")
    ganho = sp.Float(float(b[0] / a[0]))

    fatores_numerador = [
        sp.Add(
            sp.Integer(1),
            sp.Mul(sp.Integer(-1), sp.sympify(complex(valor)) / simbolo),
            evaluate=False,
        )
        for valor in zeros
    ]
    fatores_denominador = [
        sp.Add(
            sp.Integer(1),
            sp.Mul(sp.Integer(-1), sp.sympify(complex(valor)) / simbolo),
            evaluate=False,
        )
        for valor in polos
    ]
    numerador = sp.Mul(ganho, *fatores_numerador, evaluate=False)
    denominador = sp.Mul(*fatores_denominador, evaluate=False)
    if fatores_denominador:
        expressao = sp.Mul(numerador, sp.Pow(denominador, sp.Integer(-1)), evaluate=False)
    else:
        expressao = numerador

    linhas = [f"H(z) = {sp.sstr(expressao)}"]
    linhas.append("Zeros: " + (", ".join(_formatar_complexo(c) for c in zeros) or "—"))
    linhas.append("Polos: " + (", ".join(_formatar_complexo(c) for c in polos) or "—"))
    return "\n".join(linhas)


def _parametros_exportacao(camada: CamadaFiltro) -> dict:
    """Seleciona apenas os parâmetros previstos no JSON de filtros."""
    parametros = camada.parametros or {}
    return {
        "ordem": parametros.get("ordem"),
        "ripple_db": parametros.get("ripple_db"),
        "atenuacao_db": parametros.get("atenuacao_db"),
        "f_baixa_hz": parametros.get("f_baixa_hz"),
        "f_alta_hz": parametros.get("f_alta_hz"),
        "janela": parametros.get("janela"),
        "f_corte_hz": parametros.get("f_corte_hz"),
    }


def camada_para_dict(camada: CamadaFiltro, fs: float) -> dict:
    """Serializa uma camada para o JSON de filtros.

    Inclui parâmetros (reconstroem o cartão) e coeficientes (garantem
    reprodutibilidade), projetando-os se necessário.
    """
    coeficientes = garantir_coeficientes(camada, fs)
    return {
        "algoritmo": camada.algoritmo,
        "tipo": camada.tipo.value if camada.tipo is not None else None,
        "parametros": _parametros_exportacao(camada),
        "coeficientes": coeficientes,
    }


def camada_de_dict(dados: dict) -> CamadaFiltro:
    """Reconstrói uma camada a partir de um item do JSON de filtros.

    Raises:
        ErroImportacao: Se o algoritmo, o tipo ou os coeficientes forem
            inválidos.
    """
    if not isinstance(dados, dict):
        raise ErroImportacao("Camada de filtro inválida.")
    algoritmo = dados.get("algoritmo")
    if algoritmo not in ALGORITMOS:
        raise ErroImportacao(f"Algoritmo de filtro desconhecido: '{algoritmo}'.")
    tipo_texto = dados.get("tipo")
    tipo: TipoFiltro | None
    if tipo_texto is None:
        tipo = None
    else:
        try:
            tipo = TipoFiltro(tipo_texto)
        except ValueError as exc:
            raise ErroImportacao(f"Tipo de filtro inválido: '{tipo_texto}'.") from exc
    parametros = dados.get("parametros")
    if not isinstance(parametros, dict):
        parametros = {}
    coeficientes = dados.get("coeficientes")
    if coeficientes is not None and not isinstance(coeficientes, dict):
        raise ErroImportacao("Coeficientes do filtro inválidos.")
    return CamadaFiltro(
        algoritmo=algoritmo,
        tipo=tipo,
        parametros=dict(parametros),
        coeficientes=dict(coeficientes) if coeficientes is not None else None,
    )


def salvar_conjunto_filtros(
    cadeias: Sequence[CadeiaFiltros], fs: float, destino: Path
) -> None:
    """Grava todas as cadeias não vazias no JSON de filtros.

    O arquivo inclui ``versao_schema``, a taxa de amostragem de projeto e os
    sensores. Camadas são exportadas com parâmetros e coeficientes.

    Raises:
        ErroFiltro: Se não for possível gravar o arquivo.
    """
    sensores = []
    for cadeia in cadeias:
        if not cadeia.camadas:
            continue
        sensores.append(
            {
                "nome": cadeia.sensor,
                "camadas": [camada_para_dict(camada, fs) for camada in cadeia.camadas],
            }
        )
    dados = {
        "versao_schema": VERSAO_SCHEMA,
        "taxa_amostragem_hz": float(fs),
        "sensores": sensores,
    }
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        destino.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError as exc:
        raise ErroFiltro(f"Falha ao gravar o arquivo de filtros: {exc}") from exc


def carregar_conjunto_filtros(caminho: Path) -> ConjuntoFiltros:
    """Lê e valida um JSON de filtros exportado anteriormente.

    Raises:
        ErroImportacao: Se o arquivo não existir, não for JSON válido ou
            violar o esquema esperado.
    """
    caminho = Path(caminho)
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ErroImportacao(f"Arquivo de filtros inválido: {exc}") from exc
    if not isinstance(dados, dict):
        raise ErroImportacao("O arquivo de filtros deve conter um objeto JSON.")
    versao = dados.get("versao_schema", VERSAO_SCHEMA)
    if isinstance(versao, bool) or not isinstance(versao, int):
        raise ErroImportacao("Versão de esquema de filtros inválida.")
    taxa = dados.get("taxa_amostragem_hz")
    if isinstance(taxa, bool) or not isinstance(taxa, (int, float)) or taxa <= 0:
        raise ErroImportacao("Taxa de amostragem do arquivo de filtros inválida.")
    sensores = dados.get("sensores")
    if not isinstance(sensores, list):
        raise ErroImportacao("O arquivo de filtros não contém a lista 'sensores'.")
    cadeias: list[CadeiaFiltros] = []
    for item in sensores:
        if not isinstance(item, dict):
            raise ErroImportacao("Sensor inválido no arquivo de filtros.")
        nome = item.get("nome")
        if not isinstance(nome, str) or not nome:
            raise ErroImportacao("Nome de sensor ausente no arquivo de filtros.")
        camadas_dados = item.get("camadas")
        if not isinstance(camadas_dados, list):
            raise ErroImportacao(f"Camadas inválidas para o sensor '{nome}'.")
        camadas = [camada_de_dict(camada) for camada in camadas_dados]
        cadeias.append(CadeiaFiltros(sensor=nome, camadas=camadas))
    return ConjuntoFiltros(taxa_amostragem_hz=float(taxa), cadeias=cadeias)
