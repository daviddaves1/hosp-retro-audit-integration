/**
 * Lista de medidores (nome, barra, valor): uma cor só, a barra é proporcional ao maior valor
 * e o número fica sempre escrito ao lado, então a cor nunca é a única forma de ler o dado.
 */
export function MeterList({
  rows,
  label,
}: {
  rows: { key: string; name: string; value: number; display: string }[]
  label: string
}) {
  const max = Math.max(0, ...rows.map((r) => r.value))
  return (
    <ul className="flex flex-col gap-2" aria-label={label}>
      {rows.map((row) => {
        const pct = max > 0 ? (row.value / max) * 100 : 0
        return (
          <li
            key={row.key}
            className="grid grid-cols-[minmax(6rem,12rem)_1fr_auto] items-center gap-3 text-sm"
            title={`${row.name}: ${row.display}`}
          >
            <span className="truncate">{row.name}</span>
            <span className="h-2 rounded-full bg-muted" aria-hidden>
              {pct > 0 && (
                <span
                  className="block h-2 rounded-full bg-primary"
                  style={{ width: `${String(Math.max(pct, 2))}%` }}
                />
              )}
            </span>
            <span className="text-right tabular-nums">{row.display}</span>
          </li>
        )
      })}
    </ul>
  )
}
