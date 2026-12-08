"""Testa a conversão de um extrato no formato da Pluggy para o calendário (sem chamar a API)."""

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tempi.calendario import Calendario  # noqa: E402
from tempi.fontes import extrato  # noqa: E402


TITULAR = "98765432100"


def _tx(i, dia: date, valor: float, desc: str, doc: str | None = None, nome: str = "", tipo=None,
        ispb: str = "", categoria: str = ""):
    entrada = valor > 0
    tx = {"id": f"t{i}", "date": f"{dia.isoformat()}T15:00:00.000Z", "description": desc,
          "amount": valor, "type": tipo or ("CREDIT" if entrada else "DEBIT"), "status": "POSTED",
          "category": categoria, "paymentData": None, "merchant": None}
    if doc:
        outro = {"documentNumber": {"type": "CPF" if len(doc) == 11 else "CNPJ", "value": doc}, "name": nome,
                 "routingNumberISPB": ispb}
        eu = {"documentNumber": {"type": "CPF", "value": TITULAR}, "name": "TITULAR"}
        tx["paymentData"] = {"payer": outro, "receiver": eu} if entrada else {"payer": eu, "receiver": outro}
    return tx


def extrato_falso(meses=9, seed=0):
    """Um assalariado: salário dia 5, aluguel dia 10, luz ~dia 15, fatura dia 20, compras pequenas,
    transferência entre contas próprias e aplicação em CDB."""
    rng = np.random.default_rng(seed)
    t1, t2, k = [], [], 0
    for m in range(meses):
        ano, mes = 2026, 1 + m
        d = lambda dia: date(ano, mes, dia)
        k += 1; t1.append(_tx(k, d(5), 4500 + rng.normal(0, 50), "PIX RECEBIDO ACME LTDA", "12345678000190", "ACME LTDA"))
        k += 1; t1.append(_tx(k, d(10), -1500, "PIX ENVIADO JOAO PROPRIETARIO", "11122233344", "JOAO PROPRIETARIO"))
        k += 1; t1.append(_tx(k, d(14 + int(rng.integers(0, 3))), -(180 + rng.normal(0, 20)), "PAGAMENTO BOLETO ENEL", "99888777000155", "ENEL"))
        k += 1; t1.append(_tx(k, d(20), -(900 + rng.normal(0, 150)), "PAGAMENTO FATURA CARTAO"))
        for dia in range(1, 29, 2):  # compras pequenas em lugares variados
            k += 1; t1.append(_tx(k, d(dia), -float(rng.uniform(15, 60)), f"COMPRA CARTAO DEBITO LOJA {chr(65 + dia % 26)}{chr(65 + m)}"))
        k += 1; t1.append(_tx(k, d(6), -1000, "TRANSF ENTRE CONTAS"))          # sai da conta 1...
        k += 1; t2.append(_tx(k, d(6), 1000, "TRANSF RECEBIDA"))                # ...e entra na conta 2
        k += 1; t2.append(_tx(k, d(7), -500, "APLICACAO CDB"))
        # dinheiro vindo de uma conta própria no Itaú (não conectado), todo mês
        k += 1; t1.append(_tx(k, d(8), 600, "TRANSFERENCIA RECEBIDA", TITULAR, "TITULAR", ispb="60701190",
                              categoria="Same person transfer"))
        # Pix de amigos diferentes, cada um em um mês só
        k += 1; t1.append(_tx(k, d(12), 30 + m, "PIX RECEBIDO", f"1000000000{m}", f"AMIGO {m}"))
        k += 1; t1.append(_tx(k, d(13), -(20 + m), "PIX ENVIADO", f"2000000000{m}", f"COLEGA {m}"))
    hoje = date(2026, meses, 18)
    t1 = [t for t in t1 if t["date"][:10] <= hoje.isoformat()]
    faturas = [{"dueDate": f"2026-{1 + m:02d}-20T00:00:00.000Z", "totalAmount": 900} for m in range(meses)]
    return {"contas": [{"id": "c1", "type": "BANK", "taxNumber": TITULAR}, {"id": "c2", "type": "BANK"},
                       {"id": "cc", "type": "CREDIT"}],
            "transacoes": {"c1": t1, "c2": t2, "cc": []}, "faturas": {"cc": faturas}, "emprestimos": []}, hoje


