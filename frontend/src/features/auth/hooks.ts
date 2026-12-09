/**
 * Auth hooks built on TanStack Query.
 * The current user is cached under the ["session"] key; null means "logged out".
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import * as api from "@/api/client";

export const SESSION_KEY = ["session"] as const;

/** On first load, try to restore the session from the refresh cookie. */
export function useSession() {
  return useQuery({
    queryKey: SESSION_KEY,
    queryFn: api.refreshSession,
    staleTime: Infinity,
    retry: false,
  });
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ email, password }: { email: string; password: string }) =>
      api.login(email, password),
    onSuccess: (user) => queryClient.setQueryData(SESSION_KEY, user),
  });
}

export function useRegister() {
  return useMutation({
    mutationFn: (body: {
      email: string;
      password: string;
      full_name: string;
      preferred_language: string;
      account_type?: "student" | "citizen";
    }) =>
      api.apiFetch<api.User>("/api/auth/register", {
        method: "POST",
        body: JSON.stringify(body),
      }),
  });
}

export function useRegisterInstitute() {
  return useMutation({
    mutationFn: (body: {
      email: string;
      password: string;
      full_name: string;
      preferred_language: string;
      institute_name: string;
      institute_code: string;
      district: string;
      address: string;
      contact_phone: string;
      registration_number?: string | null;
    }) =>
      api.apiFetch<{ user: api.User; institution_id: number; institution_status: string }>(
        "/api/auth/register-institute",
        { method: "POST", body: JSON.stringify(body) },
      ),
  });
}

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: api.logout,
    onSettled: () => {
      api.setAccessToken(null);
      queryClient.setQueryData(SESSION_KEY, null);
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== SESSION_KEY[0] });
    },
  });
}

/** "Delete my account" (SPEC §9): the API deletes everything, then we act as logged out. */
export function useDeleteAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.apiFetch<undefined>("/api/me", { method: "DELETE" }),
    onSuccess: () => {
      api.setAccessToken(null);
      queryClient.setQueryData(SESSION_KEY, null);
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== SESSION_KEY[0] });
    },
  });
}
