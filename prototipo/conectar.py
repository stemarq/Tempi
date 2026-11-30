"""Página para participantes do piloto conectarem as contas via Open Finance.

Rodar no computador da responsável (os dados ficam só nele):
    streamlit run conectar.py                 # contas reais (exige "dados reais" liberado na Pluggy)
    streamlit run conectar.py -- --sandbox    # teste com o Pluggy Bank (user-ok / password-ok)

Fluxo: o participante confirma o termo, abre o widget oficial da Pluggy, escolhe
o banco e autoriza no app dele. Ao terminar, a página baixa o extrato,
pseudonimiza na memória e grava só a versão com códigos em dados_reais/.
Nomes e CPF não são pedidos nem guardados; o participante recebe um código para
pedir a exclusão depois.
"""

import sys
from datetime import datetime
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from tempi.fontes import pluggy
from tempi.fontes.coleta import processar

RAIZ = Path(__file__).parent
PASTA = RAIZ / "dados_reais"
SANDBOX = "--sandbox" in sys.argv
widget = components.declare_component("widget_pluggy", path=str(RAIZ / "tempi" / "fontes" / "widget_pluggy"))

st.set_page_config(page_title="Tempi · Conectar conta", page_icon="🔗", layout="centered")


@st.cache_resource
def api() -> pluggy.Pluggy:
    pluggy.carregar_env(RAIZ / ".env")
    return pluggy.Pluggy()


# ---------------- página ----------------

st.title("Conectar sua conta")
if SANDBOX:
    st.warning("Modo de teste: use o **Pluggy Bank**, usuário `user-ok`, senha `password-ok`, código `123456`.")

st.markdown(
    "Obrigado por participar do piloto da **Tempi**. Seus extratos vão ajudar a treinar a IA que prevê "
    "quanto sobra do dinheiro de alguém a cada mês. Ninguém recebe empréstimo, cobrança ou oferta por causa disso."
)

with st.expander("Resumo do termo de consentimento", expanded=False):
    st.markdown("""
- **Uso:** só treinar e testar o modelo de IA. Nada de venda, crédito, cobrança ou publicidade.
- **Coleta:** pelo Open Finance, via Pluggy. Você autoriza no app do seu banco e o acesso é **só leitura**.
- **Proteção:** seu nome, os nomes e CPFs de quem transaciona com você e as descrições são trocados por códigos
  **antes** de qualquer coisa ser gravada. Os dados ficam num computador só.
- **Prazo:** no máximo 6 meses de teste; tudo é apagado em até 30 dias depois do fim.
- **Saída:** avise quando quiser, sem motivo, ou corte o acesso no app do seu banco.
""")

st.subheader("1. Seu consentimento")
assinou = st.checkbox("Li e assinei o termo de consentimento do piloto.")
ok_uso = st.checkbox("Autorizo o uso dos meus extratos, cartão e saldos para treinar e testar o modelo de IA.")
ok_ia = st.checkbox("Autorizo o uso de assistentes de IA com dados pseudonimizados ou agregados. (opcional)")
ok_analise = st.checkbox("Quero receber a análise do meu próprio mês. (opcional)")

st.subheader("2. Conecte seus bancos")
if not (assinou and ok_uso):
    st.info("Marque as duas primeiras caixas para continuar.")
    st.stop()

st.markdown(
    "Conecte **cada banco em que você recebe ou paga coisas no dia a dia**, um por vez. "
    "Quanto mais completo, melhor a previsão. Você escolhe o banco, autoriza no app dele e volta para cá."
)

if "token" not in st.session_state or st.session_state.get("token_em", 0) < datetime.now().timestamp() - 25 * 60:
    st.session_state.token = api().connect_token()
    st.session_state.token_em = datetime.now().timestamp()

resposta = widget(token=st.session_state.token, sandbox=SANDBOX, key="widget", default=None)

if resposta and resposta.get("momento") != st.session_state.get("ultimo"):
    st.session_state.ultimo = resposta.get("momento")
    st.session_state.pop("token", None)  # um token por conexão
    if resposta.get("ok") and resposta.get("item_id"):
        with st.spinner("Baixando e protegendo seus dados... pode levar alguns minutos."):
            try:
                st.session_state.resumo = processar(api(), resposta["item_id"], {"ia": ok_ia, "analise": ok_analise},
                                                     PASTA, SANDBOX)
            except Exception as e:  # mostra o erro sem detalhes do extrato
                st.session_state.resumo = None
                st.error(f"Não deu certo ao baixar os dados: {e}")
    elif resposta.get("status") == "USER_AUTHORIZATION_PENDING":
        st.info("Falta concluir a autorização no app do seu banco. Depois, conecte de novo aqui.")
    else:
        st.error(f"A conexão não foi concluída: {resposta.get('mensagem')}")

r = st.session_state.get("resumo")
if r:
    st.success(f"Pronto! Recebemos {r['transacoes']} transações de {r['contas']} conta(s), {r['meses']} meses.")
    st.markdown(f"Seu código de participante: **{r['codigo']}**. Guarde-o para pedir seus dados ou a exclusão.")
    if r["faltam"]:
        st.warning("Vimos transferências suas vindas de outros bancos: **" + ", ".join(r["faltam"])
                   + "**. Se puder, conecte também esses, pelo mesmo botão acima.")
    st.caption("Para conectar outro banco, use o botão acima de novo.")
