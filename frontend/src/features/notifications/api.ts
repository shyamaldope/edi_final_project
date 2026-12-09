/**
 * Email preferences + DigiLocker import hooks for the student (SPEC F15, F18).
 * Mirrors backend/app/api/notifications.py and backend/app/api/digilocker.py.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";

export const NOTIFICATION_KINDS = ["report", "reminders", "deadlines", "scheme_updates", "institute"] as const;
export type NotificationKind = (typeof NOTIFICATION_KINDS)[number];

export interface Prefs {
  kinds: NotificationKind[];
  consent: boolean; // the "notifications" consent from the consent screen
  available: NotificationKind[];
  email?: string;
  delivery_mode?: string;
  smtp_configured?: boolean;
}

export interface SentEmail {
  kind: NotificationKind;
  subject: string;
  status: string;
  channel: string;
  recipient?: string | null;
  error?: string | null;
  created_at: string;
}

export function usePrefs() {
  return useQuery({ queryKey: ["notifications", "prefs"], queryFn: () => apiFetch<Prefs>("/api/notifications/prefs") });
}

export function useSavePrefs() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (kinds: NotificationKind[]) =>
      apiFetch<Prefs>("/api/notifications/prefs", { method: "PUT", body: JSON.stringify({ kinds }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  });
}

export function useHistory() {
  return useQuery({ queryKey: ["notifications", "history"], queryFn: () => apiFetch<SentEmail[]>("/api/notifications") });
}

export function useEmailReport() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<{ result: string }>("/api/notifications/report", { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications", "history"] }),
  });
}

export function useUpdateNotificationEmail() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (email: string) =>
      apiFetch<Prefs>("/api/notifications/email", {
        method: "PATCH",
        body: JSON.stringify({ email }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  });
}

// ---------------------------------------------------------------- DigiLocker

export interface DigiLockerStatus {
  mode: string;
  enabled: boolean;
  mock: boolean;
}

export function useDigiLockerStatus() {
  return useQuery({
    queryKey: ["digilocker", "status"],
    queryFn: () => apiFetch<DigiLockerStatus>("/api/digilocker/status"),
  });
}

/** Ask the API for the consent URL, then leave the app for the (mock) DigiLocker page. */
export function useStartDigiLocker() {
  return useMutation({
    mutationFn: () => apiFetch<{ authorize_url: string }>("/api/digilocker/start", { method: "POST" }),
    onSuccess: (data) => window.location.assign(data.authorize_url),
  });
}
