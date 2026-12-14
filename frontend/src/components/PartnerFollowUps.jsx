import { useEffect, useState } from 'react'
import { listPartnerFollowUps } from '../api/partners'

function when(value) {
  if (!value) return ''
  const [year, month, day] = String(value).slice(0, 10).split('-')
  if (!year || !month || !day) return value
  return `${day}/${month}/${year}`
}

/** Relances fournisseurs échues, dans l'onglet Alertes. Invisible hors de la liste autorisée. */
export default function PartnerFollowUps({ onOpen }) {
  const [notes, setNotes] = useState(null)

  useEffect(() => {
    let cancel = false
    listPartnerFollowUps()
      .then((data) => {
        if (!cancel) setNotes(data.notes || [])
      })
      .catch(() => {
        if (!cancel) setNotes([])
      })
    return () => { cancel = true }
  }, [])

  if (!notes?.length) return null

  return (
    <section className="ud-panel mb-4">
      <div className="flex items-center justify-between gap-3 mb-2">
        <h3>Relances fournisseurs <span className="ud-acount o">{notes.length}</span></h3>
        {onOpen ? (
          <button type="button" className="ud-refresh" onClick={onOpen}>
            Ouvrir le journal
          </button>
        ) : null}
      </div>
      <ul className="space-y-2">
        {notes.slice(0, 8).map((note) => (
          <li key={note.id}>
            <button type="button" className="w-full text-left" onClick={onOpen}>
              <span className="font-semibold">{note.party_name}</span>
              <span className="text-sm opacity-70"> · {note.note_type_label} · {when(note.follow_up_on)} · {note.author_name}</span>
              <span className="block text-sm mt-0.5">{note.body}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
