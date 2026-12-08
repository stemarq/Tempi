"""Testa os números do Dashboard: quem é qualificado, o funil e o que o servidor registra para ele."""

import json
import sys
import time
import unittest
import unittest.mock
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import conectar  # noqa: E402
import dashboard  # noqa: E402
import test_conectar as tc  # noqa: E402  (só o módulo: assim os testes de lá não rodam duas vezes)

CONSENT, ITEM = tc.CONSENT, tc.ITEM

AGORA = datetime(2026, 12, 2, 12, 0, 0)
ITEM2 = "22345678-1234-1234-1234-123456789abc"
ITEM3 = "32345678-1234-1234-1234-123456789abc"


def iso(d: datetime) -> str:
    return d.isoformat(timespec="seconds")


def convite(etapa: str = "criado", perfil: str = "clt", bancos=(), **extra) -> dict:
    """Um convite como em convites.json, até a etapa pedida."""
    d = {"criado": iso(AGORA - timedelta(days=2)), "expira": iso(AGORA + timedelta(days=12))}
    if etapa in ("aberto", "consentiu", "bancos"):
        d["aberto"] = iso(AGORA - timedelta(days=2, hours=-1))
    if etapa in ("consentiu", "bancos"):
        d["opcoes"] = {"ia": False, "termo": "v2", "perfil": perfil}
        d["consentiu"] = iso(AGORA - timedelta(days=2, hours=-2))
    if bancos:
        ids = [f"{i:08d}-0000-0000-0000-000000000000" for i in range(len(bancos))]
        d["itens"] = d["itens_ok"] = ids
        d["nomes"] = dict(zip(ids, bancos))
        d["concluido"] = iso(AGORA - timedelta(days=1))
    d.update(extra)
    return d


class TestQualificado(unittest.TestCase):
    def test_dois_bancos_diferentes_qualifica(self):
        self.assertTrue(dashboard.qualificado(convite("bancos", bancos=["Nubank", "Itaú"])))

    def test_um_banco_nao_qualifica(self):
        self.assertFalse(dashboard.qualificado(convite("bancos", bancos=["Nubank"])))
        self.assertFalse(dashboard.qualificado(convite("consentiu")))
        self.assertFalse(dashboard.qualificado({}))

    def test_mesmo_banco_duas_vezes_conta_uma(self):
        self.assertFalse(dashboard.qualificado(convite("bancos", bancos=["Nubank", "Nubank"])))
        self.assertTrue(dashboard.qualificado(convite("bancos", bancos=["Nubank", "Nubank", "Inter"])))

    def test_so_conta_banco_ok(self):
        d = convite("bancos", bancos=["Nubank"])
        d["itens"] = d["itens"] + [ITEM2]  # segundo banco registrado, mas a coleta não terminou ou deu erro
        d["nomes"][ITEM2] = "Itaú"
        self.assertFalse(dashboard.qualificado(d))

    def test_sem_nome_conta_pelo_item(self):
        d = {"itens_ok": [ITEM, ITEM2], "nomes": {ITEM: "Banco", ITEM2: "Banco"}}
        self.assertTrue(dashboard.qualificado(d))  # dois itens sem nome do conector: não dá para dizer que é o mesmo

    def test_dados_excluidos_nao_qualificam(self):
        self.assertFalse(dashboard.qualificado(convite("bancos", bancos=["Nubank", "Itaú"], excluido=iso(AGORA))))

    def test_cancelado_com_dados_continua_qualificado(self):
        self.assertTrue(dashboard.qualificado(convite("bancos", bancos=["Nubank", "Itaú"], cancelado=iso(AGORA))))


