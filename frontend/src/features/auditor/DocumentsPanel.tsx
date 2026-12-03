import { DownloadIcon, PaperclipIcon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import type { AccountDetail, DocumentInfo } from '@/api/types'
import { errorMessage } from '@/api/errors'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Spinner } from '@/components/ui/spinner'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDateTime } from '@/lib/format'
import { formatBytes } from '@/lib/money'

import { downloadDocument } from './api'
import { asDocuments } from './rules'

export function DocumentsPanel({ account }: { account: AccountDetail }) {
  const [downloading, setDownloading] = useState<string | null>(null)
  const documents = asDocuments(account.documents)

  if (documents.length === 0) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyTitle>Nenhum documento de suporte</EmptyTitle>
          <EmptyDescription>
            O hospital envia relatório cirúrgico, prescrição e outros documentos junto com a conta
            ou na contestação.
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }

  const download = async (doc: DocumentInfo) => {
    setDownloading(doc.id)
    try {
      await downloadDocument(account.id, doc.id, doc.filename)
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setDownloading(null)
    }
  }

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Arquivo</TableHead>
          <TableHead>Tamanho</TableHead>
          <TableHead>Enviado em</TableHead>
          <TableHead>
            <span className="sr-only">Baixar</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {documents.map((doc) => (
          <TableRow key={doc.id}>
            <TableCell>
              <span className="flex items-center gap-2">
                <PaperclipIcon aria-hidden />
                {doc.filename}
              </span>
            </TableCell>
            <TableCell>{formatBytes(doc.size_bytes)}</TableCell>
            <TableCell>{formatDateTime(doc.created_at)}</TableCell>
            <TableCell className="text-right">
              <Button
                size="sm"
                variant="outline"
                disabled={downloading === doc.id}
                onClick={() => void download(doc)}
                aria-label={`Baixar ${doc.filename}`}
              >
                {downloading === doc.id ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <DownloadIcon data-icon="inline-start" />
                )}
                Baixar
              </Button>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
