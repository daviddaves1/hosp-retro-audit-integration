import { Badge } from '@/components/ui/badge'
import { daysUntil, formatDate } from '@/lib/format'

import { DEADLINE_WARNING_DAYS } from './api'

/** Prazo de pagamento com destaque quando vencido ou perto de vencer (RF12). */
export function DeadlineBadge({ deadline, today }: { deadline: string | null; today?: Date }) {
  if (!deadline) return <span className="text-muted-foreground">Sem prazo</span>
  const days = daysUntil(deadline, today)
  const date = formatDate(deadline)
  if (days < 0) {
    return (
      <span className="flex items-center gap-2">
        {date}
        <Badge variant="destructive">
          Vencido há {-days} {-days === 1 ? 'dia' : 'dias'}
        </Badge>
      </span>
    )
  }
  if (days <= DEADLINE_WARNING_DAYS) {
    const label = days === 0 ? 'Vence hoje' : `Vence em ${days} ${days === 1 ? 'dia' : 'dias'}`
    return (
      <span className="flex items-center gap-2">
        {date}
        <Badge variant="secondary">{label}</Badge>
      </span>
    )
  }
  return <span>{date}</span>
}
