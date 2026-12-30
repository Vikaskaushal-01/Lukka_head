const KEY = "devnex:desktop-notifications";

export function desktopEnabled(): boolean {
  return "Notification" in window && Notification.permission === "granted" && localStorage.getItem(KEY) === "on";
}

/** Returns whether notifications are on afterwards; the browser may refuse. */
export async function setDesktopEnabled(on: boolean): Promise<boolean> {
  if (on && "Notification" in window) await Notification.requestPermission();
  localStorage.setItem(KEY, on ? "on" : "off");
  return desktopEnabled();
}

export function notifyDesktop(title: string, body: string, open: () => void): void {
  if (!document.hidden || !desktopEnabled()) return;
  try {
    const n = new Notification(title, { body, tag: title }); // same tag replaces, so no pile-up
    n.onclick = () => {
      window.focus();
      open();
      n.close();
    };
  } catch {
    // Android browsers only allow these from a service worker.
  }
}
