# Produção na AWS (uma VM EC2)

A produção roda numa VM Linux com Docker. O CD publica a imagem, espera a aprovação manual e
faz o deploy por SSH: envia a configuração do repositório, roda as migrações, sobe a versão nova,
confere a saúde e o caminho público e, se algo falhar, volta para a versão anterior.

O pipeline só conhece "um servidor SSH com Docker". Para trocar de provedor (Azure, outra VM),
basta preparar a máquina nova e trocar os secrets.

```text
GitHub Actions (tag X.Y.Z) ──aprovação──► SSH ──► /opt/hospaudit na VM
                                                   ├─ gateway nginx :443 (TLS + mTLS)
                                                   ├─ API + worker (imagem do GHCR por digest)
                                                   ├─ PostgreSQL 16       (perfil "banco")
                                                   ├─ Keycloak 26          (perfil "idp")
                                                   └─ Prometheus + Grafana (perfil "observabilidade", só por túnel SSH)
```

## 1. Conta e máquina (uma vez)

1. **Conta:** em aws.amazon.com/free, crie a conta no **plano gratuito**. O cadastro novo da AWS
   (com AWS Builder ID, Google, GitHub ou Apple) cria um **projeto**, que já traz uma conta AWS
   pronta. No plano gratuito nada é cobrado: a conta é suspensa quando o crédito acaba. Se mudar
   para o plano pago, defina um **limite de gasto mensal** do projeto em **Manage AWS settings**.
   No cadastro clássico (*advanced*), ative o MFA do usuário root e crie um alerta em
   **Billing and Cost Management → Budgets → Create budget → Monthly cost budget**.
2. **Região:** use a do projeto. No cadastro novo ela é fixa e definida pelo país do endereço:
   para o Brasil, **us-east-2 (Ohio)**. Confira em AWS Settings → projeto → **Overview →
   Additional Info**, e selecione essa região no canto superior direito do console antes de criar
   qualquer recurso. No cadastro clássico, qualquer região serve (us-east-1 e us-east-2 estão
   entre as mais baratas).
3. **EC2 → Launch instance:**
   - Imagem: Ubuntu Server 24.04 LTS.
   - Tipo: `c7i-flex.large` (2 vCPU, 4 GB), elegível no plano gratuito. O preparo cria 2 GB de
     swap como folga.
   - Key pair: **Create new key pair** chamado `hospaudit-deploy`, tipo ED25519, formato `.pem`.
   - Security group com duas regras de entrada: **SSH (22)** e **HTTPS (443)** de qualquer
     origem. O SSH é só por chave e precisa aceitar os runners do GitHub; o 443 é o gateway.
   - Disco: 20 GB gp3.
4. **IP fixo:** **EC2 → Elastic IPs → Allocate**, depois **Associate** com a máquina. Sem isso,
   o IP muda toda vez que a máquina é parada e religada, e o deploy deixa de achar o servidor.
5. **Chave no WSL:**
   ```bash
   cp /mnt/c/Users/<você>/Downloads/hospaudit-deploy.pem ~/.ssh/ && chmod 400 ~/.ssh/hospaudit-deploy.pem
   ssh -i ~/.ssh/hospaudit-deploy.pem ubuntu@<ELASTIC_IP> 'echo ok'
   ```

## 2. Ensaio na sua máquina (opcional, recomendado)

Antes de mexer na AWS, dá para subir o compose de **produção** localmente: Keycloak em modo
produção com PostgreSQL, realm sem segredos do repositório, gateway com a CA gerada e os mesmos
passos do deploy, terminando na mesma conferência do caminho público.

```bash
(cd frontend && npm ci && npm run build)    # a interface vai no pacote
bash infra/deploy/ensaio-local.sh            # https://localhost:9443
bash infra/deploy/ensaio-local.sh derrubar
```

## 3. Preparar o servidor (uma vez)

Na raiz do repositório, no WSL:

