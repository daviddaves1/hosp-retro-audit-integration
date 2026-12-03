import { render, screen } from '@testing-library/react'

import { DeadlineBadge } from './DeadlineBadge'
import { EvidenceView } from './EvidenceView'

const text = (el: HTMLElement) => el.textContent.replace(/\u00a0/g, ' ')

describe('EvidenceView', () => {
  it('mostra rótulos em português, valores em reais e chaves novas sem perder nada', () => {
    render(
      <EvidenceView
        evidence={{
          reference_price: '650.00',
          price_ratio: 7.69,
          clinical_phase: 'POST_OP',
          chave_nova: 'x',
          top_items: [{ code: '70000001', total: '5000.00' }],
        }}
      />,
    )
    expect(screen.getByText('Preço de referência')).toBeInTheDocument()
    expect(text(screen.getByText(/650,00/))).toBe('R$ 650,00')
    expect(screen.getByText('Pós-operatória')).toBeInTheDocument()
    expect(screen.getByText('chave nova')).toBeInTheDocument()
    expect(screen.getByRole('table')).toHaveTextContent('70000001')
  })

  it('evidência vazia', () => {
    render(<EvidenceView evidence={{}} />)
    expect(screen.getByText('Sem evidência adicional.')).toBeInTheDocument()
  })
})

describe('DeadlineBadge', () => {
  const today = new Date(2026, 11, 3)
  it.each([
    ['2026-12-01', 'Vencido há 2 dias'],
    ['2026-12-03', 'Vence hoje'],
    ['2026-12-04', 'Vence em 1 dia'],
  ])('%s → %s', (deadline, label) => {
    render(<DeadlineBadge deadline={deadline} today={today} />)
    expect(screen.getByText(label)).toBeInTheDocument()
  })

  it('prazo distante sem destaque e conta sem prazo', () => {
    const { container } = render(<DeadlineBadge deadline="2026-12-20" today={today} />)
    expect(container).toHaveTextContent('20/12/2026')
    expect(container.querySelector('[data-slot="badge"]')).toBeNull()
    render(<DeadlineBadge deadline={null} />)
    expect(screen.getByText('Sem prazo')).toBeInTheDocument()
  })
})
