import { useEffect, useState } from 'react'
import { ArrowDown, ArrowUp, Eye, Loader2, Megaphone, Trash2, Upload } from 'lucide-react'
import {
  createOpeningAd,
  deleteOpeningAd,
  getImageUrl,
  getOpeningAdStats,
  listOpeningAds,
  moveOpeningAd,
  updateOpeningAd,
  uploadOpeningImage,
} from '../api/client'
import OpeningAd from '../components/OpeningAd'

const AUDIENCES = [
  { value: 'union', label: 'Équipe Union uniquement' },
  { value: 'adherents', label: 'Adhérents uniquement' },
  { value: 'all', label: 'Tous' },
]

const emptyForm = {
  title: '',
  body: '',
  benefits: ['', '', '', ''],
  image_url: '',
  cta_label: '',
  cta_url: '',
  countdown_seconds: 5,
  audience: 'adherents',
  is_active: false,
  position: '',
}

function roleLabel(role) {
  if (role === 'ADMIN' || role === 'COMMERCIAL') return 'Équipe Union'
  if (role === 'ADHERENT') return 'Adhérent'
  return role || '—'
}

function toPayload(form) {
  return {
    title: form.title.trim(),
    body: form.body.trim(),
    benefits: form.benefits.map((item) => item.trim()).filter(Boolean),
    image_url: form.image_url.trim() || null,
    cta_label: form.cta_label.trim() || null,
    cta_url: form.cta_url.trim() || null,
    countdown_seconds: Number(form.countdown_seconds) || 5,
    audience: form.audience,
    is_active: !!form.is_active,
    position: form.position === '' || form.position == null ? null : Number(form.position),
  }
}

