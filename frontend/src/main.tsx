import './index.css'

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { createQueryClient } from '@/api/query'
import { App } from '@/app/App'
import { createUserManager } from '@/auth/oidc'
import { config } from '@/config'

const root = document.getElementById('root')
if (!root) throw new Error('elemento #root não encontrado')

createRoot(root).render(
  <StrictMode>
    <App manager={createUserManager(config)} queryClient={createQueryClient()} />
  </StrictMode>,
)
