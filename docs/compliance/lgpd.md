# Inventário de dados e LGPD

Dados de saúde são **dados pessoais sensíveis** (LGPD, art. 5º, II), tratados com base no art. 11.
O princípio aplicado é a minimização (art. 6º, III): a plataforma recebe só o necessário para
auditar a conta.

## O que a plataforma recebe e o que guarda

| Dado | Recebe? | Como guarda | Para quê |
| --- | --- | --- | --- |
| Nome, CPF, endereço, telefone do beneficiário | **Não** (a API recusa) | — | — |
| Número da carteirinha | Sim | HMAC-SHA256 com chave secreta + 4 últimos dígitos | Vincular contrato e guia (RN04, RF04) |
| Prontuário / nº de atendimento | Sim | HMAC-SHA256 (finalidade separada) | Rastrear a conta sem identificar o paciente |
| Datas de entrada, alta e fechamento | Sim | Em claro | Regras de permanência e tempo de faturamento |
| CID principal e procedimento principal | Sim | Em claro | Regras assistenciais |
| Itens da conta (códigos, quantidades, valores) | Sim | Em claro | Auditoria |
| CRM e função do profissional | Opcional | Em claro | Honorários (dado profissional) |
| Documentos de suporte e anexos | Sim | AES-256-GCM | Justificar itens e contestações |
| Decisões e acessos | Gerado | Trilha imutável encadeada | Rastreabilidade (RNF06) |

## Controles

- Acesso por perfil e por prestador (RNF05); todo acesso ao detalhe da conta e a documentos é
  registrado na trilha.
- Erros de validação não ecoam os valores enviados; logs não registram corpo de requisição.
- Webhooks levam só id da conta, status e evento — o hospital consulta o resto autenticado.
- Desenvolvimento e testes usam **apenas dados sintéticos** (`tests/fixtures/contas.py`).

## Pendências para produção

- Relatório de Impacto à Proteção de Dados (RIPD) e definição do controlador/operador entre
  operadora e prestadores.
- Política de retenção e descarte (prazo legal de guarda das contas × eliminação dos anexos).
- Custódia das chaves (cofre de segredos) e procedimento de rotação.
