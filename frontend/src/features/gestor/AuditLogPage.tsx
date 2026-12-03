import { ShieldAlertIcon, ShieldCheckIcon } from 'lucide-react'
import { useState } from 'react'

import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Field, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDateTime, formatNumber } from '@/lib/format'

import { useAuditLog, useVerifyChain } from './api'

/** Ações gravadas pela trilha (audit_trail.record). Ação nova aparece com o nome técnico. */
const ACTIONS: Record<string, string> = {
  ACCOUNT_RECEIVED: 'Conta recebida',
  ACCOUNT_REJECTED: 'Conta rejeitada',
  ACCOUNT_CLAIMED: 'Conta assumida',
  ACCOUNT_RELEASED: 'Conta devolvida à fila',
  ACCOUNT_STATUS_CHANGED: 'Situação da conta alterada',
  ACCOUNT_VIEWED: 'Conta consultada',
  PRE_AUDIT_COMPLETED: 'Pré-auditoria concluída',
  FINDING_DECIDED: 'Ocorrência decidida',
  GLOSA_CREATED: 'Glosa criada',
  GLOSA_ACCEPTED: 'Glosa aceita',
  GLOSA_CONTESTED: 'Glosa contestada',
  CONTESTATION_REPLIED: 'Contestação respondida',
  DOCUMENT_UPLOADED: 'Documento enviado',
  DOCUMENT_ACCESSED: 'Documento acessado',
  HOSPITAL_CREATED: 'Prestador cadastrado',
  HOSPITAL_UPDATED: 'Prestador alterado',
  RULE_CREATED: 'Regra criada',
  RULE_VERSIONED: 'Nova versão de regra',
  RULE_DEACTIVATED: 'Regra desativada',
  BASELINE_SET: 'Linha de base registrada',
  JOB_RETRIED: 'Trabalho reprocessado',
  AUTHORIZATION_UPSERTED: 'Autorização recebida',
  CARDS_UPSERTED: 'Carteirinhas recebidas',
  CONTRACT_UPSERTED: 'Contrato recebido',
  REFERENCE_CATALOG_LOADED: 'Catálogo de referência carregado',
}

const LIMITS = ['50', '100', '200', '500']

function ChainSeal() {
  const verify = useVerifyChain()
  if (verify.isError)
    return <ErrorAlert error={verify.error} title="Não foi possível verificar a cadeia" />
  if (!verify.data) {
    return (
      <Alert>
        <Spinner aria-hidden />
        <AlertTitle>Verificando a cadeia de hashes…</AlertTitle>
      </Alert>
    )
  }
  const { valid, entries_checked: checked, first_invalid_id: firstInvalid } = verify.data
  return (
    <Alert variant={valid ? 'default' : 'destructive'}>
      {valid ? <ShieldCheckIcon aria-hidden /> : <ShieldAlertIcon aria-hidden />}
      <AlertTitle>{valid ? 'Trilha íntegra' : 'Trilha adulterada'}</AlertTitle>
      <AlertDescription className="flex flex-wrap items-center gap-3">
        <span>
          {valid
            ? `${formatNumber(checked)} registros conferidos: cada um bate com o hash do anterior.`
            : `A cadeia quebra no registro ${String(firstInvalid ?? '?')}. Acione a segurança: nenhum registro pode ser alterado.`}
        </span>
        <Button
          size="sm"
          variant="outline"
          disabled={verify.isFetching}
          onClick={() => void verify.refetch()}
        >
          {verify.isFetching && <Spinner data-icon="inline-start" />}
          Verificar de novo
        </Button>
      </AlertDescription>
    </Alert>
  )
}

/** Trilha de auditoria imutável (RNF06) e o selo de integridade da cadeia (ADR-003). */
export function AuditLogPage() {
  const [entityId, setEntityId] = useState('')
  const [applied, setApplied] = useState('')
  const [limit, setLimit] = useState('100')
  const log = useAuditLog(applied, Number(limit))

  return (
    <section className="flex flex-col gap-4">
      <ChainSeal />
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          setApplied(entityId.trim())
        }}
      >
        <Field className="w-80">
          <FieldLabel htmlFor="audit-entity">Identificador (conta, glosa, regra…)</FieldLabel>
          <Input
            id="audit-entity"
            className="font-mono text-xs"
            value={entityId}
            onChange={(e) => {
              setEntityId(e.target.value)
            }}
          />
        </Field>
        <Field className="w-32">
          <FieldLabel htmlFor="audit-limit">Registros</FieldLabel>
          <Select value={limit} onValueChange={setLimit}>
            <SelectTrigger id="audit-limit">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                {LIMITS.map((l) => (
                  <SelectItem key={l} value={l}>
                    {l}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        </Field>
        <Button type="submit" variant="outline">
          Filtrar
        </Button>
        {applied && (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setEntityId('')
              setApplied('')
            }}
          >
            Limpar filtro
          </Button>
        )}
      </form>

      {log.isError && <ErrorAlert error={log.error} title="Não foi possível carregar a trilha" />}
      {log.isPending && <Skeleton className="h-64 w-full" />}
      {log.data && (
        <Table>
          <TableCaption>
            {log.data.length === 0
              ? 'Nenhum registro.'
              : `${String(log.data.length)} registros mais recentes${applied ? ' do identificador' : ''}.`}
          </TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead className="text-right">#</TableHead>
              <TableHead>Quando</TableHead>
              <TableHead>Quem</TableHead>
              <TableHead>Ação</TableHead>
              <TableHead>Objeto</TableHead>
              <TableHead>Detalhes</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {log.data.map((e) => (
              <TableRow key={e.id}>
                <TableCell className="text-right tabular-nums">{e.id}</TableCell>
                <TableCell className="text-sm whitespace-nowrap">{formatDateTime(e.at)}</TableCell>
                <TableCell>
                  {e.actor}
                  {e.roles && e.roles.length > 0 && (
                    <span className="block text-xs text-muted-foreground">
                      {e.roles.join(', ')}
                    </span>
                  )}
                </TableCell>
                <TableCell>{ACTIONS[e.action] ?? e.action}</TableCell>
                <TableCell className="max-w-48">
                  <span className="text-xs text-muted-foreground">{e.entity_type}</span>
                  <button
                    type="button"
                    className="block max-w-48 truncate font-mono text-xs underline-offset-2 hover:underline"
                    title="Filtrar por este identificador"
                    aria-label={`Filtrar por ${e.entity_id}`}
                    onClick={() => {
                      setEntityId(e.entity_id)
                      setApplied(e.entity_id)
                    }}
                  >
                    {e.entity_id}
                  </button>
                </TableCell>
                <TableCell className="max-w-80">
                  {e.details && Object.keys(e.details).length > 0 ? (
                    <details>
                      <summary className="cursor-pointer text-sm">Ver</summary>
                      <pre className="mt-2 max-h-48 overflow-auto rounded bg-muted p-2 text-xs whitespace-pre-wrap">
                        {JSON.stringify(e.details, null, 2)}
                      </pre>
                    </details>
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                  <span
                    className="block font-mono text-[10px] text-muted-foreground"
                    title={e.hash}
                  >
                    hash {e.hash.slice(0, 12)}…
                  </span>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  )
}
