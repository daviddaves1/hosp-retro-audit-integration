import { ChevronsUpDownIcon, HospitalIcon, LogOutIcon } from 'lucide-react'
import { NavLink, Outlet, useLocation } from 'react-router'

import { navFor, ROLE_LABEL } from '@/app/nav'
import { useAuth, usePrincipal } from '@/auth/context'
import type { Principal } from '@/auth/token'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Separator } from '@/components/ui/separator'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarTrigger,
} from '@/components/ui/sidebar'

function initials(name: string): string {
  const parts = name.trim().split(/\s+/)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts.at(-1)?.[0] ?? '') : '')).toUpperCase()
}

function UserMenu({ principal }: { principal: Principal }) {
  const { logout } = useAuth()
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <SidebarMenuButton size="lg" aria-label="Menu do usuário">
          <Avatar>
            <AvatarFallback>{initials(principal.name)}</AvatarFallback>
          </Avatar>
          <div className="grid flex-1 text-left text-sm leading-tight">
            <span className="truncate font-medium">{principal.name}</span>
            <span className="truncate text-xs text-muted-foreground">
              {principal.roles.map((r) => ROLE_LABEL[r]).join(' · ')}
            </span>
          </div>
          <ChevronsUpDownIcon aria-hidden />
        </SidebarMenuButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="start" className="min-w-56">
        <DropdownMenuLabel className="flex flex-col gap-1">
          <span>{principal.username}</span>
          {principal.hospitalCode && (
            <span className="text-xs font-normal text-muted-foreground">
              Hospital {principal.hospitalCode}
            </span>
          )}
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuItem onSelect={() => void logout()}>
            <LogOutIcon aria-hidden />
            Sair
          </DropdownMenuItem>
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function AppShell() {
  const principal = usePrincipal()
  const { pathname } = useLocation()
  const items = navFor(principal)
  const current = items.find((i) => pathname.startsWith(i.path))
  const title =
    current?.label ?? (pathname.startsWith('/auditoria/contas/') ? 'Mesa da conta' : 'HospAudit')

  return (
    <SidebarProvider>
      <Sidebar collapsible="icon">
        <SidebarHeader>
          <SidebarMenu>
            <SidebarMenuItem>
              <SidebarMenuButton size="lg" asChild tooltip="HospAudit">
                <NavLink to="/">
                  {/* quadrado do tamanho do botão recolhido (size-8): o ícone fica centrado e o nome some */}
                  <span className="flex aspect-square size-8 shrink-0 items-center justify-center rounded-lg bg-sidebar-primary text-sidebar-primary-foreground">
                    <HospitalIcon aria-hidden />
                  </span>
                  <span className="font-semibold group-data-[collapsible=icon]:hidden">
                    HospAudit
                  </span>
                </NavLink>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarHeader>
        <SidebarContent>
          <SidebarGroup>
            <SidebarGroupLabel>Navegação</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {items.map((item) => (
                  <SidebarMenuItem key={item.path}>
                    <SidebarMenuButton asChild isActive={item === current} tooltip={item.label}>
                      <NavLink to={item.path}>
                        <item.icon aria-hidden />
                        <span>{item.label}</span>
                      </NavLink>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        </SidebarContent>
        <SidebarFooter>
          <SidebarMenu>
            <SidebarMenuItem>
              <UserMenu principal={principal} />
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>
      {/* min-w-0: sem ele a tabela larga empurra a página em vez de rolar dentro do contêiner */}
      <SidebarInset className="min-w-0">
        <header className="flex h-14 shrink-0 items-center gap-2 border-b px-4">
          <SidebarTrigger aria-label="Mostrar ou esconder o menu" />
          <Separator
            orientation="vertical"
            className="data-vertical:h-4 data-vertical:self-center"
          />
          <h1 className="truncate text-sm font-medium">{title}</h1>
          {principal.hospitalCode && (
            <Badge variant="secondary" className="ml-auto">
              {principal.hospitalCode}
            </Badge>
          )}
        </header>
        <div className="flex flex-1 flex-col gap-4 p-4">
          <Outlet />
        </div>
      </SidebarInset>
    </SidebarProvider>
  )
}