class TestSegundoBanco(unittest.TestCase):
    """Quem só tem um banco é participante válido: conta como concluído, não como qualificado."""

    def test_resposta(self):
        self.assertIsNone(dashboard.segundo_banco(convite("bancos", bancos=["Nubank"])))
        self.assertEqual(dashboard.segundo_banco(convite("bancos", bancos=["Nubank"], segundo_banco="so_tem_um")),
                         "so_tem_um")
        self.assertEqual(dashboard.segundo_banco(convite("bancos", bancos=["Nubank", "Itaú"])), "conectou")
        # respondeu "só tenho um" e depois conectou outro: vale o que aconteceu
        self.assertEqual(dashboard.segundo_banco(convite("bancos", bancos=["Nubank", "Itaú"], segundo_banco="so_tem_um")),
                         "conectou")

    def test_um_banco_e_concluido_mas_nao_qualificado(self):
        d = convite("bancos", bancos=["Nubank"], segundo_banco="so_tem_um")
        self.assertTrue(dashboard.concluido(d))
        self.assertFalse(dashboard.qualificado(d))
        self.assertFalse(dashboard.concluido(convite("consentiu")))
        self.assertFalse(dashboard.concluido(convite("bancos", bancos=["Nubank"], excluido=iso(AGORA))))

    def test_meta_separa_quem_tem_um_banco(self):
        convites = {
            "a" * 22: convite("bancos", bancos=["Nubank", "Itaú"]),
            "b" * 22: convite("bancos", bancos=["Nubank"], segundo_banco="so_tem_um"),
            "c" * 22: convite("bancos", bancos=["Nubank"], segundo_banco="so_tem_um"),
            "d" * 22: convite("bancos", bancos=["Inter"]),          # não respondeu
            "e" * 22: convite("bancos", bancos=["Nubank", "Nubank"]),  # mesmo banco duas vezes: 1 banco
            "f" * 22: convite("consentiu"),
            "g" * 22: convite("bancos", bancos=["Nubank"], segundo_banco="so_tem_um", excluido=iso(AGORA)),
        }
        m = dashboard.meta(convites, AGORA, 50, date(2026, 12, 15))
        self.assertEqual((m["qualificados"], m["concluidos"]), (1, 5))
        self.assertEqual((m["um_banco_so_tem_um"], m["um_banco_tem_outro"]), (2, 2))
        self.assertEqual(m["concluidos"], m["qualificados"] + m["um_banco_so_tem_um"] + m["um_banco_tem_outro"])


class TestMetaUmBanco(unittest.TestCase):
    """Com TEMPI_META_MIN_BANCOS=1 (o padrão), uma conta só já conta para a meta."""

    def convites(self):
        return {
            "dois00" + "x" * 16: convite("bancos", bancos=["Nubank", "Itaú"], qualificado=iso(AGORA - timedelta(hours=5)),
                                         primeiro_ok=iso(AGORA - timedelta(days=4))),
            "um0000" + "x" * 16: convite("bancos", bancos=["Nubank"], primeiro_ok=iso(AGORA - timedelta(hours=2))),
            "antigo" + "x" * 16: convite("bancos", bancos=["Inter"]),  # sem primeiro_ok: vale o concluido
            "nada00" + "x" * 16: convite("consentiu"),
            "apagou" + "x" * 16: convite("bancos", bancos=["Nubank"], excluido=iso(AGORA)),
        }

    def test_padrao_e_um_banco(self):
        with unittest.mock.patch.dict("os.environ", {"TEMPI_META_MIN_BANCOS": ""}):
            self.assertEqual(dashboard.config()["min_bancos"], 1)
        with unittest.mock.patch.dict("os.environ", {"TEMPI_META_MIN_BANCOS": "2"}):
            self.assertEqual(dashboard.config()["min_bancos"], 2)
        with unittest.mock.patch.dict("os.environ", {"TEMPI_META_MIN_BANCOS": "x"}):
            self.assertEqual(dashboard.config()["min_bancos"], 1)

    def test_meta_conta_quem_tem_um_banco(self):
        m = dashboard.meta(self.convites(), AGORA, 50, date(2026, 12, 15), minimo=1)
        self.assertEqual((m["qualificados"], m["faltam"], m["min_bancos"]), (3, 47, 1))
        self.assertEqual((m["dois_ou_mais"], m["concluidos"]), (1, 3))
        # ritmo pelo 1º banco: "dois00" entrou há 4 dias e fica fora da janela de 3 dias
        self.assertAlmostEqual(m["ritmo_atual"], 2 / 3)
        m2 = dashboard.meta(self.convites(), AGORA, 50, date(2026, 12, 15), minimo=2)
        self.assertEqual((m2["qualificados"], m2["min_bancos"]), (1, 2))

    def test_quem_tem_um_banco_nao_esta_parado(self):
        lista = dashboard.parados(self.convites(), AGORA, minimo=1)
        self.assertEqual([p["codigo"] for p in lista], ["nada00"])
        self.assertIn("um0000", [p["codigo"] for p in dashboard.parados(self.convites(), AGORA, minimo=2)])

    def test_montar_usa_a_configuracao(self):
        cfg = dict(dashboard.config(), min_bancos=1, meta=10)
        d = dashboard.montar(self.convites(), [], AGORA, cfg, {})
        self.assertEqual((d["meta"]["qualificados"], d["meta"]["min_bancos"]), (3, 1))
        cfg["min_bancos"] = 2
        self.assertEqual(dashboard.montar(self.convites(), [], AGORA, cfg, {})["meta"]["qualificados"], 1)


