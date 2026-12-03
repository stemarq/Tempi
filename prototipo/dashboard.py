"""Números do Dashboard do painel: meta, funil, convites parados, conexões e saúde do servidor.

Só contagens e códigos curtos de convite. Nada de nomes, rótulos, valores, transações ou previsões.
Funções puras: recebem o conteúdo de convites.json, os eventos já lidos e a hora, para os testes.
"""

import json
import os
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ETAPAS = ["criado", "aberto", "consentiu", "1 banco ok", "2+ bancos ok"]
ROTULO_ETAPA = {"criado": "Convites criados", "aberto": "Abriram o link", "consentiu": "Consentiram",
                "1 banco ok": "1 banco ok", "2+ bancos ok": "2+ bancos ok"}
NOME_GENERICO = "Banco"  # o servidor grava isto quando a Pluggy não deu o nome do conector
PARADO_LONGO = timedelta(hours=24)
JANELA_RITMO = timedelta(days=3)


# ---------- configuração (.env) ----------

def _data_env(nome: str, padrao: str) -> date:
    try:
        return date.fromisoformat(os.environ.get(nome, "").strip() or padrao)
    except ValueError:
        return date.fromisoformat(padrao)


def config() -> dict:
    try:
        meta = int(os.environ.get("TEMPI_META_QUALIFICADOS", "").strip() or 50)
    except ValueError:
        meta = 50
    try:  # quantos bancos diferentes contam para a meta: 1 (padrão) ou 2
        minimo = int(os.environ.get("TEMPI_META_MIN_BANCOS", "").strip() or 1)
    except ValueError:
        minimo = 1
    return {"meta": max(1, meta), "min_bancos": max(1, minimo),
            "meta_data": _data_env("TEMPI_META_DATA", "2026-12-15"),
            "trial_fim": _data_env("TEMPI_PLUGGY_TRIAL_FIM", "2026-12-15")}


# ---------- por convite ----------

def codigo_curto(convite: str) -> str:
    """Começo do convite, para reconhecer na lista sem expor o link inteiro."""
    return convite[:6]


# O mesmo banco chega com nomes diferentes: "Itaú" escolhido no arquivo, "Itaú Unibanco" na Pluggy.
APELIDOS = [("nubank", "nu pagamentos"), ("itau",), ("bradesco",), ("banco do brasil", "bb "), ("caixa",),
            ("santander",), ("inter",), ("c6",), ("picpay",), ("mercado pago",), ("pagbank", "pagseguro"),
            ("neon",), ("btg",), ("sicoob",), ("sicredi",)]


def banco_canonico(nome: str) -> str:
    t = " ".join(re.sub(r"[^a-z0-9 ]", " ", unicodedata.normalize("NFKD", nome or "")
                        .encode("ascii", "ignore").decode().lower()).split()) + " "
    for apelidos in APELIDOS:
        if any(a in t for a in apelidos):
            return apelidos[0]
    return t.strip()


def bancos_ok(dados: dict) -> set[str]:
    """Bancos diferentes já baixados (pela Pluggy ou por arquivo). O mesmo banco conta uma vez,
    com qualquer grafia; sem nome, vale o item."""
    nomes = dados.get("nomes") or {}
    return {(banco_canonico(nomes[i]) if nomes.get(i) and nomes.get(i) != NOME_GENERICO else i)
            for i in (dados.get("itens_ok") or [])}


def qualificado(dados: dict) -> bool:
    """Qualificado: 2 ou mais bancos diferentes com estado ok, e os dados ainda existem."""
    return not dados.get("excluido") and len(bancos_ok(dados)) >= 2


def na_meta(dados: dict, minimo: int = 2) -> bool:
    """Conta para a meta: `minimo` ou mais bancos diferentes ok, e os dados ainda existem.
    Com minimo 2 é o mesmo que qualificado; com 1, uma conta só já vale (melhor que nada)."""
    return not dados.get("excluido") and len(bancos_ok(dados)) >= minimo


def segundo_banco(dados: dict) -> str | None:
    """Resposta a "Você usa outro banco?": "conectou", "so_tem_um" ou None (não respondeu).
    Com 2 bancos ok vale "conectou", mesmo que antes tenha respondido que só tinha um."""
    if len(bancos_ok(dados)) >= 2:
        return "conectou"
    return "so_tem_um" if dados.get("segundo_banco") == "so_tem_um" else None


def concluido(dados: dict) -> bool:
    """Participante válido: 1 ou mais bancos ok, com os dados ainda guardados."""
    return not dados.get("excluido") and len(bancos_ok(dados)) >= 1


def etapa(dados: dict) -> str | None:
    """Até onde o convite chegou. None para convites com dados excluídos (não entram no funil)."""
    if dados.get("excluido"):
        return None
    n = len(bancos_ok(dados))
    if n >= 2:
        return "2+ bancos ok"
    if n == 1:
        return "1 banco ok"
    if dados.get("opcoes") or dados.get("consentiu"):
        return "consentiu"
    if dados.get("aberto"):
        return "aberto"
    return "criado"


