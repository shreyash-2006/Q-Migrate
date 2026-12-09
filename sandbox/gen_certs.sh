#!/usr/bin/env bash
set -euo pipefail

# Prevent Git Bash / MSYS2 from rewriting /CN=... subjects as Windows paths
export MSYS_NO_PATHCONV=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CERT_DIR="${1:-${SCRIPT_DIR}/certs}"
mkdir -p "${CERT_DIR}"

echo "Using OpenSSL: $(openssl version)"

# 1. Classical RSA-2048 CA
if [ ! -f "${CERT_DIR}/ca_rsa.key" ]; then
  openssl genrsa -out "${CERT_DIR}/ca_rsa.key" 2048
  openssl req -new -x509 -key "${CERT_DIR}/ca_rsa.key" \
    -subj "/CN=Q-MIGRATE-Classical-CA" -days 365 \
    -out "${CERT_DIR}/ca_rsa.crt"
fi

# 2. Post-Quantum ML-DSA-65 CA
if [ ! -f "${CERT_DIR}/ca_pq.key" ]; then
  openssl genpkey -algorithm ML-DSA-65 -out "${CERT_DIR}/ca_pq.key"
  openssl req -new -x509 -key "${CERT_DIR}/ca_pq.key" \
    -subj "/CN=Q-MIGRATE-PQC-CA" -days 365 \
    -out "${CERT_DIR}/ca_pq.crt"
fi

# Per-service classical (RSA-2048) and PQ (ML-DSA-65) certificates
SERVICES=("svc_gateway" "svc_switch" "svc_core" "svc_partner")

for SVC in "${SERVICES[@]}"; do
  # Classical RSA-2048 cert signed by Classical CA
  openssl genrsa -out "${CERT_DIR}/${SVC}_rsa.key" 2048
  openssl req -new -key "${CERT_DIR}/${SVC}_rsa.key" \
    -subj "/CN=${SVC}" -out "${CERT_DIR}/${SVC}_rsa.csr"
  openssl x509 -req -in "${CERT_DIR}/${SVC}_rsa.csr" \
    -CA "${CERT_DIR}/ca_rsa.crt" -CAkey "${CERT_DIR}/ca_rsa.key" -CAcreateserial \
    -days 30 -out "${CERT_DIR}/${SVC}_rsa.crt"
  rm -f "${CERT_DIR}/${SVC}_rsa.csr"

  # Legacy partner only gets classical RSA-2048 cert; capable services also get ML-DSA-65 cert
  if [ "${SVC}" != "svc_partner" ]; then
    openssl genpkey -algorithm ML-DSA-65 -out "${CERT_DIR}/${SVC}_pq.key"
    openssl req -new -x509 -key "${CERT_DIR}/${SVC}_pq.key" \
      -subj "/CN=${SVC}" -days 30 \
      -out "${CERT_DIR}/${SVC}_pq.crt"
  fi
done

# 3. ML-DSA-65 keypair for synthetic banking transaction signing
if [ ! -f "${CERT_DIR}/tx_signing.key" ]; then
  openssl genpkey -algorithm ML-DSA-65 -out "${CERT_DIR}/tx_signing.key"
  openssl pkey -in "${CERT_DIR}/tx_signing.key" -pubout -out "${CERT_DIR}/tx_signing.pub"
fi

echo "Certificates generated in ${CERT_DIR}"
