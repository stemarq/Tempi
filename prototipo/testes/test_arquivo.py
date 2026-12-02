"""Extrato enviado em arquivo (OFX, CSV, PDF): leitura, proteção antes de gravar e o caminho pelo servidor."""

import json
import sys
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import conectar  # noqa: E402
import dashboard  # noqa: E402
import test_conectar as tc  # noqa: E402
from tempi.fontes import arquivo, coleta  # noqa: E402

HOJE = date(2026, 12, 1)
CHAVE = b"k" * 32
NOME = "MARIA SOUZA"
CPF = "123.456.789-00"


def movimentos(meses=12):
    """Salário, aluguel e um Pix de uma pessoa (com nome e CPF na descrição), todo mês."""
    out = []
    for k in range(meses):
        mes = date(HOJE.year, HOJE.month, 1) - timedelta(days=30 * k)
        out += [(mes.replace(day=5), 3200.00, "SALARIO EMPRESA XYZ"),
                (mes.replace(day=10), -1250.00, "ALUGUEL APTO"),
                (mes.replace(day=15), 350.00, f"PIX RECEBIDO {NOME} {CPF}"),
                (mes.replace(day=20), -89.90, "MERCADO BOM PRECO")]
    return [m for m in out if m[0] <= HOJE]


def ofx(movs):
    blocos = "".join(f"<STMTTRN><TRNTYPE>{'CREDIT' if v > 0 else 'DEBIT'}<DTPOSTED>{d:%Y%m%d}120000[-3:BRT]"
                     f"<TRNAMT>{v:.2f}<FITID>{i}<MEMO>{desc}</STMTTRN>\n" for i, (d, v, desc) in enumerate(movs))
    return ("OFXHEADER:100\nDATA:OFXSGML\nCHARSET:1252\n\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS>"
            f"<BANKTRANLIST>\n{blocos}</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>").encode("cp1252")


def br(v):
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def csv_br(movs):
    linhas = ["Extrato da conta corrente", "Agência 0001 Conta 12345-6", "",
              "Data Lançamento;Histórico;Descrição;Valor;Saldo"]
    linhas += [f"{d:%d/%m/%Y};Pix;{desc};{br(v)};{br(1000)}" for d, v, desc in movs]
    return "\n".join(linhas).encode("cp1252")


def csv_credito_debito(movs):
    linhas = ["date,title,credit,debit"]
    linhas += [f"{d:%Y-%m-%d},{desc},{v if v > 0 else ''},{-v if v < 0 else ''}" for d, v, desc in movs]
    return "\n".join(linhas).encode()