def _dt(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def ultimo_movimento(dados: dict) -> datetime | None:
    datas = [_dt(dados.get(k)) for k in ("criado", "aberto", "consentiu", "concluido")]
    datas = [d for d in datas if d]
    return max(datas) if datas else None


def momento_na_meta(dados: dict, minimo: int = 2) -> datetime | None:
    """Quando entrou na meta: o 1º banco (minimo 1) ou o 2º (minimo 2).
    Convites de antes desses campos usam o último banco baixado."""
    if not na_meta(dados, minimo):
        return None
    campo = "primeiro_ok" if minimo <= 1 else "qualificado"
    return _dt(dados.get(campo)) or _dt(dados.get("concluido"))


# ---------- blocos ----------

def funil(convites: dict) -> list[dict]:
    """Contagem acumulada por etapa (quem chegou à etapa ou além) e conversão sobre a etapa anterior."""
    alcance = Counter()
    for d in convites.values():
        e = etapa(d)
        if e is None:
            continue
        for anterior in ETAPAS[:ETAPAS.index(e) + 1]:
            alcance[anterior] += 1
    return _com_conversao([(e, alcance[e]) for e in ETAPAS])


def _com_conversao(pares: list[tuple[str, int]]) -> list[dict]:
    linhas, antes = [], None
    for e, n in pares:
        linhas.append({"etapa": e, "rotulo": ROTULO_ETAPA[e], "n": n,
                       "conversao": (None if antes is None else (n / antes if antes else 0.0))})
        antes = n
    return linhas


def funil_por_perfil(convites: dict, perfis: dict) -> list[dict]:
    """O perfil só existe depois do consentimento: o funil por perfil começa em "consentiu"."""
    por = defaultdict(Counter)
    for d in convites.values():
        e = etapa(d)
        if e is None or ETAPAS.index(e) < ETAPAS.index("consentiu"):
            continue
        p = (d.get("opcoes") or {}).get("perfil") or "sem perfil"
        for anterior in ETAPAS[ETAPAS.index("consentiu"):ETAPAS.index(e) + 1]:
            por[p][anterior] += 1
    linhas = []
    for p, cont in sorted(por.items(), key=lambda x: (-x[1]["consentiu"], x[0])):
        linhas.append({"perfil": p, "rotulo": perfis.get(p, p),
                       "etapas": _com_conversao([(e, cont[e]) for e in ETAPAS[2:]])})
    return linhas


def ativo(dados: dict, agora: datetime) -> bool:
    expira = _dt(dados.get("expira"))
    return not (dados.get("excluido") or dados.get("cancelado")) and bool(expira and expira > agora)


def parados(convites: dict, agora: datetime, conectando: set[str] = frozenset(), minimo: int = 2) -> list[dict]:
    """Convites válidos que ainda não entraram na meta nem responderam que só usam um banco.
    Mais de 24 h primeiro; dentro disso, quem está a um passo; depois, do parado há mais tempo.
    `conectando`: convites com banco sendo baixado agora (não estão parados)."""
    lista = []
    for c, d in convites.items():
        if not ativo(d, agora) or na_meta(d, minimo) or c in conectando:
            continue
        if concluido(d) and segundo_banco(d) == "so_tem_um":  # terminou: só usa um banco
            continue
        mov = ultimo_movimento(d) or agora
        parado = agora - mov
        e = etapa(d)
        faltam = len(d.get("faltam") or [])
        lista.append({"codigo": codigo_curto(c), "etapa": e, "parado_h": round(parado.total_seconds() / 3600, 1),
                      "mais_de_24h": parado > PARADO_LONGO, "bancos_faltando": faltam,
                      "um_passo": e == "1 banco ok" and faltam > 0})
    lista.sort(key=lambda x: (not x["mais_de_24h"], not x["um_passo"], -x["parado_h"]))
    return lista


def dias_restantes(fim: date, hoje: date) -> int:
    """Dias até o fim, contando hoje e o próprio dia final. No dia final, 1; depois, 0."""
    return max(0, (fim - hoje).days + 1)


def meta(convites: dict, agora: datetime, alvo: int, data_fim: date, minimo: int = 2) -> dict:
    momentos = [momento_na_meta(d, minimo) for d in convites.values() if na_meta(d, minimo)]
    feitos = len(momentos)
    faltam = max(0, alvo - feitos)
    dias = dias_restantes(data_fim, agora.date())
    recentes = sum(1 for m in momentos if m and agora - JANELA_RITMO <= m <= agora)
    necessario = (faltam / dias) if dias else None
    atual = recentes / JANELA_RITMO.days
    um_banco = [d for d in convites.values() if concluido(d) and not qualificado(d)]
    so_um = sum(1 for d in um_banco if segundo_banco(d) == "so_tem_um")
    return {"qualificados": feitos, "meta": alvo, "faltam": faltam, "data": data_fim.isoformat(),
            "min_bancos": minimo, "dois_ou_mais": sum(1 for d in convites.values() if qualificado(d)),
            "concluidos": sum(1 for d in convites.values() if concluido(d)),
            "com_arquivo": sum(1 for d in convites.values() if concluido(d) and set(d.get("arquivos") or [])
                               & set(d.get("itens_ok") or [])),
            "um_banco_so_tem_um": so_um, "um_banco_tem_outro": len(um_banco) - so_um,
            "dias_restantes": dias, "ritmo_necessario": necessario, "ritmo_atual": atual,
            "abaixo": bool(faltam and (necessario is None or atual < necessario))}


def conexoes(eventos: list[dict]) -> dict:
    """Tentativas de coleta por banco (ok e erro), códigos de erro mais comuns e tempo médio das que deram certo."""
    por_banco = defaultdict(lambda: {"ok": 0, "erro": 0})
    erros, tempos = Counter(), []
    for ev in eventos:
        if ev.get("tipo") != "coleta":
            continue
        b = por_banco[ev.get("banco") or NOME_GENERICO]
        if ev.get("ok"):
            b["ok"] += 1
            if isinstance(ev.get("duracao_s"), (int, float)):
                tempos.append(ev["duracao_s"])
        else:
            b["erro"] += 1
            erros[ev.get("erro") or "DESCONHECIDO"] += 1
    bancos = [dict(banco=k, **v) for k, v in sorted(por_banco.items(), key=lambda x: (-(x[1]["ok"] + x[1]["erro"]), x[0]))]
    desde = min((ev["t"] for ev in eventos if ev.get("tipo") in ("coleta", "arquivo") and ev.get("t")), default=None)
    por_formato = defaultdict(lambda: {"ok": 0, "erro": 0})
    erros_arquivo = Counter()
    for ev in eventos:
        if ev.get("tipo") != "arquivo":
            continue
        f = por_formato[ev.get("formato") or "?"]
        if ev.get("ok"):
            f["ok"] += 1
        else:
            f["erro"] += 1
            erros_arquivo[ev.get("erro") or "DESCONHECIDO"] += 1
    return {"bancos": bancos, "erros": [{"codigo": c, "n": n} for c, n in erros.most_common(8)],
            "tempo_medio_s": (sum(tempos) / len(tempos)) if tempos else None, "desde": desde,
            "arquivos": [dict(formato=k, **v) for k, v in sorted(por_formato.items())],
            "erros_arquivo": [{"codigo": c, "n": n} for c, n in erros_arquivo.most_common(6)]}


def saude(eventos: list[dict], convites: dict, agora: datetime, trial_fim: date, tunel: dict | None,
          minimo: int = 2) -> dict:
    webhooks = [ev for ev in eventos if ev.get("tipo") == "webhook" and _dt(ev.get("t"))]
    ultimo = max((ev["t"] for ev in webhooks), default=None)
    erros_24h = sum(1 for ev in webhooks if not ev.get("ok") and agora - _dt(ev["t"]) <= timedelta(hours=24))
    vencendo = sorted(
        (codigo_curto(c) for c, d in convites.items()
         if ativo(d, agora) and not na_meta(d, minimo) and _dt(d.get("expira")) - agora <= timedelta(days=3)))
    return {"ultimo_webhook": ultimo, "webhooks_erro_24h": erros_24h, "tunel": tunel,
            "trial_fim": trial_fim.isoformat(), "trial_dias": dias_restantes(trial_fim, agora.date()),
            "vencem_3_dias": vencendo}


def montar(convites: dict, eventos: list[dict], agora: datetime, cfg: dict, perfis: dict,
           conectando: set[str] = frozenset(), tunel: dict | None = None) -> dict:
    return {"agora": agora.isoformat(timespec="seconds"),
            "meta": meta(convites, agora, cfg["meta"], cfg["meta_data"], cfg.get("min_bancos", 1)),
            "funil": funil(convites), "funil_perfil": funil_por_perfil(convites, perfis),
            "excluidos": sum(1 for d in convites.values() if d.get("excluido")),
            "parados": parados(convites, agora, conectando, cfg.get("min_bancos", 1)),
            "conexoes": conexoes(eventos),
            "saude": saude(eventos, convites, agora, cfg["trial_fim"], tunel, cfg.get("min_bancos", 1))}


# ---------- registro de eventos (dados_reais/eventos.jsonl) ----------

def ler_eventos(arq: Path) -> list[dict]:
    if not arq.exists():
        return []
    eventos = []
    for linha in arq.read_text(encoding="utf-8").splitlines():
        try:
            ev = json.loads(linha)
        except json.JSONDecodeError:
            continue  # linha cortada por uma queda no meio da gravação
        if isinstance(ev, dict):
            eventos.append(ev)
    return eventos
