/** Une fois par lancement. Changer d'écran ne recharge pas ce module. */
let claimed = false;

export function claimOpeningAdLaunch(): boolean {
  if (claimed) return false;
  claimed = true;
  return true;
}

export function resetOpeningAdLaunchForTests(): void {
  claimed = false;
}
