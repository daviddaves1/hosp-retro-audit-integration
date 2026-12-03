# Roteiros de uso do HospAudit

Passo a passo para cada pessoa que usa o sistema e para a demonstração completa. Os nomes de telas,
botões e situações são os mesmos da interface.

- **Produção:** `https://3.130.36.187`
- **Desenvolvimento:** `https://localhost:8443` (gateway, depois de `npm run build:local`) ou
  `http://localhost:5173` (Vite)

Todos os dados usados aqui são **sintéticos**. Nunca use conta, paciente, carteirinha, prontuário ou
CRM reais (LGPD).

## 0. Antes de começar

| Perfil | Usuário | Onde está a senha |
| --- | --- | --- |
| Auditor | `auditor1` (ou `auditor2`) | produção: `/opt/hospaudit/.env.keycloak`; dev: `infra/keycloak/realm-hospaudit.json` |
| Gestor | `gestor1` | idem |
| Faturista do hospital HOSP-A | `faturista1` | idem (`FATURISTA1_PASSWORD` na produção) |

Para ver as senhas da produção:

```bash
ssh -i ~/.ssh/hospaudit-deploy.pem ubuntu@3.130.36.187 "sudo grep _PASSWORD /opt/hospaudit/.env.keycloak"
```

- O certificado do gateway é da CA própria do projeto. O navegador mostra "Não seguro": clique em
  **Avançado → Continuar**.
- O login é sempre pela tela do Keycloak. A interface não guarda senha nem token: ao recarregar a
  página, ela volta ao Keycloak, que reconhece a sessão sem pedir a senha de novo.
- **Página em branco?** Recarregue com **Ctrl+Shift+R**, porque o navegador pode ter guardado
  arquivos de uma versão anterior.
- Para trocar de perfil, use **Sair** no menu e entre com outro usuário. Para mostrar dois perfis ao
  mesmo tempo, use uma janela anônima para o segundo.

## 1. O caminho de uma conta

```text
Tasy manda a conta (mTLS) → Recebida → pré-auditoria (regras + IA local)
   ├─ sem ocorrência ................................→ Finalizada
   ├─ regra administrativa fatal ....................→ Rejeitada
   └─ com ocorrências ...............................→ Em revisão (auditor)
         auditor confirma/descarta e conclui
            ├─ sem glosa ............................→ Finalizada
            └─ com glosa ............................→ Aguardando hospital (faturista)
                  faturista aceita ou contesta
                     └─ contestação → Contestada → auditor mantém ou reverte → Finalizada
SGU manda o XML TISS (mTLS) → XML conferido ou XML divergente → SGU registra o pagamento → Paga
```

A IA **só sugere**. Toda sugestão aparece como ocorrência com a evidência numérica e o motivo, e
só vira glosa quando o auditor confirma.

## 2. Roteiro do auditor (`auditor1`)

Menu: **Fila de contas**, **Alertas de prazo** e **Regras**.

1. **Fila de contas:** as contas em revisão vêm ordenadas por prazo e valor. Cada linha mostra o
   prazo e as ocorrências abertas.
2. Abra uma conta e clique em **Assumir a conta**. Sem isso, a API não aceita decisões. O cabeçalho
   passa a mostrar que a conta está com você, e os outros auditores veem quem está com ela.
3. Aba **Ocorrências:** para cada uma, leia o motivo e a **evidência**. Nas sugestões da IA
   aparecem, por exemplo, o preço do item e da alternativa equivalente, os medicamentos da mesma
   classe ou a fase da cirurgia esperada e a cobrada.
   - **Confirmar:** abre o diálogo da decisão. Escreva a justificativa e confirme; a glosa é criada.
   - **Descartar:** a ocorrência não vira glosa. A justificativa também é obrigatória.
4. Aba **Itens:** confira os itens cobrados (código, descrição, setor, fase, quantidade e valor).
5. Aba **Documentos:** use **Baixar** para abrir os anexos. O download leva o seu token; não existe
   link direto para a API.
6. **Nova glosa manual**, se for preciso: informe o valor, o tipo e o motivo (pelo menos 10
   caracteres).
7. **Concluir revisão**, depois que não houver ocorrência aberta. Com glosa, a conta vai para
   "Aguardando hospital"; sem glosa, vai para "Finalizada".
8. Quando o hospital contestar, a conta volta com a aba **Contestações**. Leia o argumento, baixe os
   anexos e clique em **Responder**: escolha **Manter a glosa** ou **Reverter a glosa** e escreva a
   resposta.
