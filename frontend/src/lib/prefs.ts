// Preferences kept in this browser only (localStorage). Nothing here goes to the server.

export interface Prefs {
  /** Show captions when a call starts. */
  captions: boolean;
}

const KEY = "callback.prefs";
const DEFAULTS: Prefs = { captions: true };

export function loadPrefs(): Prefs {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? { ...DEFAULTS, ...(JSON.parse(raw) as Partial<Prefs>) } : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

export function savePrefs(prefs: Prefs): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(prefs));
  } catch {
    // Private mode or storage full: the setting just won't stick.
  }
}

const SEEN_KEY = "callback.activitySeenAt";

/** When the person last opened the activity list, in epoch seconds. */
export function activitySeenAt(): number {
  try {
    return Number(localStorage.getItem(SEEN_KEY)) || 0;
  } catch {
    return 0;
  }
}

export function markActivitySeen(at: number = Date.now() / 1000): void {
  try {
    localStorage.setItem(SEEN_KEY, String(at));
  } catch {
    // ignore
  }
}