export default function OpeningAdPage() {
  const [form, setForm] = useState(emptyForm)
  const [editingId, setEditingId] = useState(null)
  const [items, setItems] = useState([])
  const [schemaReady, setSchemaReady] = useState(true)
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')
  const [preview, setPreview] = useState(false)

  async function load(selectId) {
    const data = await listOpeningAds()
    setSchemaReady(data.schema_ready !== false)
    const next = data.items || []
    setItems(next)
    const chosen = next.find((item) => item.id === (selectId ?? editingId)) || next[0]
    if (chosen) fill(chosen)
    else {
      setEditingId(null)
      setForm(emptyForm)
      setStats(null)
    }
  }

  function fill(item) {
    const benefits = [...(item.benefits || [])]
    while (benefits.length < 4) benefits.push('')
    setEditingId(item.id)
    setForm({
      title: item.title || '',
      body: item.body || '',
      benefits: benefits.slice(0, 4),
      image_url: item.image_url || '',
      cta_label: item.cta_label || '',
      cta_url: item.cta_url || '',
      countdown_seconds: item.countdown_seconds || 5,
      audience: item.audience || 'adherents',
      is_active: !!item.is_active,
      position: item.position ?? '',
    })
    getOpeningAdStats(item.id).then(setStats).catch(() => setStats(null))
  }

  useEffect(() => {
    load(null).catch((err) => {
      setError(err.response?.data?.detail || 'Impossible de charger la pub')
    }).finally(() => setLoading(false))
    // chargement initial
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function updateBenefit(index, value) {
    const benefits = [...form.benefits]
    benefits[index] = value
    setForm({ ...form, benefits })
  }

  async function onUpload(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setUploading(true)
    setError('')
    try {
      const result = await uploadOpeningImage(file)
      setForm((current) => ({ ...current, image_url: result.url }))
    } catch (err) {
      setError(err.response?.data?.detail || 'Envoi de l’image impossible')
    } finally {
      setUploading(false)
    }
  }

  async function onSubmit(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      const payload = toPayload(form)
      const saved = editingId
        ? await updateOpeningAd(editingId, payload)
        : await createOpeningAd(payload)
      await load(saved.id)
    } catch (err) {
      setError(err.response?.data?.detail || 'Enregistrement impossible')
    } finally {
      setSaving(false)
    }
  }

  async function onMove(item, direction) {
    setError('')
    try {
      const data = await moveOpeningAd(item.id, direction)
      const next = data.items || []
      setItems(next)
      const moved = next.find((entry) => entry.id === editingId)
      if (moved) setForm((current) => ({ ...current, position: moved.position ?? '' }))
    } catch (err) {
      setError(err.response?.data?.detail || 'Changement d’ordre impossible')
    }
  }

  async function onDelete() {
    if (!editingId) return
    if (!window.confirm('Supprimer cette pub et ses statistiques ?')) return
    setError('')
    try {
      await deleteOpeningAd(editingId)
      setEditingId(null)
      setForm(emptyForm)
      setStats(null)
      await load(null)
    } catch (err) {
      setError(err.response?.data?.detail || 'Suppression impossible')
    }
  }

  const audienceHint = {
    union: 'Administrateurs et commerciaux la voient à l’ouverture.',
    adherents: 'Les comptes adhérents la voient à l’ouverture.',
    all: 'Adhérents, administrateurs et commerciaux la voient à l’ouverture.',
  }[form.audience]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-black text-white flex items-center gap-2">
            <Megaphone className="w-6 h-6 text-orange-400" />
            Pub d'ouverture
          </h1>
          <p className="text-white/70 mt-1 max-w-2xl">
            Interstitiel plein écran à chaque ouverture de l'application.
            La navigation entre les écrans ne la réaffiche pas.
            Plusieurs pubs actives forment un carrousel, dans l'ordre ci-dessous.
            Une pub inactive n'est vue par personne.
          </p>
        </div>
        <button
          type="button"
          onClick={() => { setEditingId(null); setForm(emptyForm); setStats(null) }}
          className="glass-btn-primary"
        >
          Nouvelle pub
        </button>
      </div>

      {schemaReady === false && (
        <div className="rounded-2xl border border-amber-300/40 bg-amber-400/15 px-4 py-3 text-amber-50">
          Les tables ne sont pas encore créées. Lancez le script
          {' '}
          <span className="font-mono text-sm">backend/sql/2026-12-08_encart_ouverture</span>
          {' '}
          dans Supabase. En attendant, aucune pub ne s’affiche.
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-red-400/40 bg-red-500/15 px-4 py-3 text-red-100">{error}</div>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
        <form onSubmit={onSubmit} className="glass-card p-5 space-y-4">
          {loading ? (
            <div className="flex items-center gap-2 text-white/70"><Loader2 className="w-4 h-4 animate-spin" /> Chargement…</div>
          ) : (
            <>
              {items.length > 0 && (
                <ol className="space-y-2" aria-label="Ordre du carrousel">
                  {items.map((item, index) => (
                    <li
                      key={item.id}
                      className={`flex items-center gap-2 rounded-2xl px-3 py-2 ${editingId === item.id ? 'bg-orange-500/25 ring-1 ring-orange-400' : 'bg-white/10'}`}
                    >
                      <span className="w-6 shrink-0 text-center text-sm font-black text-orange-300">{index + 1}</span>
                      <button
                        type="button"
                        onClick={() => fill(item)}
                        className="min-w-0 flex-1 truncate text-left text-sm text-white"
                      >
                        <span className={item.is_active ? 'font-bold text-emerald-300' : 'text-white/50'}>
                          {item.is_active ? 'Active · ' : 'Inactive · '}
                        </span>
                        {item.title}
                      </button>
                      <button
                        type="button"
                        onClick={() => onMove(item, 'up')}
                        disabled={index === 0}
                        aria-label={`Monter ${item.title}`}
                        className="flex h-8 w-8 items-center justify-center rounded-full bg-white/10 text-white disabled:opacity-30"
                      >
                        <ArrowUp className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => onMove(item, 'down')}
                        disabled={index === items.length - 1}
                        aria-label={`Descendre ${item.title}`}
                        className="flex h-8 w-8 items-center justify-center rounded-full bg-white/10 text-white disabled:opacity-30"
                      >
                        <ArrowDown className="h-4 w-4" />
                      </button>
                    </li>
                  ))}
                </ol>
              )}

              <label className="block text-sm text-white/80">
                Titre
                <input
                  className="glass-input mt-1 w-full px-3 py-2 rounded-xl"
                  value={form.title}
                  onChange={(event) => setForm({ ...form, title: event.target.value })}
                  maxLength={160}
                  required
                  placeholder="À quoi sert Union pour un partenaire"
                />
              </label>

              <label className="block text-sm text-white/80">
                Texte
                <textarea
                  className="glass-input mt-1 w-full px-3 py-2 rounded-xl min-h-24"
                  value={form.body}
                  onChange={(event) => setForm({ ...form, body: event.target.value })}
                  maxLength={4000}
                  placeholder="Texte court sous le visuel. **gras** possible."
                />
              </label>

              <div>
                <p className="text-sm text-white/80 mb-2">Bénéfices (4 maximum)</p>
                <div className="space-y-2">
                  {form.benefits.map((item, index) => (
                    <input
                      key={index}
                      className="glass-input w-full px-3 py-2 rounded-xl"
                      value={item}
                      maxLength={180}
                      placeholder={`Bénéfice ${index + 1}`}
                      onChange={(event) => updateBenefit(index, event.target.value)}
                    />
                  ))}
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block text-sm text-white/80">
                  Cible
                  <select
                    className="glass-input mt-1 w-full px-3 py-2 rounded-xl"
                    value={form.audience}
                    onChange={(event) => setForm({ ...form, audience: event.target.value })}
                  >
                    {AUDIENCES.map((option) => (
                      <option key={option.value} value={option.value}>{option.label}</option>
                    ))}
                  </select>
                </label>
                <label className="block text-sm text-white/80">
                  Compte à rebours (secondes)
                  <input
                    type="number"
                    min={1}
                    max={60}
                    className="glass-input mt-1 w-full px-3 py-2 rounded-xl"
                    value={form.countdown_seconds}
                    onChange={(event) => setForm({ ...form, countdown_seconds: event.target.value })}
                  />
                </label>
              </div>
              <p className="text-xs text-white/60">
                {audienceHint}
                {' '}
                « Passer dans {form.countdown_seconds || 5} s » devient ensuite la croix.
                Chaque personne de la cible la voit à chaque lancement.
              </p>

              <label className="block text-sm text-white/80">
                Image (URL)
                <input
                  className="glass-input mt-1 w-full px-3 py-2 rounded-xl"
                  value={form.image_url}
                  onChange={(event) => setForm({ ...form, image_url: event.target.value })}
                  placeholder="https://… ou envoi ci-dessous"
                />
              </label>
              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex items-center gap-2 rounded-xl bg-white/10 px-3 py-2 text-sm text-white cursor-pointer">
                  {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
                  Envoyer une affiche
                  <input type="file" accept="image/*" className="hidden" onChange={onUpload} disabled={uploading || schemaReady === false} />
                </label>
                {form.image_url && (
                  <img src={getImageUrl(form.image_url)} alt="" className="h-16 w-10 rounded-md object-cover ring-1 ring-white/20" />
                )}
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block text-sm text-white/80">
                  Bouton
                  <input
                    className="glass-input mt-1 w-full px-3 py-2 rounded-xl"
                    value={form.cta_label}
                    onChange={(event) => setForm({ ...form, cta_label: event.target.value })}
                    maxLength={80}
                    placeholder="Découvrir Union"
                  />
                </label>
                <label className="block text-sm text-white/80">
                  Lien du bouton
                  <input
                    className="glass-input mt-1 w-full px-3 py-2 rounded-xl"
                    value={form.cta_url}
                    onChange={(event) => setForm({ ...form, cta_url: event.target.value })}
                    placeholder="https://"
                  />
                </label>
              </div>

              <label className="block text-sm text-white/80">
                Ordre dans le carrousel
                <input
                  type="number"
                  min={0}
                  max={9999}
                  className="glass-input mt-1 w-full px-3 py-2 rounded-xl"
                  value={form.position}
                  onChange={(event) => setForm({ ...form, position: event.target.value })}
                  placeholder="Vide : à la fin"
                />
                <span className="mt-1 block text-xs text-white/55">
                  Le plus petit nombre passe en premier. À égalité, la plus ancienne d'abord. Les flèches de la liste réordonnent aussi.
                </span>
              </label>

              <label className="flex items-start gap-3 rounded-2xl border border-white/15 bg-black/20 px-4 py-3">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={form.is_active}
                  onChange={(event) => setForm({ ...form, is_active: event.target.checked })}
                />
                <span>
                  <span className="block font-semibold text-white">
                    {form.is_active ? 'Active' : 'Inactive'}
                  </span>
                  <span className="block text-sm text-white/65">
                    {form.is_active
                      ? 'Elle s’affiche à chaque ouverture de l’application pour les personnes de la cible, avec les autres pubs actives (carrousel).'
                      : 'Personne ne la voit.'}
                  </span>
                </span>
              </label>

              <div className="flex flex-wrap gap-2">
                <button type="submit" className="glass-btn-primary" disabled={saving || schemaReady === false}>
                  {saving ? 'Enregistrement…' : 'Enregistrer'}
                </button>
                <button
                  type="button"
                  onClick={() => setPreview(true)}
                  className="inline-flex items-center gap-2 rounded-xl border border-white/20 px-4 py-2 text-white"
                >
                  <Eye className="w-4 h-4" /> Aperçu
                </button>
                {editingId && (
                  <button type="button" onClick={onDelete} className="inline-flex items-center gap-2 rounded-xl px-4 py-2 text-red-200">
                    <Trash2 className="w-4 h-4" /> Supprimer
                  </button>
                )}
              </div>
            </>
          )}
        </form>

        <section className="glass-card p-5">
          <h2 className="text-lg font-bold text-white mb-1">Vues</h2>
          <p className="text-sm text-white/60 mb-4">Qui a vu la pub (affichée à l’écran), qui l’a fermée, et qui a cliqué le bouton.</p>
          {!editingId || !stats ? (
            <p className="text-white/60">Enregistrez la pub pour suivre les vues.</p>
          ) : (
            <>
              <div className="mb-4 flex gap-4 text-white">
                <div><span className="text-2xl font-black">{stats.views}</span><div className="text-xs text-white/60">vues</div></div>
                <div><span className="text-2xl font-black">{stats.cta_clicks}</span><div className="text-xs text-white/60">clics bouton</div></div>
              </div>
              {stats.rows?.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm text-left text-white/90">
                    <thead className="text-white/50">
                      <tr>
                        <th className="py-2 pr-3 font-medium">Personne</th>
                        <th className="py-2 pr-3 font-medium">Rôle</th>
                        <th className="py-2 pr-3 font-medium">Quand</th>
                        <th className="py-2 pr-3 font-medium">Fermée</th>
                        <th className="py-2 font-medium">Clic</th>
                      </tr>
                    </thead>
                    <tbody>
                      {stats.rows.map((row) => (
                        <tr key={row.id} className="border-t border-white/10">
                          <td className="py-2 pr-3">
                            <div className="font-semibold">{row.display_name || row.username}</div>
                            <div className="text-xs text-white/50">{row.username} · {row.channel}</div>
                          </td>
                          <td className="py-2 pr-3">{roleLabel(row.role)}</td>
                          <td className="py-2 pr-3">{row.viewed_on}</td>
                          <td className="py-2 pr-3">{row.dismissed ? 'Oui' : 'Non'}</td>
                          <td className="py-2">{row.cta_clicked ? 'Oui' : 'Non'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-white/60">Aucune vue pour le moment.</p>
              )}
            </>
          )}
        </section>
      </div>

      {preview && (
        <OpeningAd
          ad={toPayload(form)}
          preview
          onDismiss={async () => setPreview(false)}
          onCta={async () => {}}
        />
      )}
    </div>
  )
}