class TestBancosQueFaltam(unittest.TestCase):
    def test_tira_os_ja_conectados_com_qualquer_grafia(self):
        f = conectar.sem_os_conectados
        self.assertEqual(f(["Nubank", "Itaú", "ISPB 12345678"], ["Nu Pagamentos", "Banco"]), ["Itaú", "ISPB 12345678"])
        self.assertEqual(f(["Itaú"], ["Itaú Unibanco"]), [])
        self.assertEqual(f(["Nubank"], []), ["Nubank"])
        self.assertEqual(f([], ["Nubank"]), [])

class TestFunil(unittest.TestCase):
    def convites(self):
        return {
            "a" * 22: convite("criado"),
            "b" * 22: convite("aberto"),
            "c" * 22: convite("consentiu", perfil="aplicativo"),
            "d" * 22: convite("bancos", perfil="aplicativo", bancos=["Nubank"]),
            "e" * 22: convite("bancos", perfil="clt", bancos=["Nubank", "Itaú"]),
            "f" * 22: convite("bancos", perfil="clt", bancos=["Nubank", "Itaú", "Inter"]),
            "g" * 22: {"criado": iso(AGORA), "expira": iso(AGORA), "cancelado": iso(AGORA), "excluido": iso(AGORA)},
        }

    def test_contagem_acumulada(self):
        f = {l["etapa"]: l["n"] for l in dashboard.funil(self.convites())}
        self.assertEqual(f, {"criado": 6, "aberto": 5, "consentiu": 4, "1 banco ok": 3, "2+ bancos ok": 2})

    def test_conversao_sobre_a_etapa_anterior(self):
        f = dashboard.funil(self.convites())
        self.assertIsNone(f[0]["conversao"])
        self.assertAlmostEqual(f[1]["conversao"], 5 / 6)
        self.assertAlmostEqual(f[4]["conversao"], 2 / 3)

    def test_excluidos_ficam_fora(self):
        self.assertIsNone(dashboard.etapa(self.convites()["g" * 22]))
        self.assertEqual(dashboard.montar(self.convites(), [], AGORA, dashboard.config(), {})["excluidos"], 1)

    def test_funil_vazio_sem_divisao_por_zero(self):
        f = dashboard.funil({})
        self.assertEqual([l["n"] for l in f], [0] * 5)
        self.assertEqual([l["conversao"] for l in f[1:]], [0.0] * 4)

    def test_mesmo_banco_duas_vezes_fica_em_1_banco(self):
        f = {l["etapa"]: l["n"] for l in dashboard.funil({"x" * 22: convite("bancos", bancos=["Nubank", "Nubank"])})}
        self.assertEqual((f["1 banco ok"], f["2+ bancos ok"]), (1, 0))

    def test_por_perfil_comeca_no_consentimento(self):
        linhas = {p["perfil"]: p for p in dashboard.funil_por_perfil(self.convites(), {"clt": "CLT"})}
        self.assertEqual(set(linhas), {"clt", "aplicativo"})
        self.assertEqual([e["n"] for e in linhas["clt"]["etapas"]], [2, 2, 2])
        self.assertEqual([e["n"] for e in linhas["aplicativo"]["etapas"]], [2, 1, 0])
        self.assertEqual(linhas["aplicativo"]["etapas"][1]["conversao"], 0.5)
        self.assertEqual(linhas["clt"]["rotulo"], "CLT")
        self.assertEqual(linhas["aplicativo"]["rotulo"], "aplicativo")  # sem rótulo conhecido, fica o código


