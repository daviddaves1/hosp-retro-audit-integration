import { LoaderCircleIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from '@/components/ui/empty'
import { cn } from '@/lib/utils'

export function FullPageMessage({
  title,
  description,
  loading = false,
  embedded = false,
  children,
}: {
  title: string
  description?: string
  loading?: boolean
  /** Dentro do layout (sem ocupar a tela toda). */
  embedded?: boolean
  children?: ReactNode
}) {
  return (
    <main
      className={cn(
        'flex items-center justify-center p-6',
        embedded ? 'min-h-[60vh]' : 'min-h-svh',
      )}
    >
      <Empty>
        <EmptyHeader>
          {loading && (
            <EmptyMedia variant="icon">
              <LoaderCircleIcon className="animate-spin" aria-hidden />
            </EmptyMedia>
          )}
          <EmptyTitle>{title}</EmptyTitle>
          {description && <EmptyDescription>{description}</EmptyDescription>}
        </EmptyHeader>
        {children && <EmptyContent>{children}</EmptyContent>}
      </Empty>
    </main>
  )
}
