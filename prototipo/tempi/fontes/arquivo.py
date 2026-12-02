"""Extrato enviado em arquivo (OFX, CSV ou PDF), para quem não consegue conectar o banco pela Pluggy.

Lê o arquivo na memória e devolve um download no mesmo formato da Pluggy (contas e transações), que
segue o mesmo caminho: pseudonimizar e só então gravar. O arquivo original nunca vai para o disco.

PDF: cada banco monta o seu de um jeito. A leitura procura linhas com data, descrição e valor e só aceita
o resultado se fizer sentido (transações suficientes e meses suficientes); se não, pede OFX ou CSV.
"""

import csv
import hashlib
import io
import re
import unicodedata
from datetime import date, datetime

MESES_MINIMOS = 6
TRANSACOES_MINIMAS = 10
TAMANHO_MAXIMO = 10 * 1024 * 1024
FORMATOS = ("OFX", "CSV", "PDF")
MESES = {"JAN": 1, "FEV": 2, "MAR": 3, "ABR": 4, "MAI": 5, "JUN": 6, "JUL": 7, "AGO": 8, "SET": 9,
         "OUT": 10, "NOV": 11, "DEZ": 12}
RE_DOC = re.compile(r"\b(\d{3}\.?\d{3}\.?\d{3}-?\d{2}|\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})\b")
RE_VALOR = r"-?\s?(?:R\$\s?)?-?\s?\d{1,3}(?:\.\d{3})*,\d{2}|-?\s?(?:R\$\s?)?-?\d+,\d{2}"


