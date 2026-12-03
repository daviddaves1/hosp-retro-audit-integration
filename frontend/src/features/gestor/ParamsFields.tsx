import { Checkbox } from '@/components/ui/checkbox'
import {
  Field,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
  FieldLegend,
  FieldSet,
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
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

import type { ParamField, ParamValue, ParamValues } from './schemaForm'

function hint(field: ParamField): string | undefined {
  const parts: string[] = []
  if (field.help) parts.push(field.help)
  if (field.kind === 'string-list') parts.push('Separe por vírgula.')
  if (field.kind === 'json') parts.push('Valor em JSON.')
  if (!field.required && field.kind !== 'boolean') parts.push('Opcional: vazio usa o padrão.')
  return parts.length > 0 ? parts.join(' ') : undefined
}

/** Campos dos parâmetros da regra, gerados pelo schema do tipo (schemaForm.ts). */
export function ParamsFields({
  fields,
  values,
  errors,
  onChange,
}: {
  fields: ParamField[]
  values: ParamValues
  errors: Record<string, string>
  onChange: (name: string, value: ParamValue) => void
}) {
  if (fields.length === 0) {
    return <p className="text-sm text-muted-foreground">Este tipo de regra não tem parâmetros.</p>
  }
  return (
    <FieldGroup>
      {fields.map((field) => {
        const id = `param-${field.name}`
        const value = values[field.name]
        const error = errors[field.name]
        const invalid = error ? true : undefined
        const label = `${field.label}${field.required ? ' *' : ''}`

        if (field.kind === 'boolean') {
          return (
            <Field key={field.name} orientation="horizontal">
              <Switch
                id={id}
                checked={value === true}
                onCheckedChange={(checked) => {
                  onChange(field.name, checked)
                }}
              />
              <FieldLabel htmlFor={id}>{field.label}</FieldLabel>
            </Field>
          )
        }

        if (field.kind === 'enum-list') {
          const selected = Array.isArray(value) ? value : []
          return (
            <FieldSet key={field.name} data-invalid={invalid}>
              <FieldLegend variant="label">{label}</FieldLegend>
              {hint(field) && <FieldDescription>{hint(field)}</FieldDescription>}
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {(field.options ?? []).map((option) => (
                  <Field key={option.value} orientation="horizontal">
                    <Checkbox
                      id={`${id}-${option.value}`}
                      checked={selected.includes(option.value)}
                      onCheckedChange={(checked) => {
                        onChange(
                          field.name,
                          checked === true
                            ? [...selected, option.value]
                            : selected.filter((v) => v !== option.value),
                        )
                      }}
                    />
                    <FieldLabel htmlFor={`${id}-${option.value}`} className="font-normal">
                      {option.label}
                    </FieldLabel>
                  </Field>
                ))}
              </div>
              {error && <FieldError>{error}</FieldError>}
            </FieldSet>
          )
        }

        const text = typeof value === 'string' ? value : ''
        return (
          <Field key={field.name} data-invalid={invalid}>
            <FieldLabel htmlFor={id}>{label}</FieldLabel>
            {field.kind === 'enum' ? (
              <Select
                value={text}
                onValueChange={(v) => {
                  onChange(field.name, v)
                }}
              >
                <SelectTrigger id={id} aria-invalid={invalid}>
                  <SelectValue placeholder="Escolha" />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    {(field.options ?? []).map((o) => (
                      <SelectItem key={o.value} value={o.value}>
                        {o.label}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            ) : field.kind === 'json' ? (
              <Textarea
                id={id}
                rows={3}
                className="font-mono text-xs"
                value={text}
                aria-invalid={invalid}
                onChange={(e) => {
                  onChange(field.name, e.target.value)
                }}
              />
            ) : (
              <Input
                id={id}
                value={text}
                inputMode={
                  field.kind === 'integer'
                    ? 'numeric'
                    : field.kind === 'decimal'
                      ? 'decimal'
                      : undefined
                }
                aria-invalid={invalid}
                onChange={(e) => {
                  onChange(field.name, e.target.value)
                }}
              />
            )}
            {hint(field) && <FieldDescription>{hint(field)}</FieldDescription>}
            {error && <FieldError>{error}</FieldError>}
          </Field>
        )
      })}
    </FieldGroup>
  )
}
