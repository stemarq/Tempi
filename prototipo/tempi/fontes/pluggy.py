"""Cliente mínimo da API da Pluggy (agregador de Open Finance).

Serve para os dois ambientes, que usam a mesma API:
- sandbox: conector "Pluggy Bank", dados fictícios (usuário user-ok, senha password-ok);
- MeuPluggy: suas próprias contas reais, conectadas em meu.pluggy.ai (uso pessoal, grátis).

As chaves ficam no arquivo `.env` (fora do git):
    PLUGGY_CLIENT_ID=...
    PLUGGY_CLIENT_SECRET=...

Documentação: https://docs.pluggy.ai
"""

import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

import requests

URL = "https://api.pluggy.ai"
TIMEOUT = 60


def carregar_env(caminho: Path = Path(".env")) -> None:
    """Lê um arquivo .env simples (CHAVE=valor) para as variáveis de ambiente."""
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            k, v = linha.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class ErroColeta(RuntimeError):
    """A Pluggy terminou a conexão sem dados. Guarda o motivo para a página explicar à pessoa."""

    def __init__(self, status: str | None, execucao: str | None, detalhe=None):
        super().__init__(f"Coleta falhou: status={status} executionStatus={execucao} {detalhe}")
        self.status, self.execucao = status, execucao


