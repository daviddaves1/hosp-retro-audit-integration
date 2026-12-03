import '@testing-library/jest-dom/vitest'

// jsdom não implementa matchMedia (usado pelo menu lateral para detectar tela pequena).
Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: (query: string): MediaQueryList =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }) as Partial<MediaQueryList> as MediaQueryList,
})

// O Select do Radix usa captura de ponteiro e rolagem, que o jsdom não implementa.
Element.prototype.hasPointerCapture = () => false
Element.prototype.releasePointerCapture = () => undefined
Element.prototype.scrollIntoView = () => undefined

// Checkbox e Switch do Radix medem o próprio tamanho com ResizeObserver.
globalThis.ResizeObserver = class {
  observe() {
    return undefined
  }
  unobserve() {
    return undefined
  }
  disconnect() {
    return undefined
  }
}
