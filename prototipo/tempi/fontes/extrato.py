"""Converte o extrato real (formato da Pluggy) no formato que o calendário usa.

Passos, para cada pessoa:
1. Junta as transações das contas bancárias (entradas positivas, saídas negativas).
   Compras no cartão de crédito não saem da conta na hora: entram pela fatura.
2. Remove movimentos internos: transferências entre as próprias contas
   (mesmo valor saindo de uma e entrando em outra em até 1 dia) e aplicações
   e resgates de investimento. Transferências de/para contas do próprio
   titular (mesmo CPF dos dois lados) em bancos NÃO conectados não somem,
   porque o dinheiro de fato entra ou sai desta conta: viram um fluxo só,
   "contas próprias", e o relatório avisa quais bancos faltam conectar.
3. Agrupa por contraparte: CPF/CNPJ do outro lado (dados do Pix/TED/boleto),
   senão CNPJ do estabelecimento, senão a descrição limpa.
4. Fatura do cartão: o pagamento da fatura na conta vira o fluxo "cartão";
   se não aparecer na conta, usa as faturas da API de cartão.
5. Pix de pessoas físicas (CPF) que não aparecem em pelo menos metade dos
   meses viram dois fluxos agregados: "Pix de pessoas" recebidos e enviados.
   Quem manda ou recebe Pix quase todo mês (mesada, aluguel) continua separado.
6. Lojas, apps e empresas para quem você paga só viram fluxo próprio se
   aparecem em pelo menos metade dos meses; quem te paga, em 2 meses ou mais.
   (Agregar também as entradas eventuais piorou a previsão no extrato real:
   bolsas e pagamentos esporádicos têm valor e data próprios.) O resto:
   saídas pequenas viram o gasto do dia a dia; saídas grandes, "diversos";
   entradas, "outras entradas".

O mês é tratado como 30 dias (dia 31 vira dia 30), como no simulador.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np

from ..dados import DIAS, Eventos

FUSO = timedelta(hours=-3)  # datas da API vêm em UTC
MAX_FLUXOS = 40
PESSOA_RECORRENTE = 0.5  # fração dos meses em que um CPF precisa aparecer para virar fluxo próprio
CHAVE_PROPRIA, CHAVE_PIX_IN, CHAVE_PIX_OUT = "PROPRIA", "PIX_PESSOAS_ENTRADA", "PIX_PESSOAS_SAIDA"
NOMES_ESPECIAIS = {
    CHAVE_PROPRIA: "CONTAS PRÓPRIAS EM BANCO NÃO CONECTADO",
    CHAVE_PIX_IN: "PIX DE PESSOAS (RECEBIDOS, EVENTUAIS)",
    CHAVE_PIX_OUT: "PIX PARA PESSOAS (ENVIADOS, EVENTUAIS)",
}
BANCOS_ISPB = {"00000000": "Banco do Brasil", "00360305": "Caixa", "60701190": "Itaú", "60746948": "Bradesco",
               "90400888": "Santander", "18236120": "Nubank", "00416968": "Inter", "10573521": "Mercado Pago",
               "08561701": "PagBank", "13140088": "C6 Bank", "31872495": "C6 Bank", "07679404": "BTG"}
RE_CARTAO = re.compile(r"FATURA|PAG(AMENTO|TO)?\s*(DE\s*)?CART|CARTAO\s*(DE\s*)?CREDITO|PAGAMENTO_FATURA")
RE_INTERNO = re.compile(r"APLICA|RESGATE|INVEST|POUPAN|CDB|TESOURO|RENDIMENTO|COFRINHO|CAIXINHA")
GENERICAS = {"PIX", "TED", "DOC", "TRANSF", "TRANSFERENCIA", "ENVIADO", "ENVIADA", "RECEBIDO", "RECEBIDA",
             "COMPRA", "DEBITO", "CREDITO", "PAGAMENTO", "PAGTO", "PGTO", "CARTAO", "BOLETO", "QR", "CODE",
             "DE", "DA", "DO", "PARA", "EM", "NO", "NA", "ELO", "VISA", "MASTERCARD", "COM", "SALDO"}


@dataclass
class ExtratoReal:
    """Mesma interface que o calendário usa na carteira sintética."""
    n: int
    meses: int
    inicio: date                  # 1º dia do mês 0
    dias_no_ultimo_mes: int       # dias já observados no último mês (incompleto)
    eventos: Eventos
    gasto_essencial: np.ndarray   # (n, meses*DIAS)
    descricao: np.ndarray         # (n, F)
    dia_venc_cartao: np.ndarray   # (n,)
    fluxo_cartao: int | None
    mes_calendario_0: np.ndarray
    entradas: np.ndarray
    saidas_fixas: np.ndarray
    fatura_mes: np.ndarray | None = None  # (n, meses) valor da fatura que vence em cada mês (API de cartão)
    mesma_contraparte: dict = field(default_factory=dict)
    rotulos: dict = field(default_factory=dict)
    fluxo_empresa: np.ndarray | None = None  # (n, F) o fluxo é pago por (ou para) empresa, pelo CNPJ
    perfil: np.ndarray | None = None          # (n,) perfil de renda declarado, quando se sabe
    bancos_nao_conectados: list = field(default_factory=list)  # por pessoa: bancos de onde vêm/vão transferências próprias
    # por pessoa: {banco não conectado: parte das entradas das contas conectadas que veio dele}
    entrada_de_nao_conectados: list = field(default_factory=list)

    def mensal(self, diario):
        return diario.reshape(self.n, self.meses, DIAS).sum(axis=2)

    def sobra_mensal(self) -> np.ndarray:
        """Entradas menos saídas (fluxos + gasto do dia a dia) de cada mês."""
        return self.mensal(self.entradas) - self.mensal(self.saidas_fixas)


def _limpa(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().upper()
    t = re.sub(r"[^A-Z ]", " ", t)
    palavras = [p for p in t.split() if p not in GENERICAS and len(p) > 1]
    return " ".join(palavras[:4]) or "SEM DESCRICAO"


def _data(iso: str) -> date:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (dt + FUSO).date() if dt.tzinfo else dt.date()


def _dia(iso: str) -> date:
    """Datas sem hora (vencimento de fatura): só a parte da data, sem fuso."""
    return date.fromisoformat(iso[:10])


def _contraparte(tx: dict, entrada: bool) -> tuple[str, str]:
    """(chave, nome legível) do outro lado da transação."""
    pd_ = tx.get("paymentData") or {}
    lado = pd_.get("payer" if entrada else "receiver") or {}
    doc = (lado.get("documentNumber") or {}).get("value")
    nome = lado.get("name") or ""
    merch = tx.get("merchant") or {}
    if doc:
        return f"DOC:{re.sub(r'[^0-9]', '', doc)}", nome or _limpa(tx.get("description"))
    if merch.get("cnpj"):
        return f"CNPJ:{re.sub(r'[^0-9]', '', merch['cnpj'])}", merch.get("businessName") or merch.get("name") or ""
    desc = _limpa(tx.get("description"))
    return f"DESC:{desc}", desc


def _digitos(v) -> str:
    return re.sub(r"[^0-9]", "", v or "")


def _doc(tx: dict, lado: str) -> str:
    return _digitos((((tx.get("paymentData") or {}).get(lado) or {}).get("documentNumber") or {}).get("value"))


def _movimentos(dados: dict) -> list[dict]:
    """Transações das contas bancárias, já com sinal, data local e contraparte."""
    movs = []
    titular = {_digitos(c.get("taxNumber")) for c in dados["contas"]} - {""}
    for conta in dados["contas"]:
        if conta.get("type") != "BANK":
            continue
        for tx in dados["transacoes"].get(conta["id"], []):
            if tx.get("status") == "PENDING":
                continue
            entrada = tx.get("type") == "CREDIT"
            valor = abs(float(tx["amount"])) * (1 if entrada else -1)
            desc = (tx.get("description") or "")
            chave, nome = _contraparte(tx, entrada)
            outro = "payer" if entrada else "receiver"
            doc_outro = _doc(tx, outro)
            propria = (tx.get("category") or "").lower() == "same person transfer" or (
                bool(titular) and _doc(tx, "payer") in titular and _doc(tx, "receiver") in titular)
            movs.append({"data": _data(tx["date"]), "valor": valor, "chave": chave, "nome": nome,
                         "desc": _limpa(desc), "desc_bruta": desc, "conta": conta["id"],
                         "categoria": (tx.get("category") or ""), "propria": propria,
                         "pessoa": len(doc_outro) == 11 and doc_outro not in titular,
                         "empresa": len(doc_outro) == 14,
                         "banco": (((tx.get("paymentData") or {}).get(outro) or {}).get("routingNumberISPB") or "")})
    return movs


def _remove_internos(movs: list[dict]) -> list[dict]:
    texto = lambda m: unicodedata.normalize("NFKD", m["desc_bruta"] + " " + m["categoria"]).encode(
        "ascii", "ignore").decode().upper()
    movs = [m for m in movs if not RE_INTERNO.search(texto(m))]
    usados = set()
    saidas = [i for i, m in enumerate(movs) if m["valor"] < 0]
    entradas = [i for i, m in enumerate(movs) if m["valor"] > 0]
    for i in saidas:
        for j in entradas:
            if j in usados or movs[j]["conta"] == movs[i]["conta"]:
                continue
            if abs(movs[j]["valor"] + movs[i]["valor"]) < 0.01 and abs((movs[j]["data"] - movs[i]["data"]).days) <= 1:
                usados |= {i, j}
                break
    return [m for k, m in enumerate(movs) if k not in usados]


def _pessoa(dados: dict):
    """Movimentos limpos de uma pessoa + faturas do cartão."""
    movs = _remove_internos(_movimentos(dados))
    # o que sobrou de transferência própria veio de (ou foi para) um banco não conectado
    bancos, de_banco = set(), {}
    for m in movs:
        if m["propria"]:
            m["chave"], m["nome"] = CHAVE_PROPRIA, NOMES_ESPECIAIS[CHAVE_PROPRIA]
            if m["banco"]:
                b = BANCOS_ISPB.get(m["banco"], f"ISPB {m['banco']}")
                bancos.add(b)
                if m["valor"] > 0:
                    de_banco[b] = de_banco.get(b, 0.0) + m["valor"]
    total = sum(m["valor"] for m in movs if m["valor"] > 0)
    parte = {b: round(v / total, 2) for b, v in de_banco.items()} if total > 0 else {}
    eh_cartao = lambda m: m["valor"] < 0 and RE_CARTAO.search(
        unicodedata.normalize("NFKD", m["desc_bruta"] + " " + m["categoria"]).encode("ascii", "ignore").decode().upper())
    for m in movs:
        if eh_cartao(m):
            m["chave"], m["nome"] = "CARTAO", "FATURA DO CARTÃO"
    faturas = [f for lista in dados.get("faturas", {}).values() for f in lista]
    if faturas and not any(m["chave"] == "CARTAO" for m in movs):
        for f in faturas:  # pagamento não aparece na conta: usa a fatura
            movs.append({"data": _dia(f["dueDate"]), "valor": -abs(float(f["totalAmount"])), "chave": "CARTAO",
                         "nome": "FATURA DO CARTÃO", "desc": "FATURA", "desc_bruta": "FATURA", "conta": "",
                         "categoria": "", "propria": False, "pessoa": False, "empresa": False, "banco": ""})
    venc = [_dia(f["dueDate"]).day for f in faturas] or [m["data"].day for m in movs if m["chave"] == "CARTAO"]
    dia_venc = int(np.bincount(venc).argmax()) if venc else 10
    return movs, min(dia_venc, 28), faturas, sorted(bancos), parte


def montar(downloads: list[dict], hoje: date | None = None) -> ExtratoReal:
    """Monta o extrato de uma ou mais pessoas (um download da Pluggy por pessoa)."""
    pessoas = [_pessoa(d) for d in downloads]
    todas = [m["data"] for movs, *_ in pessoas for m in movs]
    if not todas:
        raise ValueError("Nenhuma transação nas contas bancárias.")
    hoje = hoje or max(todas)
    primeira = min(todas)
    # começa no primeiro mês completo
    inicio = date(primeira.year, primeira.month, 1)
    if primeira.day > 3:
        inicio = date(inicio.year + inicio.month // 12, inicio.month % 12 + 1, 1)
    meses = (hoje.year - inicio.year) * 12 + hoje.month - inicio.month + 1
    T = meses * DIAS
    n = len(pessoas)

    def dia_abs(d: date) -> int:
        return ((d.year - inicio.year) * 12 + d.month - inicio.month) * DIAS + min(d.day, DIAS) - 1

    ev_c, ev_f, ev_t, ev_v = [], [], [], []
    essencial = np.zeros((n, T), dtype=np.float32)
    descr_pessoas, cartao_idx, venc, empresa_pessoas = [], [], [], []
    fatura_mes = np.full((n, meses), np.nan)
    for i, (movs, dia_venc, faturas, *_) in enumerate(pessoas):
        for fat in faturas:  # o valor fica conhecido no fechamento, antes do pagamento
            dv = _dia(fat["dueDate"])
            mm = (dv.year - inicio.year) * 12 + dv.month - inicio.month
            if 0 <= mm < meses:
                fatura_mes[i, mm] = -abs(float(fat["totalAmount"]))
        movs = [m for m in movs if inicio <= m["data"] <= hoje]
        entrada_mensal = sum(m["valor"] for m in movs if m["valor"] > 0) / max(meses, 1)
        grande = max(0.05 * entrada_mensal, 300.0)
        # Pix de pessoas físicas que não são presença constante: agregados em dois fluxos
        meses_por_chave: dict[str, set] = {}
        for m in movs:
            meses_por_chave.setdefault(m["chave"], set()).add((m["data"].year, m["data"].month))
        for m in movs:
            if m["pessoa"] and not m["propria"] and m["chave"] != "CARTAO" and                     len(meses_por_chave[m["chave"]]) < PESSOA_RECORRENTE * meses:
                m["chave"] = CHAVE_PIX_IN if m["valor"] > 0 else CHAVE_PIX_OUT
                m["nome"] = NOMES_ESPECIAIS[m["chave"]]
        grupos: dict[str, list] = {}
        for m in movs:
            grupos.setdefault(m["chave"], []).append(m)
        # contrapartes recorrentes, as maiores primeiro: saídas em metade dos meses ou mais,
        # entradas em 2+ meses; cartão, contas próprias e Pix de pessoas sempre ficam
        min_meses = max(2, PESSOA_RECORRENTE * meses)
        sempre = {"CARTAO", CHAVE_PROPRIA, CHAVE_PIX_IN, CHAVE_PIX_OUT}
        n_meses = lambda g: len({(x["data"].year, x["data"].month) for x in g})
        rec = [k for k, g in grupos.items()
               if k in sempre or n_meses(g) >= (min_meses if sum(x["valor"] for x in g) < 0 else 2)]
        rec.sort(key=lambda k: (k != "CARTAO", -sum(abs(x["valor"]) for x in grupos[k])))
        rec = rec[:MAX_FLUXOS - 2]
        nomes = []
        for f, k in enumerate(rec):
            g = grupos[k]
            nomes.append(NOMES_ESPECIAIS.get(k) or max({x["nome"] or x["desc"] for x in g}, key=len))
            for x in g:
                ev_c.append(i); ev_f.append(f); ev_t.append(dia_abs(x["data"])); ev_v.append(x["valor"])
        f_outras, f_diversos = len(rec), len(rec) + 1
        nomes += ["OUTRAS ENTRADAS (EVENTUAIS)", "DIVERSOS (SAÍDAS GRANDES EVENTUAIS)"]
        # fluxo de empresa: a maioria das transações tem CNPJ do outro lado (contas próprias e Pix agregados, não)
        empresa_pessoas.append([k not in sempre and sum(x.get("empresa", False) for x in grupos[k]) * 2 > len(grupos[k])
                                for k in rec] + [False, False])
        for k, g in grupos.items():
            if k in rec:
                continue
            for x in g:
                if x["valor"] > 0:
                    ev_c.append(i); ev_f.append(f_outras); ev_t.append(dia_abs(x["data"])); ev_v.append(x["valor"])
                elif -x["valor"] >= grande:
                    ev_c.append(i); ev_f.append(f_diversos); ev_t.append(dia_abs(x["data"])); ev_v.append(x["valor"])
                else:
                    essencial[i, dia_abs(x["data"])] += -x["valor"]
        descr_pessoas.append(nomes)
        cartao_idx.append(rec.index("CARTAO") if "CARTAO" in rec else None)
        venc.append(dia_venc)

    F = max(len(d) for d in descr_pessoas)
    descricao = np.full((n, F), "", dtype=object)
    fluxo_empresa = np.zeros((n, F), dtype=bool)
    for i, d in enumerate(descr_pessoas):
        descricao[i, :len(d)] = d
        fluxo_empresa[i, :len(d)] = empresa_pessoas[i]
    # o calendário usa um índice único para o cartão: o cartão é sempre o fluxo 0 quando existe
    tem_cartao = [c for c in cartao_idx if c is not None]
    fluxo_cartao = 0 if tem_cartao and all(c in (0, None) for c in cartao_idx) else None

    eventos = Eventos(cliente=np.asarray(ev_c, dtype=np.int32), fluxo=np.asarray(ev_f, dtype=np.int16),
                      dia=np.asarray(ev_t, dtype=np.int32), valor=np.asarray(ev_v, dtype=float))
    entradas = np.zeros((n, T))
    saidas = essencial.astype(float)
    pos = eventos.valor > 0
    np.add.at(entradas, (eventos.cliente[pos], eventos.dia[pos]), eventos.valor[pos])
    np.add.at(saidas, (eventos.cliente[~pos], eventos.dia[~pos]), -eventos.valor[~pos])
    return ExtratoReal(
        n=n, meses=meses, inicio=inicio, dias_no_ultimo_mes=min(hoje.day, DIAS), eventos=eventos,
        gasto_essencial=essencial, descricao=descricao, dia_venc_cartao=np.asarray(venc),
        fluxo_cartao=fluxo_cartao, mes_calendario_0=np.full(n, inicio.month - 1), fatura_mes=fatura_mes,
        entradas=entradas, saidas_fixas=saidas, rotulos={fluxo_cartao: "cartão"} if fluxo_cartao is not None else {},
        bancos_nao_conectados=[p[3] for p in pessoas],
        entrada_de_nao_conectados=[p[4] for p in pessoas], fluxo_empresa=fluxo_empresa,
    )
