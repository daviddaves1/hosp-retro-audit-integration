import { PlusIcon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { errorMessage } from '@/api/errors'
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
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDateTime } from '@/lib/format'

import { useCreateHospital, useHospitals, usePatchHospital } from './api'
import { SecretDialog } from './SecretDialog'
import type { Hospital } from './types'

const CODE_PATTERN = /^[0-9A-Za-z._-]{1,64}$/

function urlError(url: string): string | null {
  if (url === '') return null
  try {
    return new URL(url).protocol === 'https:' ? null : 'Use um endereço https://.'
  } catch {
    return 'Endereço inválido.'
  }
}

function CreateDialog({ onClose }: { onClose: () => void }) {
  const create = useCreateHospital()
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [webhook, setWebhook] = useState('')
  const [submitted, setSubmitted] = useState(false)
  const errors = {
    code: CODE_PATTERN.test(code) ? null : 'Letras, números, ponto, hífen ou sublinhado.',
    name: name.trim().length < 2 ? 'Informe o nome do prestador.' : null,
    webhook: urlError(webhook.trim()),
  }
  const show = (k: keyof typeof errors) => (submitted ? errors[k] : null)

  const close = () => {
    create.reset() // descarta o segredo da memória
    onClose()
  }

  if (create.data?.webhook_secret) {
    return (
      <SecretDialog code={create.data.code} secret={create.data.webhook_secret} onClose={close} />
    )
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) close()
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Novo prestador</DialogTitle>
          <DialogDescription>
            O código é o mesmo do certificado mTLS e do claim hospital_code dos faturistas.
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            setSubmitted(true)
            if (errors.code || errors.name || errors.webhook) return
            create.mutate({
              code,
              name: name.trim(),
              webhook_url: webhook.trim() || null,
            })
          }}
        >
          <FieldGroup>
            <Field data-invalid={show('code') ? true : undefined}>
              <FieldLabel htmlFor="hospital-code">Código *</FieldLabel>
              <Input
                id="hospital-code"
                className="font-mono"
                value={code}
                onChange={(e) => {
                  setCode(e.target.value.trim())
                }}
                aria-invalid={show('code') ? true : undefined}
              />
              {show('code') && <FieldError>{show('code')}</FieldError>}
            </Field>
            <Field data-invalid={show('name') ? true : undefined}>
              <FieldLabel htmlFor="hospital-name">Nome *</FieldLabel>
              <Input
                id="hospital-name"
                maxLength={200}
                value={name}
                onChange={(e) => {
                  setName(e.target.value)
                }}
                aria-invalid={show('name') ? true : undefined}
              />
              {show('name') && <FieldError>{show('name')}</FieldError>}
            </Field>
            <Field data-invalid={show('webhook') ? true : undefined}>
              <FieldLabel htmlFor="hospital-webhook">Webhook</FieldLabel>
              <Input
                id="hospital-webhook"
                type="url"
                placeholder="https://"
                value={webhook}
                onChange={(e) => {
                  setWebhook(e.target.value)
                }}
                aria-invalid={show('webhook') ? true : undefined}
              />
              <FieldDescription>
                Opcional. A API recusa endereços internos (proteção contra SSRF).
              </FieldDescription>
              {show('webhook') && <FieldError>{show('webhook')}</FieldError>}
            </Field>
          </FieldGroup>
          {create.isError && (
            <ErrorAlert error={create.error} title="O prestador não foi cadastrado" />
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={close}>
              Cancelar
            </Button>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending && <Spinner data-icon="inline-start" />}
              Cadastrar
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function EditDialog({ hospital, onClose }: { hospital: Hospital; onClose: () => void }) {
  const patch = usePatchHospital()
  const [active, setActive] = useState(hospital.active)
  const [webhook, setWebhook] = useState(hospital.webhook_url ?? '')
  const [submitted, setSubmitted] = useState(false)
  const error = urlError(webhook.trim())

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {hospital.code} · {hospital.name}
          </DialogTitle>
          <DialogDescription>
            Prestador inativo não envia contas; o histórico continua disponível.
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            setSubmitted(true)
            if (error) return
            patch.mutate(
              {
                code: hospital.code,
                body: {
                  active: active === hospital.active ? null : active,
                  rotate_webhook_secret: false,
                  // "" limpa o webhook; null mantém como está
                  webhook_url:
                    webhook.trim() === (hospital.webhook_url ?? '') ? null : webhook.trim(),
                },
              },
              {
                onSuccess: () => {
                  toast.success(`Prestador ${hospital.code} atualizado.`)
                  onClose()
                },
              },
            )
          }}
        >
          <FieldGroup>
            <Field orientation="horizontal">
              <Switch id="hospital-active" checked={active} onCheckedChange={setActive} />
              <FieldLabel htmlFor="hospital-active">Ativo</FieldLabel>
            </Field>
            <Field data-invalid={submitted && error ? true : undefined}>
              <FieldLabel htmlFor="hospital-edit-webhook">Webhook</FieldLabel>
              <Input
                id="hospital-edit-webhook"
                type="url"
                placeholder="https://"
                value={webhook}
                onChange={(e) => {
                  setWebhook(e.target.value)
                }}
                aria-invalid={submitted && error ? true : undefined}
              />
              <FieldDescription>Deixe vazio para parar de enviar notificações.</FieldDescription>
              {submitted && error && <FieldError>{error}</FieldError>}
            </Field>
          </FieldGroup>
          {patch.isError && <ErrorAlert error={patch.error} title="O prestador não foi alterado" />}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancelar
            </Button>
            <Button type="submit" disabled={patch.isPending}>
              {patch.isPending && <Spinner data-icon="inline-start" />}
              Salvar
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function RotateSecret({ hospital }: { hospital: Hospital }) {
  const patch = usePatchHospital()
  if (patch.data?.webhook_secret) {
    return (
      <SecretDialog
        code={hospital.code}
        secret={patch.data.webhook_secret}
        onClose={() => {
          patch.reset() // descarta o segredo da memória
        }}
      />
    )
  }
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button
          size="sm"
          variant="ghost"
          aria-label={`Rotacionar segredo de ${hospital.code}`}
          disabled={patch.isPending}
        >
          Rotacionar segredo
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Rotacionar o segredo de {hospital.code}?</AlertDialogTitle>
          <AlertDialogDescription>
            O segredo atual deixa de valer na hora: as notificações seguintes vão com o novo, e o
            hospital precisa atualizar o dele.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancelar</AlertDialogCancel>
          <AlertDialogAction
            onClick={() => {
              patch.mutate(
                { code: hospital.code, body: { rotate_webhook_secret: true } },
                { onError: (error) => toast.error(errorMessage(error)) },
              )
            }}
          >
            Rotacionar
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** Prestadores (hospitais) cadastrados pela operadora. */
export function ProvidersPage() {
  const hospitals = useHospitals()
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState<Hospital | null>(null)

  return (
    <section className="flex flex-col gap-4">
      <div className="flex justify-end">
        <Button
          onClick={() => {
            setCreating(true)
          }}
        >
          <PlusIcon data-icon="inline-start" />
          Novo prestador
        </Button>
      </div>
      {hospitals.isError && (
        <ErrorAlert error={hospitals.error} title="Não foi possível carregar os prestadores" />
      )}
      {hospitals.isPending && <Skeleton className="h-48 w-full" />}
      {hospitals.data?.length === 0 && (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>Nenhum prestador</EmptyTitle>
            <EmptyDescription>Cadastre o primeiro hospital.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
      {hospitals.data && hospitals.data.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Código</TableHead>
              <TableHead>Nome</TableHead>
              <TableHead>Situação</TableHead>
              <TableHead>Webhook</TableHead>
              <TableHead>Cadastro</TableHead>
              <TableHead>
                <span className="sr-only">Ações</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {hospitals.data.map((h) => (
              <TableRow key={h.id}>
                <TableCell className="font-mono text-xs">{h.code}</TableCell>
                <TableCell>{h.name}</TableCell>
                <TableCell>
                  <Badge variant={h.active ? 'default' : 'outline'}>
                    {h.active ? 'Ativo' : 'Inativo'}
                  </Badge>
                </TableCell>
                <TableCell className="max-w-64">
                  <span className="block truncate text-sm">{h.webhook_url ?? '—'}</span>
                  <span className="text-xs text-muted-foreground">
                    {h.has_webhook_secret ? 'Segredo configurado' : 'Sem segredo'}
                  </span>
                </TableCell>
                <TableCell className="text-sm whitespace-nowrap">
                  {formatDateTime(h.created_at)}
                </TableCell>
                <TableCell>
                  <div className="flex gap-1">
                    <Button
                      size="sm"
                      variant="outline"
                      aria-label={`Editar ${h.code}`}
                      onClick={() => {
                        setEditing(h)
                      }}
                    >
                      Editar
                    </Button>
                    <RotateSecret hospital={h} />
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {creating && (
        <CreateDialog
          onClose={() => {
            setCreating(false)
          }}
        />
      )}
      {editing && (
        <EditDialog
          hospital={editing}
          onClose={() => {
            setEditing(null)
          }}
        />
      )}
    </section>
  )
}
