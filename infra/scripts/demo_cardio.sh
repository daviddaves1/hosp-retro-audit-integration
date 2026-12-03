#!/usr/bin/env bash
# Roteiro de demonstração (S3-INT-04): simula o Tasy do hospital e o SGU da operadora por mTLS,
# com as contas sintéticas do exemplo cardiovascular. As pessoas usam a interface web.
#
# Com o ambiente no ar (KEEP=1 bash infra/scripts/subida-e2e.sh), na raiz do repositório:
#
#   bash infra/scripts/demo_cardio.sh preparar   # SGU manda guias; Tasy manda 3 contas; IA analisa
#   (na web: auditor confirma as sugestões da IA; faturista aceita ou contesta; auditor responde)
#   bash infra/scripts/demo_cardio.sh xml        # XML divergente e depois o corrigido
#   bash infra/scripts/demo_cardio.sh pagar      # pagamento
#
#   bash infra/scripts/demo_cardio.sh auditar    # ensaio: faz pela API o passo das pessoas
#   bash infra/scripts/demo_cardio.sh tudo       # ensaio completo, sem ninguém na tela
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
if [[ $# -ne 1 ]]; then
  sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi
[[ -f "$ROOT/infra/certs/ca.crt" ]] || { echo "Sem certificados de dev: rode bash infra/scripts/gen-dev-certs.sh"; exit 1; }

cd "$ROOT"
exec uv run --locked --no-build --no-sync python infra/scripts/demo_cardio.py "$1"
