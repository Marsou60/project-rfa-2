import { useCallback, useEffect, useState } from 'react'
import { Handshake, Plus, Trash2 } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import {
  NOTE_TYPES,
  createPartner,
  createPartnerNote,
  deletePartnerNote,
  getPartner,
  listPartnerFollowUps,
  listPartners,
  updatePartnerNote,
  uploadPartnerNoteAttachment,
} from '../api/partners'

function euro(value) {
  if (value == null) return null
  return new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(value)
}

function when(value) {
  if (!value) return ''
  const [year, month, day] = String(value).slice(0, 10).split('-')
  if (!day) return value
  return `${day}/${month}/${year}`
}

function detailOf(error, fallback) {
  return error?.response?.data?.detail || error?.message || fallback
}

const emptyDraft = {
  noted_on: new Date().toISOString().slice(0, 10),
  note_type: 'info',
  body: '',
  follow_up_on: '',
  code_unions: '',
}

export default function PartnersPage() {
  const { user } = useAuth()
  const [parties, setParties] = useState([])
  const [selected, setSelected] = useState(null)
  const [fiche, setFiche] = useState(null)
  const [followUps, setFollowUps] = useState([])
  const [draft, setDraft] = useState(emptyDraft)
  const [file, setFile] = useState(null)
  const [editing, setEditing] = useState(null)
  const [adding, setAdding] = useState(false)
  const [newName, setNewName] = useState('')
  const [newKind, setNewKind] = useState('supplier')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const loadList = useCallback(async () => {
    const [catalog, due] = await Promise.all([listPartners(), listPartnerFollowUps()])
    setParties(catalog.parties || [])
    setFollowUps(due.notes || [])
    return catalog.parties || []
  }, [])

  const openParty = useCallback(async (key) => {
    setSelected(key)
    setError('')
    const data = await getPartner(key)
    setFiche(data)
  }, [])

  useEffect(() => {
    let cancel = false
    setLoading(true)
    loadList()
      .then((rows) => {
        if (cancel) return
        if (rows[0]) return openParty(rows[0].key)
        setLoading(false)
      })
      .catch((err) => {
        if (!cancel) setError(detailOf(err, 'Journal indisponible.'))
      })
      .finally(() => {
        if (!cancel) setLoading(false)
      })
    return () => { cancel = true }
  }, [loadList, openParty])

  const refresh = async (key) => {
    await loadList()
    if (key) await openParty(key)
  }

  const saveNote = async () => {
    if (!selected || !draft.body.trim()) return
    setSaving(true)
    setError('')
    try {
      const codes = draft.code_unions.split(/[,;\s]+/).map((item) => item.trim()).filter(Boolean)
      let note
      if (editing) {
        note = await updatePartnerNote(editing, {
          noted_on: draft.noted_on,
          note_type: draft.note_type,
          body: draft.body,
          follow_up_on: draft.follow_up_on || null,
          code_unions: codes,
        })
      } else {
        note = await createPartnerNote(selected, {
          noted_on: draft.noted_on,
          note_type: draft.note_type,
          body: draft.body,
          follow_up_on: draft.follow_up_on || null,
          code_unions: codes,
        })
      }
      if (file) await uploadPartnerNoteAttachment(note.id, file)
      setDraft(emptyDraft)
      setFile(null)
      setEditing(null)
      await refresh(selected)
    } catch (err) {
      setError(detailOf(err, 'Enregistrement impossible.'))
    } finally {
      setSaving(false)
    }
  }

  const startEdit = (note) => {
    setEditing(note.id)
    setFile(null)
    setDraft({
      noted_on: note.noted_on || emptyDraft.noted_on,
      note_type: note.note_type,
      body: note.body,
      follow_up_on: note.follow_up_on || '',
      code_unions: (note.code_unions || []).join(', '),
    })
  }

  const remove = async (note) => {
    if (!window.confirm('Supprimer cette note ?')) return
    setError('')
    try {
      await deletePartnerNote(note.id)
      if (editing === note.id) {
        setEditing(null)
        setDraft(emptyDraft)
      }
      await refresh(selected)
    } catch (err) {
      setError(detailOf(err, 'Suppression impossible.'))
    }
  }

  const markDone = async (note) => {
    setError('')
    try {
      await updatePartnerNote(note.id, { follow_up_done: true })
      await refresh(selected)
    } catch (err) {
      setError(detailOf(err, 'Relance non mise à jour.'))
    }
  }

  const addParty = async () => {
    if (!newName.trim()) return
    setSaving(true)
    setError('')
    try {
      const created = await createPartner({ name: newName.trim(), kind: newKind })
      setNewName('')
      setAdding(false)
      await refresh(created.key)
    } catch (err) {
      setError(detailOf(err, 'Création impossible.'))
    } finally {
      setSaving(false)
    }
  }

  const mine = (note) => Number(note.author_user_id) === Number(user?.id)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-wider text-amber-300/80">Équipe</p>
          <h2 className="text-2xl font-bold text-white flex items-center gap-2">
            <Handshake className="w-6 h-6 text-amber-300" />
            Fournisseurs et partenaires
          </h2>
          <p className="text-sm text-white/60 mt-1">Journal visible seulement par Julien, Mourad, Malik, Martial et Vanessa.</p>
        </div>
        <button type="button" className="glass-btn-secondary text-sm inline-flex items-center gap-1" onClick={() => setAdding((open) => !open)}>
          <Plus className="w-4 h-4" /> Ajouter
        </button>
      </div>

      {error ? <p className="text-sm text-rose-300">{error}</p> : null}
      {loading ? <p className="text-sm text-white/60">Chargement…</p> : null}

      {adding ? (
        <form className="glass-card p-4 flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); addParty() }}>
          <label className="text-sm text-white/80">
            Nom
            <input className="mt-1 block rounded-xl bg-slate-950 border border-white/15 px-3 py-2 text-white" value={newName} onChange={(event) => setNewName(event.target.value)} />
          </label>
          <label className="text-sm text-white/80">
            Type
            <select className="mt-1 block rounded-xl bg-slate-950 border border-white/15 px-3 py-2 text-white" value={newKind} onChange={(event) => setNewKind(event.target.value)}>
              <option value="supplier">Fournisseur</option>
              <option value="partner">Partenaire</option>
            </select>
          </label>
          <button type="submit" disabled={saving} className="rounded-xl bg-amber-400 text-slate-950 font-semibold px-4 py-2 disabled:opacity-40">
            Enregistrer
          </button>
        </form>
      ) : null}

      {followUps.length ? (
        <section className="glass-card p-4">
          <h3 className="text-white font-semibold">Relances à faire · {followUps.length}</h3>
          <ul className="mt-2 space-y-1 text-sm text-white/80">
            {followUps.map((note) => (
              <li key={note.id}>
                <button type="button" className="text-left hover:text-amber-200" onClick={() => openParty(note.party_key)}>
                  {when(note.follow_up_on)} · {note.party_name} · {note.author_name} — {note.body}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
        <div className="space-y-2">
          {parties.map((party) => {
            const active = party.key === selected
            const ca = euro(party.figures?.ca)
            const rfa = euro(party.figures?.rfa)
            return (
              <button
                key={party.key}
                type="button"
                onClick={() => openParty(party.key)}
                className={`w-full text-left glass-card p-3 ${active ? 'ring-2 ring-amber-300/70' : ''}`}
              >
                <div className="flex items-baseline justify-between gap-2">
                  <span className="font-semibold text-white">{party.name}</span>
                  <span className="text-[10px] uppercase tracking-wide text-white/40">{party.kind === 'partner' ? 'Partenaire' : 'Fournisseur'}</span>
                </div>
                <p className="text-xs text-white/60 mt-1">
                  {ca ? `CA ${party.figures.ca_year || ''} ${ca}` : 'Pas de CA'}
                  {rfa ? ` · RFA ${rfa}` : ''}
                  {party.note_count ? ` · ${party.note_count} note${party.note_count > 1 ? 's' : ''}` : ''}
                </p>
              </button>
            )
          })}
        </div>

        {fiche ? (
          <section className="glass-card p-4 space-y-4">
            <div>
              <h3 className="text-xl font-bold text-white">{fiche.name}</h3>
              <p className="text-sm text-white/60">
                {euro(fiche.figures?.ca)
                  ? `CA ${fiche.figures.ca_year || ''} ${euro(fiche.figures.ca)}`
                  : 'Aucun CA enregistré pour ce nom'}
                {euro(fiche.figures?.rfa) ? ` · RFA ${euro(fiche.figures.rfa)}` : ' · RFA non calculée'}
              </p>
            </div>

            <form className="space-y-2" onSubmit={(event) => { event.preventDefault(); saveNote() }}>
              <div className="flex flex-wrap gap-2">
                <input type="date" aria-label="Date" className="rounded-xl bg-slate-950 border border-white/15 px-3 py-2 text-white" value={draft.noted_on} onChange={(event) => setDraft({ ...draft, noted_on: event.target.value })} />
                <select aria-label="Type" className="rounded-xl bg-slate-950 border border-white/15 px-3 py-2 text-white" value={draft.note_type} onChange={(event) => setDraft({ ...draft, note_type: event.target.value })}>
                  {NOTE_TYPES.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </select>
                <input type="date" aria-label="Date de relance" className="rounded-xl bg-slate-950 border border-white/15 px-3 py-2 text-white" value={draft.follow_up_on} onChange={(event) => setDraft({ ...draft, follow_up_on: event.target.value })} />
              </div>
              <textarea
                aria-label="Note"
                className="w-full min-h-[96px] rounded-xl bg-slate-950 border border-white/15 px-3 py-2 text-white"
                placeholder="Ce qui s'est dit, même en vrac."
                value={draft.body}
                onChange={(event) => setDraft({ ...draft, body: event.target.value })}
              />
              <input
                aria-label="Codes Union liés"
                className="w-full rounded-xl bg-slate-950 border border-white/15 px-3 py-2 text-white"
                placeholder="Adhérents liés, ex. M0024, FX01"
                value={draft.code_unions}
                onChange={(event) => setDraft({ ...draft, code_unions: event.target.value })}
              />
              <div className="flex flex-wrap items-center gap-2">
                <input aria-label="Pièce jointe" type="file" accept="image/*,.pdf,application/pdf" onChange={(event) => setFile(event.target.files?.[0] || null)} className="text-sm text-white/70" />
                <button type="submit" disabled={saving || !draft.body.trim()} className="rounded-xl bg-emerald-600 text-white font-semibold px-4 py-2 disabled:opacity-40">
                  {saving ? 'Enregistrement…' : editing ? 'Mettre à jour' : 'Enregistrer la note'}
                </button>
                {editing ? (
                  <button type="button" className="text-sm text-white/70 underline" onClick={() => { setEditing(null); setDraft(emptyDraft); setFile(null) }}>
                    Annuler
                  </button>
                ) : null}
              </div>
            </form>

            <ul className="space-y-3">
              {(fiche.notes || []).map((note) => (
                <li key={note.id} className="rounded-xl bg-black/20 px-3 py-3 text-sm text-white/90">
                  <div className="flex items-baseline justify-between gap-3">
                    <p className="font-semibold text-white">
                      {note.author_name}
                      <span className="font-normal text-white/50"> · {note.note_type_label} · {when(note.noted_on)}</span>
                    </p>
                    {mine(note) ? (
                      <span className="flex gap-2 shrink-0">
                        <button type="button" className="text-amber-200" onClick={() => startEdit(note)}>Modifier</button>
                        <button type="button" className="text-rose-300" onClick={() => remove(note)} aria-label="Supprimer la note">
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </span>
                    ) : null}
                  </div>
                  <p className="whitespace-pre-wrap mt-2 leading-6">{note.body}</p>
                  {note.code_unions?.length ? <p className="mt-2 text-xs text-white/50">Adhérents : {note.code_unions.join(', ')}</p> : null}
                  {note.attachment_url ? (
                    <a className="mt-2 inline-block text-amber-200 underline" href={note.attachment_url} target="_blank" rel="noreferrer">
                      {note.attachment_name || 'Pièce jointe'}
                    </a>
                  ) : null}
                  {note.follow_up_on ? (
                    <p className="mt-2 text-xs">
                      Relance {when(note.follow_up_on)}
                      {note.follow_up_done ? ' · traitée' : note.follow_up_due ? ' · à faire' : ''}
                      {mine(note) && !note.follow_up_done ? (
                        <button type="button" className="ml-2 text-amber-200 underline" onClick={() => markDone(note)}>Marquer traitée</button>
                      ) : null}
                    </p>
                  ) : null}
                </li>
              ))}
              {!fiche.notes?.length ? <li className="text-sm text-white/50">Aucune note pour l'instant.</li> : null}
            </ul>
          </section>
        ) : null}
      </div>
    </div>
  )
}
