/**
 * Types + hook for the assistant (SPEC F11). Mirrors backend/app/agent/orchestrator.py.
 * The answer text is written by the backend in the question's language; the UI
 * only shows it with its sources.
 */
import { useMutation } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { EligibilityStatus } from "@/features/results/api";

export interface Citation {
  id: string;
  kind: "result" | "rule" | "gr" | "guide" | "scheme" | "whatif";
  label: string;
  scheme_id: string | null;
  doc_id: string | null;
  page: number | null;
  quote: string | null;
  status?: EligibilityStatus | null;
}

export interface ChatReply {
  answer: string;
  lang: "en" | "mr" | "hi";
  sources: Citation[];
  tool_calls: { tool: string; args: Record<string, unknown>; ok: boolean }[];
  guardrail: string | null;
  disclaimer: string;
}

export function useChat() {
  return useMutation({
    mutationFn: (message: string) =>
      apiFetch<ChatReply>("/api/assistant/chat", { method: "POST", body: JSON.stringify({ message }) }),
  });
}