class TestMeta(unittest.TestCase):
    def test_contagem_dias_e_ritmos(self):
        convites = {
            "a" * 22: convite("bancos", bancos=["A", "B"], qualificado=iso(AGORA - timedelta(hours=10))),
            "b" * 22: convite("bancos", bancos=["A", "B"], qualificado=iso(AGORA - timedelta(days=2))),
            "c" * 22: convite("bancos", bancos=["A", "B"], qualificado=iso(AGORA - timedelta(days=5))),
            "d" * 22: convite("bancos", bancos=["A"]),
        }
        m = dashboard.meta(convites, AGORA, 50, date(2026, 12, 15))
        self.assertEqual((m["qualificados"], m["faltam"], m["dias_restantes"]), (3, 47, 14))
        self.assertAlmostEqual(m["ritmo_necessario"], 47 / 14)
        self.assertAlmostEqual(m["ritmo_atual"], 2 / 3)  # só os dois dos últimos 3 dias
        self.assertTrue(m["abaixo"])

    def test_prazo_e_meta_atingida(self):
        self.assertEqual(dashboard.dias_restantes(date(2026, 12, 15), date(2026, 12, 15)), 1)
        self.assertEqual(dashboard.dias_restantes(date(2026, 12, 15), date(2026, 12, 16)), 0)
        m = dashboard.meta({"a" * 22: convite("bancos", bancos=["A", "B"])}, AGORA, 1, date(2026, 12, 15))
        self.assertEqual((m["faltam"], m["abaixo"]), (0, False))
        m = dashboard.meta({}, datetime(2026, 12, 16), 5, date(2026, 12, 15))
        self.assertIsNone(m["ritmo_necessario"])
        self.assertTrue(m["abaixo"])