```bash
(cd frontend && npm ci && npm run build)    # a interface vai no pacote
bash infra/deploy/preparar-servidor.sh ubuntu@<ELASTIC_IP> ~/.ssh/hospaudit-deploy.pem
```

O script envia a configuração para `/opt/hospaudit`, instala o Docker e cria a swap. Depois gera
**no próprio servidor** os segredos e os certificados, que nunca passam pelo GitHub:

- Os arquivos `.env*` (permissão 600, um por serviço) recebem senhas do banco, do Keycloak e do
  Grafana, segredos dos clientes OIDC, senhas dos usuários e as três chaves da aplicação.
- Em `certs/` ficam o certificado do gateway para o IP e a CA, que é o que o nginx enxerga.
- Em `pki/` ficam a chave da CA e os certificados de cliente de `HOSP-A`, `HOSP-B` e
  `sgu-integracao`, que vão para os sistemas integrados.

No fim, o script mostra os valores para o GitHub. **Guarde uma cópia das chaves `HOSPAUDIT_*`**
do `/opt/hospaudit/.env` num cofre: sem a chave de criptografia, os anexos não podem ser lidos.

## 4. GitHub (quem tem acesso de admin ao repositório)

1. **Settings → Environments → New environment** chamado `production`:
   - **Required reviewers:** quem aprova a ida para produção. Aqui está a Entrega Contínua
     (ADR-005).
   - **Deployment tags:** só tags no formato `[0-9]*.[0-9]*.[0-9]*`.
   - **Environment secrets:** `DEPLOY_SSH_HOST`, `DEPLOY_SSH_USER`, `DEPLOY_SSH_KEY` e
     `DEPLOY_SSH_KNOWN_HOSTS`, com os valores que o script mostrou.
2. **Settings → Secrets and variables → Actions → Variables:**
   - `PRODUCTION_DEPLOY_ENABLED` = `true`
   - `PRODUCTION_URL` = `https://<ELASTIC_IP>`

O servidor baixa a imagem do GHCR com o token temporário do próprio job (`packages: read`), que
expira no fim do deploy. Não é preciso deixar o pacote público nem guardar senha do GHCR no servidor.

## 5. Primeiro deploy

Crie uma tag nova, por exemplo `2.2.0`. O CD roda o CI, publica a imagem e para em **Deploy em
produção**, esperando aprovação. Aprove em **Actions → execução → Review deployments**. O log do
job termina com a conferência:

```text
OK    API no ar pelo gateway TLS
OK    Keycloak emite token pelo gateway
OK    API aceita o token do Keycloak (fila do auditor)
OK    Rota de sistema sem certificado de cliente → 403
OK    /metrics fora do gateway público → 404
```

## 5.1 Interface web e faturista (a partir da 2.2.0)

O job de deploy do CD roda `npm ci && npm run build` no `frontend/` e o `pacote.sh` envia o build
em `/opt/hospaudit/web`, que o gateway serve em `https://<ELASTIC_IP>/` com Content-Security-Policy
restritiva. O login das pessoas é pelo client público `hospaudit-web` (PKCE), na mesma origem.

**Servidor que já estava no ar antes da 2.2.0:** o Keycloak só importa o realm na primeira subida
(`--import-realm` ignora um realm que já existe). Depois do deploy da 2.2.0, rode **uma vez**:

```bash
ssh -i ~/.ssh/hospaudit-deploy.pem ubuntu@<ELASTIC_IP>
cd /opt/hospaudit && sudo bash scripts/keycloak-web-client.sh
```

O script usa o `kcadm.sh` dentro do contêiner do Keycloak e:

- cria o client `hospaudit-web` com redirect `https://${PUBLIC_HOST}/*`, ou só o atualiza se já
  existir;
- acrescenta `hospital_code` ao perfil de usuário;
- cria o `faturista1` (papel `HOSPITAL`, `hospital_code` `HOSP-A`), com senha aleatória guardada em
  `/opt/hospaudit/.env.keycloak` (`FATURISTA1_PASSWORD`).

