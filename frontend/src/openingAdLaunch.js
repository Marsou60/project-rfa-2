/** Une fois par chargement de la page. La navigation interne ne recharge pas ce module. */
let claimed = false

export function claimOpeningAdLaunch() {
  if (claimed) return false
  claimed = true
  return true
}

export function resetOpeningAdLaunchForTests() {
  claimed = false
}