9. **Devolver à fila**, se não for terminar a revisão: a conta fica livre para outro auditor.
10. **Alertas de prazo:** contas perto do vencimento ou já vencidas.

## 3. Roteiro do faturista do hospital (`faturista1`)

Menu: **Contas** e **Notificações**. O faturista só vê as contas do próprio hospital (HOSP-A).

1. **Notificações:** os eventos das contas, como "Glosas para responder" e conta finalizada. Use
   **Marcar como lida** para tirá-las da lista; **Todas** mostra também as já lidas.
2. **Contas:** a lista de contas enviadas pelo hospital. O filtro **Situação** mostra, por exemplo,
   só as que aguardam resposta. O botão **Responder** aparece nas contas com glosa pendente.
3. No detalhe da conta, cada glosa mostra o item, o motivo e o valor. Para cada uma:
   - **Aceitar glosa:** confirme no diálogo;
   - **Contestar a glosa:** escreva o argumento (de 10 a 4.000 caracteres) e anexe até 5 arquivos
     (PDF, PNG ou JPEG, até 10 MB cada). Depois, clique em **Enviar contestação**.
4. A resposta do auditor aparece na própria glosa ("Glosa mantida pela auditoria" ou revertida).
5. Com a conta finalizada, aparece o **Resultado consolidado**: valor cobrado, glosado e aprovado,
   item a item. Os botões **CSV** e **JSON** exportam o resultado.

## 4. Roteiro do gestor (`gestor1`)

Menu: **Regras**, **Indicadores**, **Prestadores**, **Trilha de auditoria** e **Trabalhos com
falha**.

1. **Regras:**
   - consulte o catálogo, com tipo, gravidade, escopo e versão;
   - **Nova regra:** o formulário é montado a partir do tipo escolhido. A combinação
     `ASSISTENCIAL` + `FATAL` fica bloqueada, porque uma regra assistencial nunca recusa a conta
     sozinha;
   - **Nova versão** publica uma versão nova, e as contas antigas continuam com a versão que as
     avaliou;
   - **Desativar** tira a regra das próximas avaliações.
2. **Indicadores:**
   - **Período:** escolha o período;
   - os quadros trazem contas recebidas e rejeitadas, total cobrado, glosa por tipo, sugestões da
     IA (aceitas e descartadas), regras que mais glosam, decisões por auditor, tempos do processo e
     contas por situação;
   - **Comparação com o processo manual:** use **Linha de base** para registrar o valor do processo
     manual de cada métrica.
3. **Prestadores:**
   - **Novo prestador** cadastra o hospital. O **segredo do webhook aparece uma vez só**: copie e
     guarde, porque o sistema não mostra de novo;
   - **Editar** troca o nome ou o webhook.
4. **Trilha de auditoria:**
   - quem fez o quê e quando, com filtro por objeto (**Filtrar**);
   - a verificação da cadeia mostra se algum registro foi alterado. **Verificar de novo** refaz a
     conferência.
5. **Trabalhos com falha:** tarefas da fila que esgotaram as tentativas. **Reprocessar** coloca a
   tarefa de volta na fila.

## 5. Os sistemas: Tasy e SGU (simulados)

O hospital (Tasy) e a operadora (SGU) não usam tela: falam com a API por **mTLS**, cada um com o seu
certificado. Na demonstração, eles são simulados por `infra/scripts/demo_cardio.sh`, que usa só as
contas sintéticas do exemplo cardiovascular.

| Passo | O que acontece |
| --- | --- |
| `preparar` | SGU vincula a carteirinha e autoriza as guias. Tasy manda 15 contas normais, que o auditor finaliza pela API para servirem de histórico da IA. Depois manda as 3 contas suspeitas: **stent** (medicamento de R$ 5.000 com equivalente de R$ 650), **troca de válvula** (dois protetores gástricos da mesma classe no mesmo dia) e **revascularização** (protamina cobrada na UTI, fora da fase da cirurgia). |
| `auditar` | Ensaio: faz pela API o que auditor e faturista fariam na tela. |
| `xml` | SGU manda o XML TISS com a glosa "esquecida" (sai **divergente**) e depois o corrigido (sai **conferido**). |
| `pagar` | SGU registra o pagamento. |
| `tudo` | Todos os passos em sequência, sem ninguém na tela. |

