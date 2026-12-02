#!/usr/bin/env bash
# Sobe uma versão no servidor (roda em /opt/hospaudit, chamado pelo deploy.sh do CD):
#   1. baixa as imagens (a da aplicação por digest, a que passou no CI);
#   2. espera o banco, roda as migrações com o usuário dono do schema e a carga do catálogo;
#   3. sobe tudo o que os perfis ativos pedem (API, worker, gateway, Keycloak, observabilidade);
#   4. confere /health/ready; se falhar, volta API e worker para a imagem anterior;
#   5. confere o caminho público (gateway TLS + token do Keycloak + chamada autenticada).
#
# Migrações precisam ser compatíveis com a versão anterior (padrão expandir/contrair), porque o
# rollback automático troca só a imagem, não desfaz o schema.
#
#   IMAGE_REF=ghcr.io/dono/repo@sha256:... bash scripts/sobe-versao.sh
#   SEM_PULL=1 → usa uma imagem local (ensaio na própria máquina)
set -euo pipefail

: "${IMAGE_REF:?IMAGE_REF obrigatório}"
cd "${DEST:-/opt/hospaudit}"
compose() { docker compose -f docker-compose.prod.yml --env-file .env "$@"; }
perfil_ativo() { grep -Eq "^COMPOSE_PROFILES=([^#]*,)?$1(,|$)" .env; }

previous="$(cat .current_image 2>/dev/null || true)"
echo "Implantando $IMAGE_REF (anterior: ${previous:-nenhuma})"
export HOSPAUDIT_IMAGE="$IMAGE_REF"

if [[ "${SEM_PULL:-0}" != 1 ]]; then
  compose pull --quiet
fi
if perfil_ativo banco; then
  compose up -d --wait postgres
fi
compose run --rm migrate
compose run --rm seed
compose up -d --remove-orphans
# Arquivos de configuração montados (nginx, Prometheus, Grafana) podem ter mudado com o pacote novo,
# e o compose não percebe mudança de conteúdo: recria esses serviços para lerem a versão atual.
recarregar=(gateway)
if perfil_ativo observabilidade; then recarregar+=(prometheus grafana); fi
compose up -d --force-recreate --no-deps "${recarregar[@]}"

healthy=false
for _ in $(seq 1 30); do
  if compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2)" 2>/dev/null; then
    healthy=true
    break
  fi
  sleep 2
done

if [[ "$healthy" != true ]]; then
  echo "Health check falhou; revertendo." >&2
  compose logs --no-color --tail=80 api worker >&2 || true
  if [[ -n "$previous" ]]; then
    export HOSPAUDIT_IMAGE="$previous"
    compose up -d api worker
  fi
  exit 1
fi

echo "$IMAGE_REF" > .current_image
if ! bash scripts/verifica-producao.sh; then
  echo "A aplicação está no ar, mas o caminho público falhou. Estado e logs para diagnóstico:" >&2
  compose ps -a >&2 || true
  compose logs --no-color --tail=40 gateway >&2 || true
  if perfil_ativo idp; then compose logs --no-color --tail=40 keycloak >&2 || true; fi
  exit 1
fi
docker image prune -f > /dev/null
echo "Deploy concluído."
