"""Pseudonimização do extrato da Pluggy, feita logo após o download.

O que sai do arquivo:
- nomes (titular, quem paga, quem recebe, estabelecimentos);
- descrições livres das transações;
- números de conta, agência, contrato e cartão;
- referências de Pix e boleto.

O que é trocado por código:
- CPF e CNPJ viram outro número do mesmo tamanho, sempre igual para o mesmo
  documento. O modelo continua sabendo que é "sempre a mesma origem" e se é
  pessoa (11 dígitos) ou empresa (14), mas não quem é.
- Nomes viram "PESSOA XXXXX" ou "EMPRESA XXXXX".
- A descrição vira um código, exceto os sinais que o modelo usa: pagamento de
  fatura e aplicação ou resgate de investimento.

O que fica: datas, valores, tipo (entrada ou saída), categoria da Pluggy, meio
de pagamento (Pix, TED, boleto), o código do banco do outro lado (ISPB, que
identifica a instituição, não a pessoa) e vencimento e valor das faturas.

Os códigos usam HMAC-SHA256 com uma chave guardada fora da pasta de dados
(`.chave_pseudonimos`, no .gitignore). Sem a chave, não dá para refazer a ligação
entre código e pessoa. Apagar a chave torna os códigos irreversíveis.

Uso para arquivos já baixados:
    python -m tempi.fontes.pseudonimizar dados_reais/arquivo.json [--apagar-original]
"""

import argparse
import hashlib
import hmac
import os
import re
import secrets
import unicodedata
from pathlib import Path

from . import pluggy
from .extrato import RE_CARTAO, RE_INTERNO

CHAVE_PADRAO = Path(__file__).resolve().parents[2] / ".chave_pseudonimos"
LETRAS = "BCDFGHJKLMNPQRSTVWXZ"  # sem vogais: o código nunca forma uma palavra


def carregar_chave(caminho: Path = CHAVE_PADRAO) -> bytes:
    """Lê a chave; cria uma nova na primeira vez."""
    if os.environ.get("TEMPI_CHAVE_PSEUDONIMOS"):
        return bytes.fromhex(os.environ["TEMPI_CHAVE_PSEUDONIMOS"])
    if not caminho.exists():
        caminho.write_text(secrets.token_hex(32), encoding="utf-8")
    return bytes.fromhex(caminho.read_text(encoding="utf-8").strip())