class TestParadosConexoesSaude(unittest.TestCase):
    def test_parados_ordem_e_destaque(self):
        convites = {
            "novo00" + "x" * 16: convite("criado", criado=iso(AGORA - timedelta(hours=3))),
            "velho0" + "x" * 16: convite("aberto"),
            "passo0" + "x" * 16: convite("bancos", bancos=["Nubank"], faltam=["Itaú"],
                                         concluido=iso(AGORA - timedelta(hours=30))),
            "pronto" + "x" * 16: convite("bancos", bancos=["Nubank", "Itaú"]),
            "cancel" + "x" * 16: convite("aberto", cancelado=iso(AGORA)),
            "vencid" + "x" * 16: convite("aberto", expira=iso(AGORA - timedelta(hours=1))),
            "agora0" + "x" * 16: convite("consentiu"),
            "sotem1" + "x" * 16: convite("bancos", bancos=["Nubank"], segundo_banco="so_tem_um"),
        }
        lista = dashboard.parados(convites, AGORA, conectando={"agora0" + "x" * 16})
        # "sotem1" respondeu que só tem um banco: terminou, não está parado
        self.assertEqual([p["codigo"] for p in lista], ["passo0", "velho0", "novo00"])
        self.assertTrue(lista[0]["um_passo"])
        self.assertEqual(lista[0]["bancos_faltando"], 1)
        self.assertTrue(lista[1]["mais_de_24h"])
        self.assertFalse(lista[2]["mais_de_24h"])

    def test_conexoes_por_banco(self):
        eventos = [
            {"t": "2026-12-01T10:00:00", "tipo": "coleta", "banco": "Nubank", "ok": True, "duracao_s": 60},
            {"t": "2026-12-01T11:00:00", "tipo": "coleta", "banco": "Nubank", "ok": True, "duracao_s": 120},
            {"t": "2026-12-01T12:00:00", "tipo": "coleta", "banco": "Itaú", "ok": False, "erro": "USER_INPUT_TIMEOUT"},
            {"t": "2026-12-01T13:00:00", "tipo": "coleta", "banco": "Itaú", "ok": False, "erro": "USER_INPUT_TIMEOUT"},
            {"t": "2026-12-01T13:00:00", "tipo": "webhook", "ok": True},
        ]
        c = dashboard.conexoes(eventos)
        self.assertEqual(c["bancos"], [{"banco": "Itaú", "ok": 0, "erro": 2}, {"banco": "Nubank", "ok": 2, "erro": 0}])
        self.assertEqual(c["erros"], [{"codigo": "USER_INPUT_TIMEOUT", "n": 2}])
        self.assertEqual(c["tempo_medio_s"], 90)

    def test_saude(self):
        eventos = [{"t": iso(AGORA - timedelta(hours=30)), "tipo": "webhook", "ok": False},
                   {"t": iso(AGORA - timedelta(hours=2)), "tipo": "webhook", "ok": False},
                   {"t": iso(AGORA - timedelta(hours=1)), "tipo": "webhook", "ok": True}]
        convites = {"vence0" + "x" * 16: convite("aberto", expira=iso(AGORA + timedelta(days=2))),
                    "longe0" + "x" * 16: convite("aberto")}
        s = dashboard.saude(eventos, convites, AGORA, date(2026, 12, 15), {"ativo": True})
        self.assertEqual(s["ultimo_webhook"], iso(AGORA - timedelta(hours=1)))
        self.assertEqual(s["webhooks_erro_24h"], 1)
        self.assertEqual(s["vencem_3_dias"], ["vence0"])
        self.assertEqual(s["trial_dias"], 14)

    def test_eventos_ignora_linha_cortada(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            arq = Path(tmp) / "eventos.jsonl"
            arq.write_text('{"tipo": "webhook", "ok": true}\n{"tipo": "col', encoding="utf-8")
            self.assertEqual(dashboard.ler_eventos(arq), [{"tipo": "webhook", "ok": True}])


class TestServidorDashboard(tc.TestPainel):
    """O servidor grava o que o Dashboard usa, e o Dashboard só abre com o mesmo login do painel."""

    def setUp(self):
        super().setUp()
        self._tunel = conectar.TUNEL
        conectar.TUNEL = conectar.Tunel()
        conectar.TUNEL._conferir = staticmethod(lambda publico: {"ativo": True, "conferido": "agora"})

    def tearDown(self):
        conectar.TUNEL = self._tunel
        super().tearDown()

    def esperar(self, cond):
        for _ in range(200):
            if cond():
                return
            time.sleep(0.02)
        self.fail("não aconteceu a tempo")

    def test_coleta_registra_qualificado_e_eventos(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})
        self.esperar_ok(c)
        d = conectar.ler_convites()[c]
        self.assertNotIn("qualificado", d)
        self.assertIn("primeiro_ok", d)  # 1 banco já conta para a meta
        primeiro = d["primeiro_ok"]
        self.assertEqual(d["faltam"], ["Itaú"])
        self.post("/api/item", {"c": c, "item_id": ITEM2, "nome": "Itaú"})
        self.esperar(lambda: "qualificado" in conectar.ler_convites()[c])
        self.assertEqual(conectar.ler_convites()[c]["primeiro_ok"], primeiro)  # o 2º banco não mexe nele
        # as transferências vinham do Itaú, que agora está conectado: não falta mais nada
        self.assertEqual(conectar.ler_convites()[c]["faltam"], [])
        self.assertEqual(self.estado(c)["faltam"], [])
        self.assertIsNone(self.estado(c)["parte_faltam"])

        def erro(*a, **k):
            raise conectar.pluggy.ErroColeta("LOGIN_ERROR", "USER_AUTHORIZATION_NOT_GRANTED")
        conectar.processar = erro
        self.post("/api/item", {"c": c, "item_id": ITEM3, "nome": "Inter"})
        self.esperar(lambda: len(dashboard.ler_eventos(conectar.arquivo_eventos())) >= 3)

        st, dash = self.admin("/api/dashboard")
        self.assertEqual(st, 200)
        self.assertEqual((dash["meta"]["qualificados"], dash["meta"]["dois_ou_mais"]), (1, 1))
        self.assertEqual(dash["meta"]["ritmo_atual"], 1 / 3)
        self.assertEqual(dash["conexoes"]["erros"], [{"codigo": "USER_AUTHORIZATION_NOT_GRANTED", "n": 1}])
        self.assertTrue(dash["saude"]["tunel"]["ativo"])
        # nada que identifique a pessoa: nem o convite inteiro, nem o código, nem o rótulo
        texto = json.dumps(dash) + conectar.arquivo_eventos().read_text(encoding="utf-8")
        self.assertNotIn(c, texto)
        self.assertNotIn("BCDFGHJK", texto)

    def comecar(self):
        c = conectar.criar_convites(1)[0]
        self.post("/api/sessao", {"c": c})
        self.post("/api/token", dict(CONSENT, c=c))
        return c

    def test_so_tem_um_banco(self):
        c = self.comecar()
        # sem banco ok, não dá para responder
        self.assertEqual(self.post("/api/segundo_banco", {"c": c, "resposta": "so_tem_um"})[0], 400)
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})
        self.assertIsNone(self.esperar_ok(c)["segundo_banco"])  # ainda não respondeu
        self.assertEqual(self.post("/api/segundo_banco", {"c": c, "resposta": "outra"})[0], 400)
        st, s = self.post("/api/segundo_banco", {"c": c, "resposta": "so_tem_um"})
        self.assertEqual((st, s["segundo_banco"]), (200, "so_tem_um"))
        self.assertEqual(conectar.ler_convites()[c]["segundo_banco"], "so_tem_um")
        # o servidor reiniciou: a resposta volta com o link
        self.srv.sessoes.clear()
        self.assertEqual(self.post("/api/sessao", {"c": c})[1]["segundo_banco"], "so_tem_um")
        dash = self.admin("/api/dashboard")[1]
        self.assertEqual((dash["meta"]["concluidos"], dash["meta"]["um_banco_so_tem_um"]), (1, 1))
        self.assertNotIn(c[:6], [p["codigo"] for p in dash["parados"]])

    def test_segundo_banco_conectado(self):
        c = self.comecar()
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})
        self.esperar_ok(c)
        self.post("/api/segundo_banco", {"c": c, "resposta": "so_tem_um"})
        self.post("/api/item", {"c": c, "item_id": ITEM2, "nome": "Itaú"})  # mudou de ideia
        self.assertEqual(self.esperar_ok(c)["segundo_banco"], "conectou")
        self.esperar(lambda: conectar.ler_convites()[c].get("segundo_banco") == "conectou")
        # com 2 bancos, "só tenho um" não vale mais
        self.assertEqual(self.post("/api/segundo_banco", {"c": c, "resposta": "so_tem_um"})[0], 400)
        m = self.admin("/api/dashboard")[1]["meta"]
        self.assertEqual((m["qualificados"], m["concluidos"], m["um_banco_so_tem_um"]), (1, 1, 0))

    def test_mesmo_banco_de_novo_nao_e_segundo_banco(self):
        c = self.comecar()
        self.post("/api/item", {"c": c, "item_id": ITEM, "nome": "Nubank"})
        self.esperar_ok(c)
        self.post("/api/item", {"c": c, "item_id": ITEM2, "nome": "Nubank"})
        self.assertIsNone(self.esperar_ok(c)["segundo_banco"])
        self.assertEqual(self.post("/api/segundo_banco", {"c": c, "resposta": "so_tem_um"})[0], 200)

    def test_webhook_registra_erro(self):
        self.post("/api/webhook", {"event": "item/error", "itemId": ITEM, "error": {"code": "SITE_NOT_AVAILABLE"}})
        self.post("/api/webhook", {"event": "connector/status_updated"})
        self.esperar(lambda: len(dashboard.ler_eventos(conectar.arquivo_eventos())) >= 2)
        s = self.admin("/api/dashboard")[1]["saude"]
        self.assertEqual(s["webhooks_erro_24h"], 1)
        self.assertIsNotNone(s["ultimo_webhook"])

    def test_dashboard_exige_login(self):
        self.assertEqual(self.admin("/api/dashboard", rede=False)[0], 403)


if __name__ == "__main__":
    unittest.main()