class TestExtrato(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dados, cls.hoje = extrato_falso()
        cls.ex = extrato.montar([dados], hoje=cls.hoje)
        cls.cal = Calendario(cls.ex)

    def test_fluxos_reconhecidos(self):
        nomes = list(self.ex.descricao[0])
        self.assertEqual(self.ex.fluxo_cartao, 0)
        self.assertEqual(nomes[0], "FATURA DO CARTÃO")
        self.assertIn("ACME LTDA", nomes)
        self.assertIn("JOAO PROPRIETARIO", nomes)
        self.assertEqual(self.ex.dia_venc_cartao[0], 20)

    def test_remove_movimentos_internos(self):
        # nem a transferência entre contas nem a aplicação aparecem como fluxo ou gasto
        self.assertFalse(any("TRANSF" in n or "CDB" in n for n in self.ex.descricao[0]))
        sobra = self.ex.sobra_mensal()[0, 1]
        self.assertAlmostEqual(sobra, 4500 + 600 + 31 - 21 - 1500 - 180 - 900 - 14 * 37.5, delta=350)

    def test_contas_proprias_nao_conectadas(self):
        nomes = list(self.ex.descricao[0])
        self.assertIn(extrato.NOMES_ESPECIAIS[extrato.CHAVE_PROPRIA], nomes)
        self.assertEqual(self.ex.bancos_nao_conectados[0], ["Itaú"])
        # 600 de ~5.130 que entram por mês vêm do Itaú
        self.assertAlmostEqual(self.ex.entrada_de_nao_conectados[0]["Itaú"], 0.12, delta=0.02)
        self.assertFalse(any(n == "TITULAR" for n in nomes))

    def test_pix_de_pessoas_agregado(self):
        nomes = list(self.ex.descricao[0])
        self.assertIn(extrato.NOMES_ESPECIAIS[extrato.CHAVE_PIX_IN], nomes)
        self.assertIn(extrato.NOMES_ESPECIAIS[extrato.CHAVE_PIX_OUT], nomes)
        self.assertFalse(any(n.startswith("AMIGO") or n.startswith("COLEGA") for n in nomes))
        # quem recebe Pix todo mês (o proprietário do aluguel) continua separado
        self.assertIn("JOAO PROPRIETARIO", nomes)

    def test_lojas_eventuais_viram_gasto_do_dia_a_dia(self):
        # as compras pequenas em lojas que aparecem em poucos meses não viram fluxo próprio
        self.assertFalse(any(n.startswith("LOJA") for n in self.ex.descricao[0]))
        self.assertGreater(self.ex.gasto_essencial[0].sum(), 9 * 14 * 15)

    def test_salario_mensal_e_gasto_diario(self):
        s = self.cal.estatisticas(self.ex.meses - 1)
        f = list(self.ex.descricao[0]).index("ACME LTDA")
        self.assertGreaterEqual(s["presenca"][0, f], 0.75)
        self.assertEqual(s["n_tipico"][0, f], 1)
        self.assertEqual(int(s["dia_tipico"][0, f]) + 1, 5)
        self.assertGreater(s["essencial_dia"][0], 10)

    def test_previsao_e_agenda(self):
        m = 5
        central, pess = self.cal.prever(m, 3, np.array([0]))
        real = self.ex.sobra_mensal()[0, m]
        self.assertLess(abs(central[0] - real), 400)
        self.assertLessEqual(pess[0], central[0])
        ag = self.cal.agenda(0, self.ex.meses - 1, self.ex.dias_no_ultimo_mes)
        self.assertTrue(ag["fluxo"].str.contains("FATURA").any())


if __name__ == "__main__":
    unittest.main()
