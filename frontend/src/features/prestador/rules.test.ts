import { consolidated, notifiedGlosa, providerAccount } from '@/test/prestador'

import { csvField, csvText, resultToCsv, resultToJson } from './export'
import { canRespond, fileErrors, formatBytes, glosaTotal, hasResult, MAX_FILE_BYTES } from './rules'

function file(name: string, size: number): File {
  const f = new File(['x'], name)
  Object.defineProperty(f, 'size', { value: size })
  return f
}

describe('regras do portal do hospital', () => {
  it('só responde glosa notificada de conta que espera o hospital', () => {
    const glosa = notifiedGlosa()
    expect(canRespond(providerAccount(), glosa)).toBe(true)
    expect(canRespond(providerAccount({ status: 'CONTESTED' }), glosa)).toBe(true)
    expect(canRespond(providerAccount({ status: 'FINALIZED' }), glosa)).toBe(false)
    expect(canRespond(providerAccount(), notifiedGlosa({ status: 'CONTESTED' }))).toBe(false)
  })

  it('glosa revertida não entra no total glosado', () => {
    const account = providerAccount({
      glosas: [
        notifiedGlosa({ amount: '100.50' }),
        notifiedGlosa({ id: 'g-11', amount: '40.00', status: 'REVERSED' }),
        notifiedGlosa({ id: 'g-12', amount: '9.50', status: 'MAINTAINED' }),
      ],
    })
    expect(glosaTotal(account)).toBe(110)
  })

  it('resultado só nas situações finais', () => {
    expect(hasResult(providerAccount({ status: 'FINALIZED' }))).toBe(true)
    expect(hasResult(providerAccount({ status: 'PAID' }))).toBe(true)
    expect(hasResult(providerAccount({ status: 'CONTESTED' }))).toBe(false)
  })

  it('confere quantidade, tamanho e tipo dos anexos', () => {
    expect(fileErrors([file('laudo.pdf', 2048), file('foto.JPG', 10)])).toEqual([])
    expect(fileErrors([file('vazio.pdf', 0)])).toEqual(['vazio.pdf: arquivo vazio.'])
    expect(fileErrors([file('grande.png', MAX_FILE_BYTES + 1)])).toEqual([
      'grande.png: maior que 10 MB.',
    ])
    expect(fileErrors([file('planilha.xlsx', 10)])).toEqual([
      'planilha.xlsx: envie PDF, PNG ou JPEG.',
    ])
    const six = Array.from({ length: 6 }, (_, i) => file(`d${String(i)}.pdf`, 10))
    expect(fileErrors(six)).toEqual(['No máximo 5 anexos por contestação.'])
  })

  it('formata o tamanho do arquivo', () => {
    expect(formatBytes(500)).toBe('500 B')
    expect(formatBytes(2048)).toBe('2 KB')
    expect(formatBytes(1.5 * 1024 * 1024)).toBe('1,5 MB')
  })
})

describe('exportação do resultado', () => {
  it('CSV com os valores exatos da API, uma linha por item', () => {
    expect(resultToCsv(consolidated())).toBe(
      'item_id,seq,codigo,categoria,valor_cobrado,valor_glosado,valor_aprovado,entra_no_total\r\n' +
        'i-10,1,70000001,OPME,5000.00,4350.00,650.00,true\r\n' +
        'i-11,2,60000002,TAXA,7500.00,0.00,7500.00,true\r\n',
    )
  })

  it('CSV escapa aspas e vírgulas e neutraliza fórmula no código', () => {
    expect(csvField('a,b')).toBe('"a,b"')
    expect(csvField('diz "x"')).toBe('"diz ""x"""')
    expect(csvText('=HYPERLINK("x")')).toBe(`"'=HYPERLINK(""x"")"`)
    expect(csvText('-123')).toBe("'-123")
    expect(csvText('70000001')).toBe('70000001')
  })

  it('JSON é o resultado completo, como veio da API', () => {
    const result = consolidated()
    expect(JSON.parse(resultToJson(result))).toEqual(result)
  })
})