No ambiente de desenvolvimento, na raiz do repositório e com o ambiente no ar:

```bash
bash infra/scripts/demo_cardio.sh preparar
```

Contra a produção, siga a seção 5.1 de [`producao-aws.md`](producao-aws.md): copiar a PKI e o
`.env.keycloak` para uma pasta protegida e definir `DEMO_HOST`, `DEMO_CERTS_DIR` e
`DEMO_SECRETS_FILE`.

## 6. Roteiro da demonstração completa (cerca de 15 minutos)

Deixe três janelas abertas: o terminal, o navegador com o **auditor** e uma janela anônima com o
**faturista**.

1. **Terminal: os sistemas mandam os dados (2 min).** Rode `demo_cardio.sh preparar`. Mostre a saída:
   guias autorizadas pelo SGU, contas no formato nativo do Tasy por mTLS e a pré-auditoria (regras e
   IA local) terminando sozinha.
2. **Auditor: fila e IA (5 min).**
   - Abra a **Fila de contas**: as três contas `DEMO-CARDIO-…` estão "Em revisão".
   - Na conta **STENT**, clique em **Assumir a conta** e abra a sugestão `AI_COST_ALTERNATIVE`. A
     evidência mostra R$ 5.000 contra R$ 650 no catálogo e a economia. **Confirmar**, com a
     justificativa.
   - Na **VALVULA**, mostre `AI_THERAPEUTIC_REDUNDANCY`: omeprazol e pantoprazol, mesma classe, no
     mesmo dia.
   - Na **REVASCULARIZACAO**, mostre `AI_PHASE_OUTLIER`: protamina na UTI, quando no histórico ela só
     aparece no centro cirúrgico.
   - Descarte as ocorrências de regra que não se aplicam e use **Concluir revisão** nas três.
   - Ponto a destacar: a IA não glosa sozinha. Quem decide é o auditor, e a decisão fica na trilha.
3. **Faturista: resposta do hospital (3 min).** Na janela anônima, entre como `faturista1`.
   - **Notificações** mostra "Glosas para responder".
   - Na conta STENT, use **Contestar a glosa** com um argumento e um PDF qualquer.
   - Nas outras contas, use **Aceitar glosa**.
4. **Auditor: contestação (1 min).** Abra a conta STENT, aba **Contestações**, **Responder** →
   **Manter a glosa**. A conta fica "Finalizada".
5. **Terminal: XML e pagamento (2 min).**
   - `demo_cardio.sh xml`: o primeiro XML sai **divergente**, com o código e o valor esperado contra
     o recebido; o corrigido sai **conferido**.
   - `demo_cardio.sh pagar`: as contas ficam "Pagas".
6. **Faturista: resultado (1 min).** Na conta, mostre o **Resultado consolidado** e exporte em
   **CSV**.
7. **Gestor (1 min).** Entre como `gestor1`:
   - **Indicadores:** sugestões da IA aceitas e glosa por tipo;
   - **Trilha de auditoria:** cada decisão registrada, e a verificação mostrando a cadeia íntegra.

Para ensaiar sem ninguém na tela, use `demo_cardio.sh tudo`. Cada `preparar` cria uma rodada nova,
com guias novas, então dá para repetir quantas vezes quiser.

## 7. Problemas comuns

| Sintoma | O que fazer |
| --- | --- |
| Página em branco | Ctrl+Shift+R. Se continuar, confira se os scripts chegam com tipo JavaScript (`curl -sk -o /dev/null -w "%{content_type}" https://<host>/assets/<arquivo>.js`). |
| "Não seguro" no navegador | Esperado: a CA é do próprio projeto. **Avançado → Continuar**. |
| Os botões de decisão não aparecem | Clique em **Assumir a conta** antes. Se outro auditor estiver com ela, ele precisa usar **Devolver à fila**. |
| O faturista não entra | No servidor que já existia antes da 2.2.0, rode uma vez `sudo bash scripts/keycloak-web-client.sh` (seção 5.1 de `producao-aws.md`). |
| "Conta não encontrada" no portal | O faturista só vê as contas do próprio hospital (`hospital_code`). |
| `demo_cardio` falha com 503 | É o limite de taxa do gateway. O script já espera e tenta de novo; se persistir, rode de novo o passo. |
| XML "não há conta auditada para esta guia" | A conta ainda não foi finalizada. Conclua a auditoria antes do passo `xml`. |
