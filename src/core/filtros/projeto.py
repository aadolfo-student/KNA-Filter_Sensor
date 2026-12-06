"""Projeto dos coeficientes dos filtros usando ``scipy.signal``."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import signal

from core.erros import ErroFiltro
from core.modelo import CamadaFiltro, TipoFiltro
from core.filtros.catalogo import alfa_ema, obter_meta, validar_camada


def _parametro(camada: CamadaFiltro, chave: str) -> float:
    """Lê um parâmetro obrigatório do filtro como ``float``."""
    valor = (camada.parametros or {}).get(chave)
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErroFiltro(f"Parâmetro '{chave}' ausente no filtro.")
    return float(valor)


def _w_lps(camada: CamadaFiltro) -> float | list[float]:
    """Seleciona a(s) frequência(s) de corte usada(s) pelo tipo do filtro."""
    tipo = camada.tipo
    if tipo is TipoFiltro.PASSA_BAIXA:
        return _parametro(camada, "f_baixa_hz")
    if tipo is TipoFiltro.PASSA_ALTA:
        return _parametro(camada, "f_alta_hz")
    if tipo in {TipoFiltro.PASSA_FAIXA, TipoFiltro.REJEITA_FAIXA}:
        return [
            _parametro(camada, "f_baixa_hz"),
            _parametro(camada, "f_alta_hz"),
        ]
    raise ErroFiltro("Tipo de filtro inválido.")


def _validar_finitos(valores: Any, descricao: str) -> None:
    """Garante que todos os coeficientes são números finitos."""
    array = np.asarray(valores, dtype=np.float64)
    if not np.all(np.isfinite(array)):
        raise ErroFiltro(f"Coeficientes não finitos em {descricao}.")


def projetar(camada: CamadaFiltro, fs: float) -> dict:
    """Projeta e devolve o dicionário de coeficientes da camada.

    IIR (Butterworth/Chebyshev I/II) usam ``scipy.signal`` com ``output="sos"``;
    média móvel e EMA retornam ``{"formato": "tf", "b": ..., "a": ...}``; a
    mediana retorna ``{"formato": "sem_coeficientes"}``.

    Args:
        camada: Camada com tipo e parâmetros já preenchidos.
        fs: Taxa de amostragem da base ativa, em Hz.

    Returns:
        Dicionário serializável com os coeficientes projetados.

    Raises:
        ErroFiltro: Se a camada for inválida ou o projeto gerar coeficientes
            não finitos.
    """
    erros = validar_camada(camada, fs)
    if erros:
        raise ErroFiltro(" ".join(erros))
    meta = obter_meta(camada.algoritmo)

    if camada.algoritmo == "mediana":
        return {"formato": "sem_coeficientes"}

    if camada.algoritmo == "media_movel":
        janela = int((camada.parametros or {}).get("janela") or 0)
        b = np.ones(janela, dtype=np.float64) / float(janela)
        a = np.array([1.0], dtype=np.float64)
        _validar_finitos(b, "média móvel")
        return {"formato": "tf", "b": b.tolist(), "a": a.tolist()}

    if camada.algoritmo == "ema":
        f_corte = _parametro(camada, "f_corte_hz")
        alfa = alfa_ema(f_corte, fs)
        b = np.array([alfa], dtype=np.float64)
        a = np.array([1.0, -(1.0 - alfa)], dtype=np.float64)
        _validar_finitos(b, "EMA")
        return {"formato": "tf", "b": b.tolist(), "a": a.tolist()}

    if not meta.usa_sos:
        raise ErroFiltro(f"Algoritmo '{camada.algoritmo}' sem projeto definido.")

    ordem = int((camada.parametros or {}).get("ordem") or 0)
    wn = _w_lps(camada)
    btype = camada.tipo.btype if camada.tipo is not None else "lowpass"

    if camada.algoritmo == "butterworth":
        sos = signal.butter(ordem, wn, btype=btype, output="sos", fs=fs)
    elif camada.algoritmo == "chebyshev1":
        ripple = _parametro(camada, "ripple_db")
        sos = signal.cheby1(
            ordem, ripple, wn, btype=btype, output="sos", fs=fs
        )
    elif camada.algoritmo == "chebyshev2":
        atenuacao = _parametro(camada, "atenuacao_db")
        sos = signal.cheby2(
            ordem, atenuacao, wn, btype=btype, output="sos", fs=fs
        )
    else:
        raise ErroFiltro(f"Algoritmo '{camada.algoritmo}' sem projeto definido.")

    _validar_finitos(sos, "SOS")
    return {"formato": "sos", "sos": np.asarray(sos).tolist()}


def garantir_coeficientes(camada: CamadaFiltro, fs: float) -> dict:
    """Projeta os coeficientes somente se ainda não estiverem em cache.

    O resultado é gravado em ``camada.coeficientes`` e reutilizado nas
    próximas chamadas.
    """
    coeficientes = camada.coeficientes
    if isinstance(coeficientes, dict) and coeficientes.get("formato") in {
        "sos",
        "tf",
        "sem_coeficientes",
    }:
        return coeficientes
    coeficientes = projetar(camada, fs)
    camada.coeficientes = coeficientes
    return coeficientes


def coeficientes_finitos(coeficientes: dict) -> bool:
    """Verifica, por formato, se todos os coeficientes são finitos."""
    formato = coeficientes.get("formato")
    try:
        if formato == "sos":
            return bool(np.all(np.isfinite(np.asarray(coeficientes["sos"], dtype=float))))
        if formato == "tf":
            return bool(
                np.all(np.isfinite(np.asarray(coeficientes["b"], dtype=float)))
                and np.all(np.isfinite(np.asarray(coeficientes["a"], dtype=float)))
            )
        if formato == "sem_coeficientes":
            return True
    except (KeyError, TypeError, ValueError):
        return False
    return False


def normalizar_b_a(b: Any, a: Any) -> tuple[np.ndarray, np.ndarray]:
    """Normaliza ``(b, a)`` para que ``a[0] == 1`` e valida os coeficientes.

    Raises:
        ErroFiltro: Se os vetores forem vazios, ``a0`` for zero/não finito ou
            a normalização produzir valores não finitos.
    """
    b_array = np.asarray(b, dtype=np.float64).ravel()
    a_array = np.asarray(a, dtype=np.float64).ravel()
    if b_array.size == 0 or a_array.size == 0:
        raise ErroFiltro("Coeficientes vazios.")
    if not math.isfinite(float(a_array[0])) or a_array[0] == 0:
        raise ErroFiltro("Coeficiente a0 inválido.")
    b_array = b_array / a_array[0]
    a_array = a_array / a_array[0]
    if not np.all(np.isfinite(b_array)) or not np.all(np.isfinite(a_array)):
        raise ErroFiltro("Coeficientes não finitos.")
    return b_array, a_array
