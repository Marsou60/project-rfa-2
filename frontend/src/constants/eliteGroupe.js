/** Contrat Groupe Élite : isolé des affectations et des fusions. */
export const ELITE_CONTRACT_NAME = 'Contrat Groupe Élite 2026 (Groupement)'

export function isEliteContract(contract) {
  const folded = (contract?.name || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toUpperCase()
  return folded === 'CONTRAT GROUPE ELITE 2026 (GROUPEMENT)'
    || folded.startsWith('CONTRAT GROUPE ELITE')
}
