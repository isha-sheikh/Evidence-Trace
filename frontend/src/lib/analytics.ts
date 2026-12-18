import { api, getStoredToken } from "./api";

export function trackEvent(
  eventName: string,
  route?: string,
  metadata: Record<string, unknown> = {}
): void {
  if (eventName === "page_view" && !getStoredToken()) {
    return;
  }
  api
    .post("/telemetry", {
      category: "analytics",
      event_name: eventName,
      route: route || window.location.pathname,
      metadata,
    })
    .catch(() => {
      // Telemetry failures must never disrupt forensic workflows
    });
}

export function trackError(
  eventName: string,
  route?: string,
  metadata: Record<string, unknown> = {}
): void {
  api
    .post("/telemetry", {
      category: "error",
      event_name: eventName,
      route: route || window.location.pathname,
      metadata,
    })
    .catch(() => {
      // swallow
    });
}
