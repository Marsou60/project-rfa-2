import { useEffect, useState } from 'react'
import { searchPartnerNotes } from '../api/partners'

function when(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value).slice(0, 10)
  return date.toLocaleDateString('fr-FR', { day: '2-digit', month: 'short', year: 'numeric' })
}

/** Notes fournisseurs qui citent cet adhérent. Rien si le compte n'a pas accès. */
export default function PartnerNotesOnAdherent({ codeUnion, dark = false }) {
  const [notes, setNotes] = useState(null)

  useEffect(() => {
    let cancel = false
    setNotes(null)
    searchPartnerNotes({ code_union: codeUnion })
      .then((data) => {
        if (!cancel) setNotes(data.notes || [])
      })
      .catch(() => {
        if (!cancel) setNotes([])
      })
    return () => { cancel = true }
  }, [codeUnion])

  if (!notes?.length) return null

  const title = dark ? 'text-white font-bold' : 'text-gray-900 font-bold'
  const muted = dark ? 'text-white/50' : 'text-gray-500'
  const body = dark ? 'text-white/85' : 'text-gray-800'

  return (
    <div className={`rounded-xl px-3 py-3 ${dark ? 'bg-black/20' : 'bg-amber-50'}`}>
      <p className={title}>Notes fournisseurs</p>
      <ul className="mt-2 space-y-3">
        {notes.map((note) => (
          <li key={note.id} className="text-sm">
            <p className={`font-semibold ${title}`}>
              {note.party_name}
              <span className={`font-normal ${muted}`}> · {note.note_type_label} · {when(note.noted_on)} · {note.author_name}</span>
            </p>
            <p className={`whitespace-pre-wrap mt-1 leading-6 ${body}`}>{note.body}</p>
          </li>
        ))}
      </ul>
    </div>
  )
}