class Pluggy:
    def __init__(self, client_id: str | None = None, client_secret: str | None = None):
        self.client_id = client_id or os.environ.get("PLUGGY_CLIENT_ID")
        self.client_secret = client_secret or os.environ.get("PLUGGY_CLIENT_SECRET")
        if not self.client_id or not self.client_secret:
            raise RuntimeError("Defina PLUGGY_CLIENT_ID e PLUGGY_CLIENT_SECRET no arquivo .env "
                               "(painel da Pluggy: https://dashboard.pluggy.ai).")
        self._chave, self._validade = None, 0.0
        self.s = requests.Session()

    # ---------- base ----------

    def _api_key(self) -> str:
        if self._chave is None or time.time() > self._validade:
            r = self.s.post(f"{URL}/auth", json={"clientId": self.client_id, "clientSecret": self.client_secret},
                            timeout=TIMEOUT)
            r.raise_for_status()
            self._chave, self._validade = r.json()["apiKey"], time.time() + 100 * 60  # vale 2 h
        return self._chave

    def _req(self, metodo: str, caminho: str, **kw):
        url = caminho if caminho.startswith("http") else f"{URL}{caminho}"
        r = self.s.request(metodo, url, headers={"X-API-KEY": self._api_key()}, timeout=TIMEOUT, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"Pluggy {metodo} {caminho}: {r.status_code} {r.text[:300]}")
        return r.json() if r.content else {}

    def _paginas(self, caminho: str, params: dict) -> list:
        out, pagina = [], 1
        while True:
            d = self._req("GET", caminho, params={**params, "page": pagina})
            out += d.get("results", [])
            if pagina >= d.get("totalPages", 1):
                return out
            pagina += 1

    # ---------- conectores e items ----------

    def conectores(self, sandbox: bool = False, nome: str | None = None) -> list:
        params = {"sandbox": str(sandbox).lower()}
        if nome:
            params["name"] = nome
        return self._req("GET", "/connectors", params=params).get("results", [])

    def conectores_open_finance(self) -> list[int]:
        """Bancos de pessoa física pelo Open Finance: a autorização é no app do banco, sem senha.
        Os outros conectores da Pluggy pedem usuário e senha do banco e ficam de fora do piloto."""
        params = {"countries": "BR", "types": "PERSONAL_BANK", "isOpenFinance": "true"}
        return sorted(c["id"] for c in self._paginas("/connectors", params) if c.get("isOpenFinance") is True)

    def connect_token(self, client_user_id: str | None = None, oauth_redirect: str | None = None,
                      webhook: str | None = None) -> str:
        """Token de 30 minutos para abrir o widget da Pluggy no navegador (o secret fica aqui).

        oauth_redirect: para onde a pessoa volta depois de autorizar no app do banco (celular).
        Precisa ser HTTPS e não pode ser localhost. webhook: a Pluggy avisa quando a conexão é criada.
        """
        corpo = {"options": {"avoidDuplicates": True}}
        if client_user_id:
            corpo["options"]["clientUserId"] = client_user_id
        if oauth_redirect:
            corpo["options"]["oauthRedirectUri"] = oauth_redirect
        if webhook:
            corpo["options"]["webhookUrl"] = webhook
        return self._req("POST", "/connect_token", json=corpo)["accessToken"]

    def criar_item(self, connector_id: int, parametros: dict) -> dict:
        return self._req("POST", "/items", json={"connectorId": connector_id, "parameters": parametros})

    def apagar_item(self, item_id: str) -> bool:
        """Apaga a conexão na Pluggy (e os dados que ela guarda). False se já não existia."""
        try:
            self._req("DELETE", f"/items/{item_id}")
            return True
        except RuntimeError as e:
            if ": 404 " in str(e):
                return False
            raise

    def item(self, item_id: str) -> dict:
        return self._req("GET", f"/items/{item_id}")

    def esperar_item(self, item_id: str, mfa: str | None = None, limite_s: int = 600) -> dict:
        """Espera a coleta terminar. Se o conector pedir MFA, envia `mfa` (no sandbox: 123456).

        Sem `mfa` (Open Finance de verdade), WAITING_USER_INPUT quer dizer que a pessoa ainda está
        autorizando no app do banco: só espera. Quem responde é ela, pelo widget e pelo banco.
        """
        inicio = time.time()
        while time.time() - inicio < limite_s:
            it = self.item(item_id)
            st, ex = it.get("status"), it.get("executionStatus")
            if st == "UPDATED" and ex in ("SUCCESS", "PARTIAL_SUCCESS"):
                return it
            if st == "WAITING_USER_INPUT" and mfa:
                nome = (it.get("parameter") or {}).get("name", "token")
                self._req("POST", f"/items/{item_id}/mfa", json={nome: mfa})
            elif st in ("LOGIN_ERROR", "OUTDATED") or ex in ("ERROR", "INVALID_CREDENTIALS", "ACCOUNT_LOCKED"):
                raise ErroColeta(st, ex, it.get("statusDetail"))
            time.sleep(3)
        raise TimeoutError("A coleta não terminou a tempo.")

    # ---------- dados ----------

    def contas(self, item_id: str) -> list:
        return self._paginas("/accounts", {"itemId": item_id})

    def transacoes(self, account_id: str, de: str, ate: str) -> list:
        out, params, caminho = [], {"accountId": account_id, "dateFrom": de, "dateTo": ate}, "/v2/transactions"
        while True:
            d = self._req("GET", caminho, params=params)
            out += d.get("results", [])
            nxt = d.get("next")
            if not nxt:
                return out
            if nxt.startswith("/") or nxt.startswith("http"):
                caminho, params = nxt, None
            elif nxt.startswith("?"):  # a API devolve "?after=...": vai colado no caminho
                caminho, params = "/v2/transactions" + nxt, None
            else:
                params = {**(params or {}), "after": nxt}

    def faturas(self, account_id: str) -> list:
        return self._paginas("/bills", {"accountId": account_id})

    def emprestimos(self, item_id: str) -> list:
        try:
            return self._req("GET", "/loans", params={"itemId": item_id}).get("results", [])
        except RuntimeError:
            return []  # produto pode não estar habilitado

    def baixar(self, item_id: str, meses: int = 12) -> dict:
        """Tudo o que o calendário usa de um item: contas, transações, faturas e empréstimos."""
        ate = date.today()
        de = ate - timedelta(days=31 * meses)
        contas = self.contas(item_id)
        dados = {"item": self.item(item_id), "baixado_em": ate.isoformat(), "contas": contas,
                 "transacoes": {}, "faturas": {}, "emprestimos": self.emprestimos(item_id)}
        for c in contas:
            dados["transacoes"][c["id"]] = self.transacoes(c["id"], de.isoformat(), ate.isoformat())
            if c.get("type") == "CREDIT":
                dados["faturas"][c["id"]] = self.faturas(c["id"])
        return dados


def salvar(dados: dict, caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")


def ler(caminho: Path) -> dict:
    return json.loads(Path(caminho).read_text(encoding="utf-8"))
