#!/usr/bin/env bash
set -euo pipefail

OVPN_DIR="/etc/openvpn/server"
CLIENT_DIR="/etc/over-panel/openvpn-clients"
mkdir -p "$OVPN_DIR" "$CLIENT_DIR"

cmd="${1:-status}"
case "$cmd" in
  install)
    PORT="${2:-1194}"
    PROTO="${3:-udp}"
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq openvpn easy-rsa iptables
    if [[ ! -f "$OVPN_DIR/ca.crt" ]]; then
      make-cadir /tmp/op-easyrsa
      cd /tmp/op-easyrsa
      ./easyrsa --batch init-pki
      ./easyrsa --batch build-ca nopass
      ./easyrsa --batch gen-dh
      ./easyrsa --batch build-server-full server nopass
      openvpn --genkey secret "$OVPN_DIR/ta.key"
      cp -f pki/ca.crt pki/dh.pem pki/issued/server.crt pki/private/server.key "$OVPN_DIR/"
      rm -rf /tmp/op-easyrsa
    fi
    cat >"$OVPN_DIR/over-panel.conf" <<EOF
port ${PORT}
proto ${PROTO}
dev tun
ca ca.crt
cert server.crt
key server.key
dh dh.pem
tls-crypt ta.key
server 10.88.0.0 255.255.255.0
push "redirect-gateway def1 bypass-dhcp"
push "dhcp-option DNS 1.1.1.1"
push "dhcp-option DNS 8.8.8.8"
keepalive 10 120
cipher AES-256-GCM
auth SHA256
persist-key
persist-tun
verb 3
EOF
    sysctl -w net.ipv4.ip_forward=1 >/dev/null
    grep -q "^net.ipv4.ip_forward=1" /etc/sysctl.conf || echo "net.ipv4.ip_forward=1" >> /etc/sysctl.conf
    PUB_IF=$(ip route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i=="dev") print $(i+1)}' | head -n1)
    iptables -t nat -C POSTROUTING -s 10.88.0.0/24 -o "$PUB_IF" -j MASQUERADE 2>/dev/null ||       iptables -t nat -A POSTROUTING -s 10.88.0.0/24 -o "$PUB_IF" -j MASQUERADE
    systemctl enable --now openvpn-server@over-panel
    echo "[OK] OpenVPN running on ${PROTO^^} port ${PORT}"
    ;;
  add-client)
    CNAME="${2:?Client name required}"
    SERVER_IP=$(curl -4 -fsSL https://api.ipify.org || hostname -I | awk '{print $1}')
    PORT=$(grep -m1 '^port ' "$OVPN_DIR/over-panel.conf" 2>/dev/null | awk '{print $2}' || echo "1194")
    PROTO=$(grep -m1 '^proto ' "$OVPN_DIR/over-panel.conf" 2>/dev/null | awk '{print $2}' || echo "udp")
    OUT_FILE="${CLIENT_DIR}/${CNAME}.ovpn"
    cat >"$OUT_FILE" <<EOF
client
dev tun
proto ${PROTO}
remote ${SERVER_IP} ${PORT}
resolv-retry infinite
nobind
persist-key
persist-tun
remote-cert-tls server
cipher AES-256-GCM
auth SHA256
verb 3
<ca>
$(cat "$OVPN_DIR/ca.crt")
</ca>
<tls-crypt>
$(cat "$OVPN_DIR/ta.key")
</tls-crypt>
EOF
    echo "[OK] Created client profile: $OUT_FILE"
    ;;
  status|*)
    systemctl status openvpn-server@over-panel --no-pager || true
    ;;
esac
