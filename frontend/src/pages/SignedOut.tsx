import { useAuth } from '@/auth/context'
import { Button } from '@/components/ui/button'

import { FullPageMessage } from './FullPageMessage'

export function SignedOut() {
  const { login } = useAuth()
  return (
    <FullPageMessage
      title="Você saiu"
      description="A sessão foi encerrada no servidor de identidade."
    >
      <Button onClick={() => void login('/')}>Entrar novamente</Button>
    </FullPageMessage>
  )
}
