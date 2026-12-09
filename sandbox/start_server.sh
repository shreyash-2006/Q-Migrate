#!/usr/bin/env sh
set -eu

SVC="${SERVICE_NAME:-svc_gateway}"
PORT="${PORT:-8443}"
GROUPS="${GROUPS:-X25519}"
CERT_MODE="${CERT_MODE:-pq}"

if [ "${CERT_MODE}" = "classical" ] || [ "${SVC}" = "svc_partner" ]; then
  CERT_FILE="/certs/${SVC}_rsa.crt"
  KEY_FILE="/certs/${SVC}_rsa.key"
else
  CERT_FILE="/certs/${SVC}_pq.crt"
  KEY_FILE="/certs/${SVC}_pq.key"
fi

echo "Starting ${SVC} OpenSSL s_server on :${PORT} (groups=${GROUPS}, cert=${CERT_FILE})"
exec openssl s_server \
  -accept "${PORT}" \
  -cert "${CERT_FILE}" \
  -key "${KEY_FILE}" \
  -groups "${GROUPS}" \
  -www
