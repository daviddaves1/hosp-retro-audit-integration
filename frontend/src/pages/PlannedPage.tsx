import { ConstructionIcon } from 'lucide-react'

import type { NavItem } from '@/app/nav'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'

/** Lugar reservado para as telas dos próximos itens do ROADMAP. */
export function PlannedPage({ item }: { item: NavItem }) {
  return (
    <Empty className="min-h-[60vh]">
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <ConstructionIcon aria-hidden />
        </EmptyMedia>
        <EmptyTitle>{item.label}</EmptyTitle>
        <EmptyDescription>
          Esta tela será entregue no item {item.planned} do ROADMAP.
        </EmptyDescription>
      </EmptyHeader>
    </Empty>
  )
}
