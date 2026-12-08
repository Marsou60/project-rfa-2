import { useEffect, useState } from 'react'
import { getEliteOverview } from '../api/client'

const euro = (value) => new Intl.NumberFormat('fr-FR', {
  style: 'currency',
  currency: 'EUR',
  maximumFractionDigits: value % 1 === 0 ? 0 : 2,
}).format(value || 0)

const pct = (rate) => new Intl.NumberFormat('fr-FR', {
  style: 'percent',
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
}).format(rate || 0)

function seuil(min) {
  if (min >= 1_000_000) {
    return `${new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 1 }).format(min / 1_000_000)} M€`
  }
  return `${new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 }).format(min / 1000)} k€`
}

export default function EliteGroupePage() {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    getEliteOverview()
      .then((payload) => {
        if (!cancelled) setData(payload)
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.detail || 'Impossible de charger le contrat')
      })
    return () => {
      cancelled = true
    }
  }, [])

  if (error) {
    return <div className="glass-card p-6 text-red-300">{error}</div>
  }
  if (!data) {
    return <div className="text-glass-secondary">Chargement du Contrat Groupe Élite…</div>
  }

  const byPlatform = data.tripartites.reduce((groups, rule) => {
    groups[rule.platform] = groups[rule.platform] || []
    groups[rule.platform].push(rule)
    return groups
  }, {})

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-4">
        <div className="w-12 h-12 bg-gradient-to-br from-amber-500 to-orange-600 rounded-xl flex items-center justify-center">
          <span className="text-white font-black">É</span>
        </div>
        <div>
          <h1 className="text-3xl font-bold text-white">{data.name}</h1>
          <p className="text-sm text-glass-secondary mt-1 max-w-3xl">{data.description}</p>
        </div>
      </div>

      <section className="glass-card p-6">
        <h2 className="text-xl font-semibold text-white">Aucun groupe rattaché</h2>
        <p className="mt-2 text-glass-secondary">
          {data.groupes_message}. Aucun magasin, aucune tête de groupe, aucune affectation
          {data.assignment_count ? ` (${data.assignment_count} affectation)` : ''}.
          Les contrats individuels en cours ne sont pas remplacés.
        </p>
        {!data.schema_ready && (
          <p className="mt-3 text-sm text-amber-200/90">
            Les tables ne sont pas encore créées sur la base. Le barème affiché est celui du contrat ;
            il apparaîtra dans la liste des contrats adhérents après le script SQL, toujours sans affectation.
          </p>
        )}
        {data.schema_ready && data.persisted && (
          <p className="mt-3 text-sm text-emerald-200/90">
            Contrat enregistré (n° {data.persisted_contract_id}), visible dans Contrats adhérents, sans affectation.
          </p>
        )}
        {data.groupes.length > 0 && (
          <ul className="mt-4 space-y-2">
            {data.groupes.map((group) => (
              <li key={group.id} className="text-white">
                {group.name} — {group.year} — {group.members.length} magasin(s)
                {group.activated ? '' : ' — remplacement individuel non activé'}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        <div className="glass-card p-4">
          <div className="text-xs uppercase tracking-wide text-glass-muted">Période</div>
          <div className="mt-1 text-white">01/01/2026 – 31/12/2026</div>
        </div>
        <div className="glass-card p-4">
          <div className="text-xs uppercase tracking-wide text-glass-muted">Seuil d'accès</div>
          <div className="mt-1 text-white">{euro(data.access_threshold)} HT</div>
        </div>
        <div className="glass-card p-4">
          <div className="text-xs uppercase tracking-wide text-glass-muted">Règlement</div>
          <div className="mt-1 text-white">Avoir à la tête de groupe, au plus tard le 30/07/2027</div>
        </div>
      </section>

      <section className="glass-card p-6">
        <h2 className="text-lg font-semibold text-white">Six plateformes, aucun CA branché</h2>
        <p className="mt-1 text-sm text-glass-secondary">
          DASIR et OTTOGO sont prévus pour ce contrat seulement. Les contrats existants
          continuent de calculer ACR, Alliance, DCA et Exadis comme avant.
        </p>
        <div className="mt-4 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {data.platforms.map((platform) => (
            <div key={platform.code} className="rounded-lg border border-white/10 p-3">
              <div className="font-semibold text-white">{platform.code}</div>
              <div className="text-xs text-glass-muted mt-1">CA non branché</div>
            </div>
          ))}
        </div>
      </section>

      <section className="glass-card overflow-hidden">
        <div className="p-6 pb-2">
          <h2 className="text-lg font-semibold text-white">Barème groupe</h2>
          <p className="text-sm text-glass-secondary mt-1">
            Taux unique appliqué à 100 % du CA consolidé, dès le premier euro.
          </p>
        </div>
        <table className="glass-table">
          <thead>
            <tr>
              <th className="text-left">Palier</th>
              <th className="text-right">Taux</th>
              <th className="text-right">Dès le seuil</th>
            </tr>
          </thead>
          <tbody>
            {data.tiers.map((tier) => (
              <tr key={tier.min}>
                <td>{seuil(tier.min)}{tier.min >= 2_000_000 ? ' et au-delà' : ''}</td>
                <td className="text-right">{pct(tier.rate)}</td>
                <td className="text-right">{euro(tier.amount_at_threshold)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        {data.simulations.map((item) => (
          <article key={item.consolidated_ca} className="glass-card p-5">
            <div className="text-xs uppercase tracking-wide text-glass-muted">Simulation · {item.label}</div>
            <div className="mt-2 text-white">CA {euro(item.consolidated_ca)}</div>
            <div className="text-sm text-glass-secondary">Palier {seuil(item.selected_min)} → {pct(item.rate)}</div>
            <div className="mt-3 text-2xl font-semibold text-white">{euro(item.group_amount)}</div>
            <div className="text-xs text-glass-muted mt-1">Hors tripartites</div>
          </article>
        ))}
      </section>

      <section className="glass-card p-6">
        <h2 className="text-lg font-semibold text-white">Exemple LUK sur Exadis</h2>
        <p className="mt-2 text-glass-secondary">
          22 000 € + 17 000 € + 14 000 € = {euro(data.luk_exadis_example.ca)} consolidés.
          Palier 50 k€ → {pct(data.luk_exadis_example.rate)}, soit {euro(data.luk_exadis_example.value)} au lieu de 0 € magasin par magasin.
        </p>
        <p className="mt-2 text-sm text-glass-secondary">
          Les tripartites sont cumulables avec le taux groupe. Sous 500 k€ de CA consolidé,
          le contrat ne s'ouvre pas : chaque magasin reste sur son contrat individuel,
          tripartites Élite comprises.
        </p>
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-white">Tripartites</h2>
        {Object.entries(byPlatform).map(([platform, rules]) => (
          <details key={platform} className="glass-card p-4">
            <summary className="cursor-pointer text-white font-medium">
              {platform} — {rules.length} marque{rules.length > 1 ? 's' : ''}
            </summary>
            <table className="glass-table mt-3">
              <thead>
                <tr>
                  <th className="text-left">Marque</th>
                  <th className="text-left">Famille</th>
                  <th className="text-left">Niveau</th>
                  <th className="text-right">≥ 30 k€</th>
                  <th className="text-right">≥ 50 k€</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((rule) => (
                  <tr key={rule.key}>
                    <td>{rule.brand}</td>
                    <td>{rule.family}</td>
                    <td>{rule.level.charAt(0) + rule.level.slice(1).toLowerCase()}</td>
                    <td className="text-right">{pct(rule.rate_30k)}</td>
                    <td className="text-right">{pct(rule.rate_50k)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        ))}
        <p className="text-sm text-glass-secondary">
          ACR hors marques Catalogue citées par le contrat : SKF Distribution, PURFLUX,
          COOPERS FIAAM, GATES, INA, BOSCH Filtration. La note du PDF est illustrative.
        </p>
      </section>
    </div>
  )
}
