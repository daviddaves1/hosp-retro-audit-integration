import { useMemo, useState } from 'react'
import { toast } from 'sonner'

import type { GlosaType, Severity } from '@/api/types'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Field,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
  FieldSeparator,
} from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { GLOSA_TYPE, RULE_SCOPE, SEVERITY } from '@/domain/labels'

import { useContracts, useCreateRule, useNewRuleVersion, useRuleKinds } from './api'
import {
  ASSISTENCIAL_FATAL_MESSAGE,
  isBlockedCombination,
  RULE_CODE_PATTERN,
  todayIso,
} from './governance'
import { ParamsFields } from './ParamsFields'
import { buildParams, initialValues, paramFields, type ParamValues } from './schemaForm'
import type { Rule, RuleBody, RuleScope } from './types'

const SCOPES = Object.keys(RULE_SCOPE) as RuleScope[]

/** Cadastro de regra (versão 1) ou nova versão de uma regra existente. */
export function RuleFormDialog({ rule, onClose }: { rule?: Rule; onClose: () => void }) {
  const editing = rule !== undefined
  const kinds = useRuleKinds()
  const create = useCreateRule()
  const version = useNewRuleVersion()
  const mutation = editing ? version : create

  const [code, setCode] = useState(rule?.code ?? '')
  const [scope, setScope] = useState<RuleScope>(rule?.scope ?? 'OPERATOR')
  const [contractCode, setContractCode] = useState('')
  const [name, setName] = useState(rule?.name ?? '')
  const [description, setDescription] = useState(rule?.description ?? '')
  const [kind, setKind] = useState(rule?.kind ?? '')
  const [severity, setSeverity] = useState<Severity>(rule?.severity ?? 'NON_FATAL')
  const [glosaType, setGlosaType] = useState<GlosaType>(rule?.glosa_type ?? 'ADMINISTRATIVA')
  const [validFrom, setValidFrom] = useState(todayIso())
  const [validTo, setValidTo] = useState('')
  const [params, setParams] = useState<ParamValues | null>(null)
  const [submitted, setSubmitted] = useState(false)
  const contracts = useContracts(scope === 'CONTRACT')

  const kindInfo = kinds.data?.find((k) => k.kind === kind)
  const fields = useMemo(() => (kindInfo ? paramFields(kindInfo.params_schema) : []), [kindInfo])
  // Os valores dos parâmetros nascem do tipo escolhido (ou dos parâmetros da versão atual).
  const values =
    params ?? initialValues(fields, editing && rule.kind === kind ? rule.params : undefined)
  const built = buildParams(fields, values)

  const errors: Record<string, string | null> = {
    code:
      !editing && !RULE_CODE_PATTERN.test(code)
        ? 'Use maiúsculas, números e _ (ex.: TAXA_SALA_MULTIPLA).'
        : null,
    contract: !editing && scope === 'CONTRACT' && !contractCode ? 'Escolha o contrato.' : null,
    name: name.trim().length < 3 ? 'Dê um nome com pelo menos 3 caracteres.' : null,
    kind: !kind ? 'Escolha o tipo da regra.' : null,
    validTo: validTo && validTo < validFrom ? 'O fim da vigência é antes do início.' : null,
    governance: isBlockedCombination(severity, glosaType) ? ASSISTENCIAL_FATAL_MESSAGE : null,
  }
  const show = (key: string) => (submitted ? errors[key] : null)
  const invalid = Object.values(errors).some(Boolean) || Object.keys(built.errors).length > 0

  const submit = () => {
    setSubmitted(true)
    if (invalid) return
    const body: RuleBody = {
      name: name.trim(),
      description: description.trim() || null,
      kind,
      params: built.params,
      severity,
      glosa_type: glosaType,
      valid_from: validFrom,
      valid_to: validTo || null,
    }
    const onSuccess = () => {
      toast.success(editing ? `Nova versão de ${rule.code} publicada.` : `Regra ${code} criada.`)
      onClose()
    }
    if (editing) {
      version.mutate({ ruleId: rule.id, body }, { onSuccess })
    } else {
      create.mutate(
        { ...body, code, scope, contract_code: scope === 'CONTRACT' ? contractCode : null },
        { onSuccess },
      )
    }
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{editing ? `Nova versão de ${rule.code}` : 'Nova regra'}</DialogTitle>
          <DialogDescription>
            {editing
              ? `A versão ${String(rule.version + 1)} substitui a ${String(rule.version)} a partir do início da vigência. As contas já auditadas guardam a versão usada.`
              : 'A regra vale para as contas que entrarem a partir do início da vigência.'}
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            submit()
          }}
        >
          <FieldGroup>
            {!editing && (
              <div className="grid gap-4 sm:grid-cols-2">
                <Field data-invalid={show('code') ? true : undefined}>
                  <FieldLabel htmlFor="rule-code">Código *</FieldLabel>
                  <Input
                    id="rule-code"
                    className="font-mono"
                    value={code}
                    onChange={(e) => {
                      setCode(e.target.value.toUpperCase())
                    }}
                    aria-invalid={show('code') ? true : undefined}
                  />
                  {show('code') && <FieldError>{show('code')}</FieldError>}
                </Field>
                <Field>
                  <FieldLabel htmlFor="rule-scope">Abrangência</FieldLabel>
                  <Select
                    value={scope}
                    onValueChange={(v) => {
                      setScope(v as RuleScope)
                    }}
                  >
                    <SelectTrigger id="rule-scope">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        {SCOPES.map((s) => (
                          <SelectItem key={s} value={s}>
                            {RULE_SCOPE[s]}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>
              </div>
            )}
            {!editing && scope === 'CONTRACT' && (
              <Field data-invalid={show('contract') ? true : undefined}>
                <FieldLabel htmlFor="rule-contract">Contrato *</FieldLabel>
                <Select value={contractCode} onValueChange={setContractCode}>
                  <SelectTrigger
                    id="rule-contract"
                    aria-invalid={show('contract') ? true : undefined}
                  >
                    <SelectValue placeholder={contracts.isPending ? 'Carregando…' : 'Escolha'} />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {(contracts.data ?? []).map((c) => (
                        <SelectItem key={c.id} value={c.code}>
                          {c.code} · {c.name}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
                {contracts.data?.length === 0 && (
                  <FieldDescription>
                    Nenhum contrato cadastrado. Os contratos chegam pela integração com a operadora.
                  </FieldDescription>
                )}
                {show('contract') && <FieldError>{show('contract')}</FieldError>}
              </Field>
            )}
            <Field data-invalid={show('name') ? true : undefined}>
              <FieldLabel htmlFor="rule-name">Nome *</FieldLabel>
              <Input
                id="rule-name"
                value={name}
                maxLength={200}
                onChange={(e) => {
                  setName(e.target.value)
                }}
                aria-invalid={show('name') ? true : undefined}
              />
              {show('name') && <FieldError>{show('name')}</FieldError>}
            </Field>
            <Field>
              <FieldLabel htmlFor="rule-description">Descrição</FieldLabel>
              <Textarea
                id="rule-description"
                rows={2}
                maxLength={2000}
                value={description}
                onChange={(e) => {
                  setDescription(e.target.value)
                }}
              />
            </Field>
            <Field data-invalid={show('kind') ? true : undefined}>
              <FieldLabel htmlFor="rule-kind">Tipo de regra *</FieldLabel>
              <Select
                value={kind}
                disabled={editing}
                onValueChange={(v) => {
                  setKind(v)
                  setParams(null)
                }}
              >
                <SelectTrigger id="rule-kind" aria-invalid={show('kind') ? true : undefined}>
                  <SelectValue placeholder={kinds.isPending ? 'Carregando…' : 'Escolha'} />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    {(kinds.data ?? []).map((k) => (
                      <SelectItem key={k.kind} value={k.kind}>
                        {k.title}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
              {kindInfo && <FieldDescription>{kindInfo.description}</FieldDescription>}
              {show('kind') && <FieldError>{show('kind')}</FieldError>}
            </Field>
            {kindInfo && (
              <>
                <FieldSeparator>Parâmetros</FieldSeparator>
                <ParamsFields
                  fields={fields}
                  values={values}
                  errors={submitted ? built.errors : {}}
                  onChange={(field, value) => {
                    setParams({ ...values, [field]: value })
                  }}
                />
                <FieldSeparator />
              </>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field>
                <FieldLabel htmlFor="rule-glosa-type">Tipo de glosa</FieldLabel>
                <Select
                  value={glosaType}
                  onValueChange={(v) => {
                    const next = v as GlosaType
                    setGlosaType(next)
                    if (isBlockedCombination(severity, next)) setSeverity('NON_FATAL')
                  }}
                >
                  <SelectTrigger id="rule-glosa-type">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {(Object.keys(GLOSA_TYPE) as GlosaType[]).map((t) => (
                        <SelectItem key={t} value={t}>
                          {GLOSA_TYPE[t]}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
              <Field data-invalid={show('governance') ? true : undefined}>
                <FieldLabel htmlFor="rule-severity">Severidade</FieldLabel>
                <Select
                  value={severity}
                  onValueChange={(v) => {
                    setSeverity(v as Severity)
                  }}
                >
                  <SelectTrigger id="rule-severity">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {(Object.keys(SEVERITY) as Severity[]).map((s) => (
                        <SelectItem key={s} value={s} disabled={isBlockedCombination(s, glosaType)}>
                          {SEVERITY[s]}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
                <FieldDescription>
                  {glosaType === 'ASSISTENCIAL'
                    ? ASSISTENCIAL_FATAL_MESSAGE
                    : 'Fatal glosa sozinha na pré-auditoria; não fatal vai para o auditor.'}
                </FieldDescription>
                {show('governance') && <FieldError>{show('governance')}</FieldError>}
              </Field>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field>
                <FieldLabel htmlFor="rule-valid-from">Início da vigência</FieldLabel>
                <Input
                  id="rule-valid-from"
                  type="date"
                  value={validFrom}
                  onChange={(e) => {
                    setValidFrom(e.target.value)
                  }}
                />
              </Field>
              <Field data-invalid={show('validTo') ? true : undefined}>
                <FieldLabel htmlFor="rule-valid-to">Fim da vigência</FieldLabel>
                <Input
                  id="rule-valid-to"
                  type="date"
                  value={validTo}
                  onChange={(e) => {
                    setValidTo(e.target.value)
                  }}
                  aria-invalid={show('validTo') ? true : undefined}
                />
                <FieldDescription>Opcional: vazio vale até nova versão.</FieldDescription>
                {show('validTo') && <FieldError>{show('validTo')}</FieldError>}
              </Field>
            </div>
          </FieldGroup>
          {mutation.isError && (
            <ErrorAlert
              error={mutation.error}
              title={editing ? 'A nova versão não foi publicada' : 'A regra não foi criada'}
            />
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancelar
            </Button>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending && <Spinner data-icon="inline-start" />}
              {editing ? 'Publicar versão' : 'Criar regra'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