class ErroArquivo(ValueError):
    """O arquivo não deu para usar. `codigo` vai para o Dashboard; a mensagem, para a pessoa."""

    def __init__(self, codigo: str, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo


# ---------- valores e datas ----------

def _valor(texto: str) -> float:
    """1.234,56 · -1234,56 · 1234.56 · R$ -12,00 · (12,00) · 12,00 D"""
    t = (texto or "").strip().upper().replace("R$", "").replace(" ", "")
    negativo = t.startswith("-") or t.endswith("-") or t.endswith("D") or (t.startswith("(") and t.endswith(")"))
    t = re.sub(r"[^0-9,.]", "", t)
    if not t:
        raise ValueError(texto)
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    v = float(t)
    return -v if negativo else v


def _data(texto: str) -> date:
    t = ((texto or "").strip().split() or [""])[0].split("T")[0]  # tira a hora, se vier
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise ValueError(texto)


def _sem_acento(t: str) -> str:
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().upper()


def _texto(conteudo: bytes) -> str:
    for cod in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return conteudo.decode(cod)
        except UnicodeDecodeError:
            continue
    return conteudo.decode("latin-1", errors="replace")


# ---------- formatos ----------

def formato(conteudo: bytes) -> str:
    inicio = conteudo[:2048].lstrip()
    if inicio.startswith(b"%PDF"):
        return "PDF"
    if b"OFXHEADER" in inicio.upper() or b"<OFX>" in conteudo[:20000].upper():
        return "OFX"
    return "CSV"


def _ofx(conteudo: bytes) -> list[dict]:
    texto = _texto(conteudo)
    txs = []
    for bloco in re.findall(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|</BANKTRANLIST>)", texto, re.S | re.I):
        campo = lambda nome: (re.search(rf"<{nome}>([^<\r\n]*)", bloco, re.I) or [None, ""])[1].strip()
        try:
            d = datetime.strptime(campo("DTPOSTED")[:8], "%Y%m%d").date()
            v = float(campo("TRNAMT").replace(",", "."))
        except ValueError:
            continue
        desc = " ".join(x for x in (campo("NAME"), campo("MEMO")) if x)
        txs.append({"data": d, "valor": v, "descricao": desc})
    return txs


COLUNAS = {
    "data": ("DATA", "DATE", "DT "),
    "valor": ("VALOR", "AMOUNT", "VALUE", "QUANTIA", "MONTANTE"),
    "entrada": ("CREDITO", "ENTRADA", "CREDIT"),
    "saida": ("DEBITO", "SAIDA", "DEBIT"),
    "descricao": ("DESCRI", "HISTORICO", "LANCAMENTO", "MEMO", "TITULO", "TITLE", "DETALHE", "ESTABELECIMENTO"),
}


def _coluna(cab: list[str], tipo: str, fora=()) -> int | None:
    """A primeira coluna que bate com a palavra mais forte da lista (ex.: "Descrição" antes de "Histórico")."""
    for p in COLUNAS[tipo]:
        for i, nome in enumerate(cab):
            n = _sem_acento(nome) + " "
            if i in fora or (tipo == "valor" and "SALDO" in n):
                continue
            if p in n:
                return i
    return None


def _csv(conteudo: bytes) -> list[dict]:
    texto = _texto(conteudo)
    linhas = [l for l in texto.splitlines() if l.strip()]
    amostra = "\n".join(linhas[:30])
    try:
        sep = csv.Sniffer().sniff(amostra, delimiters=";,\t").delimiter
    except csv.Error:
        sep = ";" if amostra.count(";") >= amostra.count(",") else ","
    tabela = list(csv.reader(io.StringIO("\n".join(linhas)), delimiter=sep))
    # o cabeçalho pode vir depois de umas linhas de título do banco
    for k, cab in enumerate(tabela[:20]):
        i_data = _coluna(cab, "data")
        i_valor = _coluna(cab, "valor")
        i_ent, i_sai = _coluna(cab, "entrada"), _coluna(cab, "saida")
        if i_data is not None and (i_valor is not None or (i_ent is not None and i_sai is not None)):
            break
    else:
        return []
    usadas = {i_data, i_valor, i_ent, i_sai} - {None}
    i_desc = _coluna(cab, "descricao", fora=usadas)
    txs = []
    for linha in tabela[k + 1:]:
        try:
            d = _data(linha[i_data])
            if i_valor is not None:
                v = _valor(linha[i_valor])
            else:
                ent = linha[i_ent].strip() if i_ent < len(linha) else ""
                sai = linha[i_sai].strip() if i_sai < len(linha) else ""
                v = _valor(ent) if ent else -abs(_valor(sai))
        except (ValueError, IndexError):
            continue  # linha de saldo, total ou título
        desc = linha[i_desc].strip() if i_desc is not None and i_desc < len(linha) else ""
        txs.append({"data": d, "valor": v, "descricao": desc})
    return txs


RE_LINHA_PDF = re.compile(rf"^(?P<data>\d{{2}}/\d{{2}}(?:/\d{{2,4}})?)?\s*(?P<desc>.*?)\s+(?P<valores>(?:(?:{RE_VALOR})\s*[CD]?\s*)+)$")
RE_DIA_PDF = re.compile(r"^(\d{2})\s+(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)\w*\.?\s+(\d{4})\b")
IGNORAR_PDF = re.compile(r"SALDO|TOTAL|LIMITE|RENDIMENTO DO PERIODO|SALDO ANTERIOR")


def _pdf(conteudo: bytes, hoje: date) -> list[dict]:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ErroArquivo("PDF_SEM_LEITOR", "Ainda não conseguimos ler PDF. Envie o extrato em OFX ou CSV.")
    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        if leitor.is_encrypted:
            raise ErroArquivo("PDF_COM_SENHA", "Este PDF tem senha. Baixe de novo sem senha, ou em OFX ou CSV.")
        texto = "\n".join((pg.extract_text() or "") for pg in leitor.pages)
    except ErroArquivo:
        raise
    except Exception:
        raise ErroArquivo("PDF_ILEGIVEL", "Não conseguimos abrir este PDF. Envie o extrato em OFX ou CSV.")
    txs, dia = [], None
    for bruta in texto.splitlines():
        linha = " ".join(bruta.split())
        cab = RE_DIA_PDF.match(_sem_acento(linha))
        if cab:  # bancos que agrupam por dia: "01 DEZ 2025"
            dia = date(int(cab[3]), MESES[cab[2]], int(cab[1]))
            linha = linha[cab.end():].strip()
            if not linha:
                continue
        m = RE_LINHA_PDF.match(linha)
        if not m or not m["desc"] or IGNORAR_PDF.search(_sem_acento(m["desc"])):
            continue
        if m["data"]:
            partes = m["data"].split("/")
            if len(partes) == 3:
                try:
                    dia = _data(m["data"])
                except ValueError:
                    continue
            else:  # sem ano: o mais recente que não passe de hoje
                d, mes = int(partes[0]), int(partes[1])
                try:
                    dia = date(hoje.year if (mes, d) <= (hoje.month, hoje.day) else hoje.year - 1, mes, d)
                except ValueError:
                    continue
        if dia is None:
            continue
        valores = re.findall(rf"(?:{RE_VALOR})\s*[CD]?", m["valores"])
        try:
            v = _valor(valores[0])  # com dois números, o segundo é o saldo do dia
        except (ValueError, IndexError):
            continue
        txs.append({"data": dia, "valor": v, "descricao": m["desc"]})
    return txs


# ---------- entrada principal ----------

def ler(conteudo: bytes, hoje: date | None = None) -> tuple[str, list[dict]]:
    """(formato, transações). Cada transação: data, valor (com sinal) e descrição. Levanta ErroArquivo."""
    hoje = hoje or date.today()
    if not conteudo:
        raise ErroArquivo("VAZIO", "O arquivo está vazio.")
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ErroArquivo("GRANDE_DEMAIS", "O arquivo passa de 10 MB. Envie só o extrato da conta.")
    fmt = formato(conteudo)
    try:
        txs = {"OFX": _ofx, "CSV": _csv}[fmt](conteudo) if fmt != "PDF" else _pdf(conteudo, hoje)
    except ErroArquivo:
        raise
    except Exception:
        txs = []
    txs = [t for t in txs if t["valor"] and t["data"] <= hoje]
    dica = " Tente baixar em OFX ou CSV." if fmt == "PDF" else " Confira se é o extrato da conta, em OFX, CSV ou PDF."
    nao_lido = ErroArquivo("NAO_LIDO_" + fmt, "Não conseguimos ler as transações deste arquivo." + dica)
    if len(txs) < 3:
        raise nao_lido
    meses = meses_cobertos(txs)
    if meses < MESES_MINIMOS:  # leu, mas o período é curto: diz isso, que é o que a pessoa consegue resolver
        raise ErroArquivo("POUCOS_MESES", f"O extrato cobre só {meses} {'mês' if meses == 1 else 'meses'}. "
                                          "Baixe o extrato dos últimos 12 meses e envie de novo.")
    if len(txs) < TRANSACOES_MINIMAS:
        raise nao_lido
    return fmt, txs


def meses_cobertos(txs: list[dict]) -> int:
    datas = [t["data"] for t in txs]
    return round((max(datas) - min(datas)).days / 30.44) if datas else 0


def download(txs: list[dict], banco: str, chave: str, hoje: date | None = None) -> dict:
    """O extrato no formato do download da Pluggy, para pseudonimizar e juntar com os outros bancos.
    `chave`: identifica esta conta (mesmo banco enviado de novo substitui o anterior)."""
    conta = "arquivo-" + hashlib.sha256(f"{chave}:{banco}".encode()).hexdigest()[:24]
    lista = []
    for n, t in enumerate(sorted(txs, key=lambda t: t["data"])):
        entrada = t["valor"] > 0
        doc = RE_DOC.search(t["descricao"] or "")
        lado = {"documentNumber": {"type": "CPF" if len(re.sub(r"\D", "", doc[1])) == 11 else "CNPJ",
                                   "value": doc[1]}} if doc else None
        lista.append({
            "id": f"{conta}:{n}:{t['data']}:{t['valor']}", "date": t["data"].isoformat(),
            "amount": abs(t["valor"]), "type": "CREDIT" if entrada else "DEBIT", "status": "POSTED",
            "description": t["descricao"], "category": None,
            "paymentData": ({"payer" if entrada else "receiver": lado} if lado else None),
        })
    return {"baixado_em": (hoje or date.today()).isoformat(),
            "contas": [{"id": conta, "type": "BANK", "subtype": "CHECKING_ACCOUNT", "currencyCode": "BRL",
                        "taxNumber": None}],
            "transacoes": {conta: lista}, "faturas": {}, "emprestimos": []}
