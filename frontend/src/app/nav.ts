import {
  AlarmClockIcon,
  BellIcon,
  Building2Icon,
  ChartColumnIcon,
  FileTextIcon,
  InboxIcon,
  RotateCcwIcon,
  ScaleIcon,
  ShieldCheckIcon,
  type LucideIcon,
} from 'lucide-react'

import { hasAnyRole, type Principal, type Role } from '@/auth/token'

export interface NavItem {
  path: string
  label: string
  icon: LucideIcon
  /** Papéis que veem o item; a API confere de novo em cada chamada. */
  roles: readonly Role[]
  /** Item do ROADMAP que entrega a tela. */
  planned: string
}

/** Telas por perfil (tabela "Quem usa e o que cada perfil vê"). OPERADORA não tem tela. */
export const NAV: readonly NavItem[] = [
  {
    path: '/auditoria/fila',
    label: 'Fila de contas',
    icon: InboxIcon,
    roles: ['AUDITOR'],
    planned: 'S1-FE-04',
  },
  {
    path: '/auditoria/alertas',
    label: 'Alertas de prazo',
    icon: AlarmClockIcon,
    roles: ['AUDITOR'],
    planned: 'S1-FE-04',
  },
  {
    path: '/regras',
    label: 'Regras',
    icon: ScaleIcon,
    roles: ['AUDITOR', 'GESTOR'],
    planned: 'S2-FE-02',
  },
  {
    path: '/gestao/indicadores',
    label: 'Indicadores',
    icon: ChartColumnIcon,
    roles: ['GESTOR'],
    planned: 'S2-FE-02',
  },
  {
    path: '/gestao/prestadores',
    label: 'Prestadores',
    icon: Building2Icon,
    roles: ['GESTOR'],
    planned: 'S2-FE-02',
  },
  {
    path: '/gestao/trilha',
    label: 'Trilha de auditoria',
    icon: ShieldCheckIcon,
    roles: ['GESTOR'],
    planned: 'S2-FE-02',
  },
  {
    path: '/gestao/trabalhos',
    label: 'Trabalhos com falha',
    icon: RotateCcwIcon,
    roles: ['GESTOR'],
    planned: 'S2-FE-02',
  },
  {
    path: '/prestador/contas',
    label: 'Contas',
    icon: FileTextIcon,
    roles: ['HOSPITAL'],
    planned: 'S2-FE-03',
  },
  {
    path: '/prestador/notificacoes',
    label: 'Notificações',
    icon: BellIcon,
    roles: ['HOSPITAL'],
    planned: 'S2-FE-03',
  },
]

export function navFor(principal: Principal): NavItem[] {
  return NAV.filter((item) => hasAnyRole(principal, item.roles))
}

/** Primeira tela do usuário; null quando o perfil não tem tela (ex.: só OPERADORA). */
export function homeFor(principal: Principal): string | null {
  return navFor(principal)[0]?.path ?? null
}

export const ROLE_LABEL: Record<Role, string> = {
  AUDITOR: 'Auditor',
  GESTOR: 'Gestor',
  HOSPITAL: 'Faturista',
  OPERADORA: 'Operadora',
}
