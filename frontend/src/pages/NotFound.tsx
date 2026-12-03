import { Link } from 'react-router'

import { Button } from '@/components/ui/button'

import { FullPageMessage } from './FullPageMessage'

export function NotFound() {
  return (
    <FullPageMessage title="Página não encontrada" embedded>
      <Button asChild variant="outline">
        <Link to="/">Voltar ao início</Link>
      </Button>
    </FullPageMessage>
  )
}
