#!/usr/bin/env bash
# Instala a página de conexão do piloto no servidor Linux da equipe.
#
# Roda de dentro da pasta prototipo copiada para o servidor (pode repetir, não estraga nada):
#     bash servidor/instalar.sh            # mantém o nome atual da máquina no Tailscale
#     NOME=tempi bash servidor/instalar.sh # renomeia a máquina: https://tempi.<sua-rede>.ts.net
#
# O que faz:
#   1. cria um ambiente Python só com o que o servidor usa (requests e numpy);
#   2. fecha as permissões de .env, .chave_pseudonimos e dados_reais/ ao seu usuário;
#   3. registra o serviço tempi-piloto no systemd (sobe sozinho e reinicia se cair);
#   4. publica a porta 8600 com o Tailscale Funnel, em HTTPS e com endereço fixo;
#   5. publica o painel (porta 8601) só para a sua rede do Tailscale, na porta 8443.
#
# Sem convite válido o servidor responde 403, então o endereço público não abre nada sozinho.
set -euo pipefail

cd "$(dirname "$0")/.."
RAIZ="$(pwd)"
USUARIO="$(id -un)"
PORTA=8600
PAINEL=8601

for f in .env .chave_pseudonimos; do
  [ -f "$f" ] || { echo "Falta $RAIZ/$f. Copie do notebook antes de instalar."; exit 1; }
done
command -v tailscale >/dev/null || { echo "Tailscale não encontrado."; exit 1; }

echo "1/5 ambiente Python"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q "requests>=2.31" "numpy>=1.26" "PyJWT[crypto]>=2.8" "pypdf>=4"

echo "2/5 permissões"
mkdir -p dados_reais
chmod 600 .env .chave_pseudonimos
chmod 700 dados_reais

if [ -n "${NOME:-}" ]; then
  echo "   renomeando a máquina no Tailscale para $NOME (o ssh passa a ser $USUARIO@$NOME)"
  sudo tailscale set --hostname="$NOME"
  sleep 3
fi
HOST="$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
URL="https://$HOST"
if [ -n "${NOME:-}" ] && [ "${HOST%%.*}" != "$NOME" ]; then
  echo "   Atenção: o endereço ficou $HOST. Se a máquina foi renomeada no painel do Tailscale,"
  echo "   aquele nome vale mais. Troque lá em Machines → ... → Edit machine name e rode de novo."
fi

echo "3/5 serviço tempi-piloto ($URL)"
sudo tee /etc/systemd/system/tempi-piloto.service >/dev/null <<EOF
[Unit]
Description=Tempi - página de conexão do piloto
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
User=$USUARIO
WorkingDirectory=$RAIZ
ExecStart=$RAIZ/.venv/bin/python -u conectar.py --sem-navegador --porta $PORTA --painel $PAINEL --publico $URL
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=$RAIZ/dados_reais

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable tempi-piloto
sudo systemctl restart tempi-piloto
sleep 2
systemctl --no-pager --lines=5 status tempi-piloto || true

echo "4/5 Tailscale Funnel (página pública)"
sudo tailscale funnel --bg $PORTA

echo "5/5 painel, só na rede do Tailscale"
sudo tailscale serve --bg --https=8443 http://127.0.0.1:$PAINEL

cat <<EOF

Pronto.
Página pública: $URL            (só abre com link de convite)
Seu painel:     $URL:8443       (só nos seus aparelhos com Tailscale)

Webhook:       cadastre $URL/api/webhook no painel da Pluggy
Logs:          journalctl -u tempi-piloto -f
Parar tudo:    sudo tailscale funnel --https=443 off && sudo tailscale serve --https=8443 off \\
                 && sudo systemctl disable --now tempi-piloto
EOF