class Pseudonimizador:
    def __init__(self, chave: bytes):
        self.chave = chave

    def _hash(self, tipo: str, valor: str) -> bytes:
        return hmac.new(self.chave, f"{tipo}:{valor}".encode(), hashlib.sha256).digest()

    def documento(self, valor: str | None) -> str | None:
        digitos = re.sub(r"[^0-9]", "", valor or "")
        if not digitos:
            return None
        h = int.from_bytes(self._hash("doc", digitos), "big")
        return str(h)[-len(digitos):].zfill(len(digitos))

    def letras(self, tipo: str, valor: str, n: int = 6) -> str:
        h = int.from_bytes(self._hash(tipo, valor), "big")
        out = []
        for _ in range(n):
            h, r = divmod(h, len(LETRAS))
            out.append(LETRAS[r])
        return "".join(out)

    def nome(self, doc: str | None, nome: str | None) -> str:
        """Nome legível sem identificar: PESSOA/EMPRESA + código do documento (ou do nome)."""
        digitos = re.sub(r"[^0-9]", "", doc or "")
        base = digitos or _normaliza(nome)
        if not base:
            return ""
        tipo = "PESSOA" if len(digitos) == 11 else "EMPRESA" if digitos else "CONTRAPARTE"
        return f"{tipo} {self.letras('nome', base)}"

    def descricao(self, tx: dict) -> str:
        """Mantém só os sinais que o modelo usa; o resto vira um código estável."""
        texto = _normaliza((tx.get("description") or "") + " " + (tx.get("category") or ""))
        if RE_CARTAO.search(texto):
            return "PAGAMENTO FATURA"
        if RE_INTERNO.search(texto):
            return "APLICACAO OU RESGATE"
        limpa = " ".join(re.sub(r"[^A-Z ]", " ", _normaliza(tx.get("description"))).split())
        return f"DESC {self.letras('desc', limpa)}" if limpa else ""

    # ---------- partes do download ----------

    def _lado(self, lado: dict | None) -> dict | None:
        if not lado:
            return lado
        doc = (lado.get("documentNumber") or {})
        novo = {"routingNumberISPB": lado.get("routingNumberISPB"),
                "name": self.nome(doc.get("value"), lado.get("name"))}
        if doc.get("value"):
            novo["documentNumber"] = {"type": doc.get("type"), "value": self.documento(doc["value"])}
        return novo

    def transacao(self, tx: dict) -> dict:
        pd_ = tx.get("paymentData") or None
        merch = tx.get("merchant") or None
        cc = tx.get("creditCardMetadata") or None
        return {
            "id": self.letras("tx", tx.get("id", ""), 12),
            "date": tx.get("date"), "amount": tx.get("amount"), "type": tx.get("type"),
            "status": tx.get("status"), "category": tx.get("category"), "categoryId": tx.get("categoryId"),
            "operationType": tx.get("operationType"), "currencyCode": tx.get("currencyCode"),
            "description": self.descricao(tx),
            "paymentData": None if not pd_ else {
                "payer": self._lado(pd_.get("payer")), "receiver": self._lado(pd_.get("receiver")),
                "paymentMethod": pd_.get("paymentMethod"),
            },
            "merchant": None if not merch else {
                "cnpj": self.documento(merch.get("cnpj")), "category": merch.get("category"),
                "cnae": merch.get("cnae"), "businessName": self.nome(merch.get("cnpj"), merch.get("businessName")),
            },
            "creditCardMetadata": None if not cc else {
                k: cc.get(k) for k in ("installmentNumber", "totalInstallments", "totalAmount", "payeeMCC")},
        }

    def conta(self, c: dict) -> dict:
        return {"id": self.letras("conta", c["id"], 12), "type": c.get("type"), "subtype": c.get("subtype"),
                "currencyCode": c.get("currencyCode"), "taxNumber": self.documento(c.get("taxNumber"))}

    def fatura(self, f: dict) -> dict:
        return {k: f.get(k) for k in ("dueDate", "billClosingDate", "totalAmount", "minimumPaymentAmount")}

    def emprestimo(self, e: dict) -> dict:
        return {k: e.get(k) for k in ("type", "contractAmount", "dueDate", "installments")}

    def download(self, dados: dict) -> dict:
        ids = {c["id"]: self.letras("conta", c["id"], 12) for c in dados["contas"]}
        return {
            "pseudonimizado": True,
            "baixado_em": dados.get("baixado_em"),
            "contas": [self.conta(c) for c in dados["contas"]],
            "transacoes": {ids[k]: [self.transacao(t) for t in v] for k, v in dados["transacoes"].items()},
            "faturas": {ids[k]: [self.fatura(f) for f in v] for k, v in dados.get("faturas", {}).items()},
            "emprestimos": [self.emprestimo(e) for e in dados.get("emprestimos", [])],
        }

    def participante(self, dados: dict) -> str:
        """Código do participante (a partir do CPF do titular), para nomear arquivos."""
        doc = next((c.get("taxNumber") for c in dados["contas"] if c.get("taxNumber")), "")
        return self.letras("participante", re.sub(r"[^0-9]", "", doc or "") or dados["contas"][0]["id"], 8)


def _normaliza(texto: str | None) -> str:
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().upper()


def pseudonimizar(dados: dict, chave: bytes | None = None) -> dict:
    return Pseudonimizador(chave or carregar_chave()).download(dados)


def main():
    ap = argparse.ArgumentParser(description="Pseudonimiza downloads da Pluggy já salvos.")
    ap.add_argument("arquivos", nargs="+")
    ap.add_argument("--apagar-original", action="store_true",
                    help="apaga o arquivo original depois de gravar a versão pseudonimizada")
    args = ap.parse_args()
    p = Pseudonimizador(carregar_chave())
    for a in map(Path, args.arquivos):
        dados = pluggy.ler(a)
        if dados.get("pseudonimizado"):
            print(f"{a}: já está pseudonimizado")
            continue
        destino = a.parent / f"participante_{p.participante(dados)}_{a.stem.split('_')[-1]}.json"
        pluggy.salvar(p.download(dados), destino)
        print(f"{a} -> {destino}")
        if args.apagar_original:
            a.unlink()
            print(f"  original apagado: {a}")


if __name__ == "__main__":
    main()
