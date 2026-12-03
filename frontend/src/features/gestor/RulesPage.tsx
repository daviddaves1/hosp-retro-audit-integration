import { PlusIcon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { errorMessage } from '@/api/errors'
import { usePrincipal } from '@/auth/context'
import { hasAnyRole } from '@/auth/token'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { GLOSA_TYPE, RULE_SCOPE, SEVERITY } from '@/domain/labels'
import { formatDate } from '@/lib/format'

import { useContracts, useDeactivateRule, useRuleKinds, useRules } from './api'
import { RuleFormDialog } from './RuleFormDialog'
import type { Rule } from './types'

function DeactivateButton({ rule }: { rule: Rule }) {
  const deactivate = useDeactivateRule()
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button
          size="sm"
          variant="ghost"
          aria-label={`Desativar ${rule.code}`}
          disabled={deactivate.isPending}
        >
          Desativar
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Desativar {rule.code}?</AlertDialogTitle>
          <AlertDialogDescription>
            A regra deixa de valer para as próximas contas. As ocorrências já geradas continuam
            registradas com esta versão.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancelar</AlertDialogCancel>
          <AlertDialogAction
            onClick={() => {
              deactivate.mutate(rule.id, {
                onSuccess: () => toast.success(`Regra ${rule.code} desativada.`),
                onError: (error) => toast.error(errorMessage(error)),
              })
            }}
          >
            Desativar
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** Catálogo de regras (RF08): o auditor consulta, o gestor cadastra, versiona e desativa. */
export function RulesPage() {
  const isGestor = hasAnyRole(usePrincipal(), ['GESTOR'])
  const [filter, setFilter] = useState<'active' | 'all'>('active')
  const rules = useRules(filter === 'active')
  const kinds = useRuleKinds()
  const contracts = useContracts(isGestor)
  const [form, setForm] = useState<{ rule?: Rule } | null>(null)

  const kindTitle = new Map((kinds.data ?? []).map((k) => [k.kind, k.title]))
  const contractCode = new Map((contracts.data ?? []).map((c) => [c.id, c.code]))

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ToggleGroup
          type="single"
          variant="outline"
          value={filter}
          onValueChange={(v) => {
            if (v === 'active' || v === 'all') setFilter(v)
          }}
          aria-label="Regras exibidas"
        >
          <ToggleGroupItem value="active">Só ativas</ToggleGroupItem>
          <ToggleGroupItem value="all">Todas as versões</ToggleGroupItem>
        </ToggleGroup>
        {isGestor && (
          <Button
            onClick={() => {
              setForm({})
            }}
          >
            <PlusIcon data-icon="inline-start" />
            Nova regra
          </Button>
        )}
      </div>

      {rules.isError && (
        <ErrorAlert error={rules.error} title="Não foi possível carregar as regras" />
      )}
      {rules.isPending && <Skeleton className="h-64 w-full" />}
      {rules.data?.length === 0 && (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>Nenhuma regra</EmptyTitle>
            <EmptyDescription>O catálogo de regras está vazio.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
      {rules.data && rules.data.length > 0 && (
        <Table>
          <TableCaption>
            {rules.data.length} {rules.data.length === 1 ? 'regra' : 'regras'}
            {filter === 'active' ? ' ativas.' : ', com as versões anteriores.'}
          </TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead>Código</TableHead>
              <TableHead>Nome</TableHead>
              <TableHead>Tipo</TableHead>
              <TableHead>Abrangência</TableHead>
              <TableHead>Glosa</TableHead>
              <TableHead>Vigência</TableHead>
              <TableHead>Situação</TableHead>
              {isGestor && (
                <TableHead>
                  <span className="sr-only">Ações</span>
                </TableHead>
              )}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rules.data.map((rule) => (
              <TableRow key={rule.id}>
                <TableCell className="font-mono text-xs">
                  {rule.code}
                  <span className="block text-muted-foreground">v{rule.version}</span>
                </TableCell>
                <TableCell className="max-w-72">
                  <span className="line-clamp-2">{rule.name}</span>
                  {rule.description && (
                    <span className="line-clamp-2 text-xs text-muted-foreground">
                      {rule.description}
                    </span>
                  )}
                </TableCell>
                <TableCell className="max-w-56 text-sm">
                  {kindTitle.get(rule.kind) ?? rule.kind}
                </TableCell>
                <TableCell>
                  {RULE_SCOPE[rule.scope]}
                  {rule.contract_id && (
                    <span className="block text-xs text-muted-foreground">
                      {contractCode.get(rule.contract_id) ?? 'contrato'}
                    </span>
                  )}
                </TableCell>
                <TableCell>
                  <div className="flex flex-col items-start gap-1">
                    <Badge variant={rule.severity === 'FATAL' ? 'destructive' : 'secondary'}>
                      {SEVERITY[rule.severity]}
                    </Badge>
                    <Badge variant="outline">{GLOSA_TYPE[rule.glosa_type]}</Badge>
                  </div>
                </TableCell>
                <TableCell className="text-sm whitespace-nowrap">
                  {formatDate(rule.valid_from)}
                  <span className="block text-muted-foreground">
                    {rule.valid_to ? `até ${formatDate(rule.valid_to)}` : 'sem fim'}
                  </span>
                </TableCell>
                <TableCell>
                  <Badge variant={rule.active ? 'default' : 'outline'}>
                    {rule.active ? 'Ativa' : 'Inativa'}
                  </Badge>
                </TableCell>
                {isGestor && (
                  <TableCell>
                    {rule.active && (
                      <div className="flex gap-1">
                        <Button
                          size="sm"
                          variant="outline"
                          aria-label={`Nova versão de ${rule.code}`}
                          onClick={() => {
                            setForm({ rule })
                          }}
                        >
                          Nova versão
                        </Button>
                        <DeactivateButton rule={rule} />
                      </div>
                    )}
                  </TableCell>
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {form && (
        <RuleFormDialog
          rule={form.rule}
          onClose={() => {
            setForm(null)
          }}
        />
      )}
    </section>
  )
}
