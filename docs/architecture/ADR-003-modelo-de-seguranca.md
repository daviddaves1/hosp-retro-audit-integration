# ADR-003 — Modelo de segurança da integração

- **Status:** aceita
- **Data:** 2026-11-27

## Contexto

Na reunião de levantamento, a auditora explicou por que todas as propostas anteriores foram
recusadas: os gestores dos dois sistemas não aceitam um terceiro com acesso aos seus bancos, e o
sistema da operadora "não pode ter fragilidade, porque gera pagamento". Os dados são pessoais
sensíveis de saúde (LGPD, art. 5º, II, e art. 11).

## Decisão

| Ameaça | Controle | Onde |
| --- | --- | --- |
| Terceiro com acesso aos bancos do hospital/operadora | Modelo **push**: Tasy e SGU enviam dados para a API; a plataforma nunca consulta ninguém | toda a API |
| Sistema se passando por outro | OAuth2 client credentials por hospital + **mTLS** no gateway; o CN do certificado precisa bater com o `hospital_code` do token | `security/auth.py`, `infra/nginx/nginx.conf` |
| Pessoa usando rota de integração (ou sistema sem mTLS no portal) | O `azp` assinado separa pessoa de sistema. Token do client web `hospaudit-web` (PKCE) é sempre 403 em `/accounts`, `/adapters` e `/operadora`, mesmo com certificado. No portal `/provider`, o faturista entra sem certificado; o sistema do hospital continua obrigado a mTLS + CN, cobrado pela API. O gateway exige certificado já na borda só nas rotas de integração | `security/auth.py` (`require_system_roles`, `_check_client_cert_binding`), `infra/nginx/nginx.conf` |
| Faturista trocando o próprio prestador | `hospital_code` é atributo do usuário que só o administrador vê e edita (user profile declarativo do Keycloak); o token leva o valor por mapper do client web | `infra/keycloak/realm-hospaudit.json` |
| Token forjado ou reaproveitado | Só RS256/ES256, emissor, audiência e expiração obrigatórios; `none`/HS256 recusados | `security/auth.py` |
| Hospital vendo conta de outro | Toda consulta do prestador filtra pelo hospital do token; recurso alheio responde 404 | `audit/service.py::own_account` |
| Auditor agindo fora da sua fila | Detalhe e decisões exigem a conta atribuída a ele (`/claim`) | `audit/service.py` |
| Excesso de dados pessoais | `extra="forbid"` recusa nome/CPF/endereço; carteirinha e prontuário viram HMAC na entrada | `ingestion/schemas.py`, `security/pseudonym.py` |
| Vazamento de anexos em repouso | AES-256-GCM com o id da conta como dado associado | `security/crypto.py` |
| Alteração de decisões | Trilha encadeada por HMAC-SHA256 (chave fora do banco), trigger que bloqueia UPDATE/DELETE/TRUNCATE e REVOKE para o usuário da aplicação | `security/audit_trail.py`, migração 0002 |
| Webhook usado para atacar a rede interna (SSRF) | Só HTTPS para endereço global (`is_global`, bloqueia também CGNAT), sem redirecionamento; assinatura HMAC com timestamp | `security/outbound.py` |
| XML malicioso (XXE, billion laughs) | `defusedxml` com DTD e entidades proibidos | `operadora/xml_tiss.py` |
| Upload malicioso | Tipo pelo conteúdo (PDF/PNG/JPEG), tamanho máximo, nome saneado | `ingestion/documents.py` |
| Privilégio excessivo no banco | Usuário `hospaudit_app` só com DML; migrações com `hospaudit_owner`, cuja senha só o serviço de migração recebe | `infra/postgres/init-roles.sh`, `infra/deploy/` |
| Decisões concorrentes sobre a mesma conta | A conta é travada (`FOR UPDATE`) antes de ler ocorrência/glosa; índice único impede duas glosas da mesma ocorrência | `audit/service.py`, migração 0003 |
| Resposta de sucesso sem dado gravado | Sessão com `scope="function"`: o commit acontece antes de a resposta sair | `db.py` |
| Vazamento em erros e logs | Respostas problem+json sem stack trace nem valores enviados; parâmetros SQL ocultos (`hide_parameters`); logs JSON sem corpo de requisição; segredos como `SecretStr` | `errors.py`, `db.py`, `logging_config.py`, `config.py` |
| Cadeia de suprimentos | `uv.lock` com hashes, actions fixadas por SHA, pip-audit, Trivy, CodeQL, gitleaks, SBOM e proveniência assinada | `.github/workflows` |

## Consequências e limites conhecidos

- O backend passou por uma revisão independente de segurança e lógica de negócio; cada achado
  corrigido tem teste de regressão em `tests/integration/test_regressoes_revisao.py`.
- Certificados revogados: o gateway está pronto para `ssl_crl`, mas a CRL da CA da operadora precisa
  ser publicada e configurada em produção.

- Desde o S1-BE-02 (dez/2026), o faturista humano usa `/provider` pelo navegador, sem certificado.
  O gateway de produção (`infra/deploy/nginx.prod.conf`) e o realm de produção ainda não receberam
  essa mudança: lá `/provider` continua exigindo certificado, o que é mais restritivo e não quebra
  nada.
- O vínculo mTLS depende de a API só ser alcançável pelo gateway (a porta da API não é publicada no
  compose). Em produção, isso deve ser garantido também por regra de rede.
- A validação do webhook resolve o DNS antes de enviar; um ataque de *DNS rebinding* entre a
  validação e a conexão ainda é possível. Mitigação futura: conectar no IP validado.
- Rotação da chave de criptografia: o formato já guarda o id da chave (`kid`), mas a recifragem dos
  anexos antigos ainda não foi implementada.