def pdf(linhas):
    """PDF mínimo com uma linha de texto por linha (só para teste)."""
    conteudo = "BT /F1 9 Tf 11 TL 40 800 Td " + " ".join(
        "(" + l.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*" for l in linhas) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 5000] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(conteudo.encode('latin-1'))} >>\nstream\n{conteudo}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    saida, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        pos.append(len(saida))
        saida += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(saida)
    saida += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    saida += "".join(f"{p:010d} 00000 n \n" for p in pos).encode()
    saida += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return saida


def pdf_extrato(movs):
    linhas = ["BANCO EXEMPLO - EXTRATO", "Data Histórico Valor Saldo", "SALDO ANTERIOR 1.000,00"]
    linhas += [f"{d:%d/%m/%Y} {desc} {br(v)} {br(1000)}" for d, v, desc in movs]
    return pdf(linhas)


class TestLer(unittest.TestCase):
    def conferir(self, fmt, conteudo):
        f, txs = arquivo.ler(conteudo, hoje=HOJE)
        self.assertEqual(f, fmt)
        esperado = movimentos()
        self.assertEqual(len(txs), len(esperado))
        self.assertAlmostEqual(sum(t["valor"] for t in txs), sum(v for _, v, _ in esperado), places=2)
        self.assertEqual(min(t["data"] for t in txs), min(d for d, _, _ in esperado))
        return txs

    def test_ofx(self):
        self.conferir("OFX", ofx(movimentos()))

    def test_csv_brasileiro_com_titulo_e_saldo(self):
        txs = self.conferir("CSV", csv_br(movimentos()))
        self.assertIn("ALUGUEL", " ".join(t["descricao"] for t in txs))  # pegou a descrição, não o "Pix"

    def test_csv_com_credito_e_debito_separados(self):
        self.conferir("CSV", csv_credito_debito(movimentos()))

    def test_pdf(self):
        txs = self.conferir("PDF", pdf_extrato(movimentos()))
        self.assertFalse(any("SALDO" in t["descricao"] for t in txs))

    def test_pdf_agrupado_por_dia_sem_ano_na_linha(self):
        linhas = []
        for d, v, desc in movimentos():
            mes = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"][d.month - 1]
            linhas += [f"{d.day:02d} {mes} {d.year}", f"{desc} {br(abs(v))}{' D' if v < 0 else ''}"]
        self.conferir("PDF", pdf(linhas))

    def test_valores(self):
        for texto, v in [("1.234,56", 1234.56), ("-1.234,56", -1234.56), ("R$ -12,00", -12.0), ("12,00 D", -12.0),
                         ("(12,00)", -12.0), ("1234.56", 1234.56), ("1,234.56", 1234.56)]:
            self.assertAlmostEqual(arquivo._valor(texto), v, msg=texto)

    def test_poucos_meses(self):
        with self.assertRaises(arquivo.ErroArquivo) as e:
            arquivo.ler(ofx(movimentos(meses=3)), hoje=HOJE)
        self.assertEqual(e.exception.codigo, "POUCOS_MESES")

    def test_arquivo_que_nao_e_extrato(self):
        for conteudo, codigo in [(b"", "VAZIO"), (b"ola\nisto nao e extrato", "NAO_LIDO_CSV"),
                                 (pdf(["Contrato de aluguel", "Cláusula primeira"]), "NAO_LIDO_PDF"),
                                 (b"%PDF-1.4 quebrado", "PDF_ILEGIVEL")]:
            with self.assertRaises(arquivo.ErroArquivo, msg=codigo) as e:
                arquivo.ler(conteudo, hoje=HOJE)
            self.assertEqual(e.exception.codigo, codigo)

    def test_grande_demais(self):
        with self.assertRaises(arquivo.ErroArquivo) as e:
            arquivo.ler(b"x" * (arquivo.TAMANHO_MAXIMO + 1))
        self.assertEqual(e.exception.codigo, "GRANDE_DEMAIS")


class TestGravar(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self._chave = unittest.mock.patch.object(coleta, "carregar_chave", lambda: CHAVE)
        self._chave.start()

    def tearDown(self):
        self._chave.stop()
        self.tmp.cleanup()

    def test_grava_so_protegido(self):
        r = coleta.processar_arquivo(ofx(movimentos()), "Itaú", "cliente-abc", {"ia": False, "termo": "v3"},
                                     self.pasta)
        self.assertEqual((r["formato"], r["contas"]), ("OFX", 1))
        gravado = (self.pasta / f"participante_{r['codigo']}.json").read_text(encoding="utf-8")
        for proibido in ("MARIA", "SOUZA", "123.456.789-00", "12345678900", "ALUGUEL", "SALARIO", "Itaú"):
            self.assertNotIn(proibido, gravado)
        dados = json.loads(gravado)
        self.assertTrue(dados["pseudonimizado"])
        txs = next(iter(dados["transacoes"].values()))
        pix = [t for t in txs if t["type"] == "CREDIT" and t["amount"] == 350.0]
        # o CPF da descrição virou código do mesmo tamanho, igual em todo mês (a previsão agrupa por ele)
        docs = {t["paymentData"]["payer"]["documentNumber"]["value"] for t in pix}
        self.assertEqual(len(docs), 1)
        self.assertEqual(len(docs.pop()), 11)

    def test_mesmo_codigo_que_os_outros_bancos(self):
        r = coleta.processar_arquivo(csv_br(movimentos()), "Inter", "cliente-abc", {"ia": False}, self.pasta,
                                     codigo="BCDFGHJK")
        self.assertEqual(r["codigo"], "BCDFGHJK")
        self.assertTrue((self.pasta / "participante_BCDFGHJK.json").exists())

    def test_mesmo_banco_de_novo_substitui(self):
        for _ in range(2):
            r = coleta.processar_arquivo(ofx(movimentos()), "Itaú", "cliente-abc", {"ia": False}, self.pasta)
        dados = json.loads((self.pasta / f"participante_{r['codigo']}.json").read_text(encoding="utf-8"))
        self.assertEqual(len(dados["contas"]), 1)
        self.assertEqual(len(next(iter(dados["transacoes"].values()))), len(movimentos()))


class TestBancoCanonico(unittest.TestCase):
    def test_mesmo_banco_com_outro_nome_conta_uma_vez(self):
        self.assertEqual(dashboard.banco_canonico("Itaú"), dashboard.banco_canonico("Itaú Unibanco"))
        self.assertEqual(dashboard.banco_canonico("Banco Inter"), dashboard.banco_canonico("Inter"))
        self.assertNotEqual(dashboard.banco_canonico("Banco do Brasil"), dashboard.banco_canonico("Banco Inter"))
        d = {"itens_ok": ["a", "b"], "nomes": {"a": "Itaú Unibanco", "b": "Itaú"}}
        self.assertFalse(dashboard.qualificado(d))
        d["nomes"]["b"] = "Nubank"
        self.assertTrue(dashboard.qualificado(d))


class TestServidorArquivo(tc.TestPainel):
    def setUp(self):
        super().setUp()
        self._chave = unittest.mock.patch.object(coleta, "carregar_chave", lambda: CHAVE)
        self._chave.start()
        self.c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": self.c})

    def tearDown(self):
        self._chave.stop()
        super().tearDown()

    def enviar(self, conteudo, banco="Itaú", c=None):
        req = urllib.request.Request(self.url + "/api/extrato", conteudo, {
            "Content-Type": "application/octet-stream", "X-Convite": c or self.c, "X-Banco": quote(banco)})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_precisa_de_consentimento_e_convite(self):
        self.assertEqual(self.enviar(ofx(movimentos()))[0], 400)  # ainda não consentiu
        self.assertEqual(self.enviar(ofx(movimentos()), c="inventado-inventado")[0], 403)
        st, s = self.post("/api/consentimento", dict(tc.CONSENT, c=self.c))
        self.assertEqual((st, s["consentiu"]), (200, True))
        self.assertEqual(self.api.tokens, [])  # sem abrir a Pluggy
        self.assertEqual(self.enviar(ofx(movimentos()), banco="")[0], 400)

    def test_extrato_vale_como_banco(self):
        self.post("/api/consentimento", dict(tc.CONSENT, c=self.c))
        st, s = self.enviar(ofx(movimentos()), banco="Itaú")
        self.assertEqual(st, 200, s)
        self.assertEqual(s["bancos"], [{"nome": "Itaú", "estado": "ok", "arquivo": True}])
        self.assertTrue(s["codigo"])
        d = conectar.ler_convites()[self.c]
        self.assertEqual(len(d["arquivos"]), 1)
        self.assertEqual(d["itens_ok"], d["arquivos"])
        self.assertNotIn("itens", d)  # não é conexão da Pluggy
        # só um banco: pode responder que só tem um
        self.assertEqual(self.post("/api/segundo_banco", {"c": self.c, "resposta": "so_tem_um"})[0], 200)
        # depois conecta outro pela Pluggy: vai para o mesmo arquivo da pessoa e qualifica
        self.post("/api/item", {"c": self.c, "item_id": tc.ITEM, "nome": "Nubank"})
        s = self.esperar_ok(self.c)
        self.assertEqual(s["segundo_banco"], "conectou")
        dash = self.admin("/api/dashboard")[1]
        self.assertEqual((dash["meta"]["qualificados"], dash["meta"]["com_arquivo"]), (1, 1))
        self.assertEqual(dash["conexoes"]["arquivos"], [{"formato": "OFX", "ok": 1, "erro": 0}])

    def test_mesmo_banco_por_arquivo_e_pluggy_nao_qualifica(self):
        self.post("/api/consentimento", dict(tc.CONSENT, c=self.c))
        self.enviar(csv_br(movimentos()), banco="Itaú")
        self.post("/api/item", {"c": self.c, "item_id": tc.ITEM, "nome": "Itaú Unibanco"})
        self.assertIsNone(self.esperar_ok(self.c)["segundo_banco"])
        self.assertFalse(dashboard.qualificado(conectar.ler_convites()[self.c]))

    def test_erro_aparece_para_a_pessoa_e_no_dashboard(self):
        self.post("/api/consentimento", dict(tc.CONSENT, c=self.c))
        st, r = self.enviar(ofx(movimentos(meses=2)))
        self.assertEqual(st, 400)
        self.assertIn("12 meses", r["erro"])
        dash = self.admin("/api/dashboard")[1]["conexoes"]
        self.assertEqual(dash["erros_arquivo"], [{"codigo": "POUCOS_MESES", "n": 1}])
        self.assertEqual(dash["arquivos"], [{"formato": "OFX", "ok": 0, "erro": 1}])

    def test_reinicio_e_exclusao(self):
        self.post("/api/consentimento", dict(tc.CONSENT, c=self.c))
        codigo = self.enviar(pdf_extrato(movimentos()), banco="Caixa")[1]["codigo"]
        self.assertTrue(list(conectar.PASTA.glob(f"*_{codigo}.json")))
        self.srv.sessoes.clear()  # o servidor reiniciou: o extrato continua aparecendo
        s = self.post("/api/sessao", {"c": self.c})[1]
        self.assertEqual(s["bancos"], [{"nome": "Caixa", "estado": "ok", "arquivo": True}])
        st, r = self.post("/api/sair", {"c": self.c})
        self.assertEqual((st, r["conexoes"]), (200, 0))
        self.assertEqual(self.api.apagados, [])  # extrato por arquivo não tem nada na Pluggy
        self.assertEqual(list(conectar.PASTA.glob(f"*_{codigo}.json")), [])

    def test_arquivo_grande_recusado_sem_ler(self):
        self.post("/api/consentimento", dict(tc.CONSENT, c=self.c))
        req = urllib.request.Request(self.url + "/api/extrato", b"x", {
            "X-Convite": self.c, "X-Banco": "Itaú", "Content-Length": str(arquivo.TAMANHO_MAXIMO + 1)})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        self.assertEqual(e.exception.code, 413)


if __name__ == "__main__":
    unittest.main()