Ele não imprime segredos e pode rodar de novo sem estragar nada. Servidores novos já recebem o
client e o `faturista1` do `realm-hospaudit.prod.json`, com a senha gerada pelo
`servidor-bootstrap.sh`.

Teste pelo navegador em `https://<ELASTIC_IP>/` com `auditor1`, `gestor1` e `faturista1`. As senhas
estão em `/opt/hospaudit/.env.keycloak`. O certificado do gateway é da CA própria, então o navegador
mostra um aviso.

### Demonstração contra a produção

O `demo_cardio` simula o Tasy e o SGU por mTLS e usa só dados sintéticos. Ele precisa da CA, dos
certificados de cliente `hosp-a` e `sgu` e do `.env.keycloak`. Copie esses arquivos para uma pasta
protegida na sua máquina, rode o roteiro da raiz do repositório e **apague a pasta no fim**:

```bash
umask 077; mkdir -p ~/hospaudit-demo
ssh -i ~/.ssh/hospaudit-deploy.pem ubuntu@<ELASTIC_IP>   'cd /opt/hospaudit && sudo tar czf - pki/ca.crt pki/hosp-a.crt pki/hosp-a.key pki/sgu.crt pki/sgu.key .env.keycloak'   | tar xzf - -C ~/hospaudit-demo
export DEMO_HOST=<ELASTIC_IP> DEMO_CERTS_DIR=~/hospaudit-demo/pki DEMO_SECRETS_FILE=~/hospaudit-demo/.env.keycloak
bash infra/scripts/demo_cardio.sh preparar   # histórico + 3 contas; depois as pessoas na web
bash infra/scripts/demo_cardio.sh xml
bash infra/scripts/demo_cardio.sh pagar
rm -rf ~/hospaudit-demo
```

Para ensaiar sem ninguém na tela, use `tudo` no lugar dos três passos. `DEMO_PORT` muda a porta,
que por padrão é 443.

## 6. Operar

| Tarefa | Como |
| --- | --- |
| Ver o painel do Grafana | `ssh -i ~/.ssh/hospaudit-deploy.pem -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 ubuntu@<IP>` e abrir `http://localhost:3000` (usuário `admin`, senha em `/opt/hospaudit/.env.grafana`) |
| Logs | `ssh ... 'cd /opt/hospaudit && docker compose -f docker-compose.prod.yml logs -f api worker'` |
| Conferir de novo | `ssh ... 'bash /opt/hospaudit/scripts/verifica-producao.sh'` |
| Senhas dos usuários de demonstração | `/opt/hospaudit/.env.keycloak` (auditor1, auditor2, gestor1, faturista1) |
| Certificado de um hospital | `/opt/hospaudit/pki/hosp-a.crt` e `.key`, assinados pela CA em `pki/ca.crt` |
| Economizar crédito | **EC2 → Instance state → Stop** quando não estiver usando; ao religar, o Docker sobe tudo sozinho e o Elastic IP mantém o endereço |

O banco fica num volume Docker dentro da VM. Para produção de verdade, faltam backup automático
(snapshot do disco ou `pg_dump` agendado) ou um banco gerenciado. Para trocar para o Amazon RDS,
tire `banco` de `COMPOSE_PROFILES` no `.env` e troque as URLs do banco no `.env` e no
`.env.migrate`; o compose e o código continuam iguais.

## Custos (plano gratuito)

A `c7i-flex.large` custa por volta de US$ 0,08 a 0,10 por hora ligada, descontados do crédito do
plano gratuito (US$ 100 no cadastro, mais até US$ 100 em atividades, por 6 meses). O Elastic IP e
o disco custam centavos por dia. Com a máquina parada fora dos horários de uso, o crédito sobra.
Quando o plano acaba, a conta é suspensa; os dados ficam 90 dias antes de serem apagados.
