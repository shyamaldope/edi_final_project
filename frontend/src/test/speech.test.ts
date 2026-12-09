/** Voice input: no duplicated words from repeated / cumulative speech events. */
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { joinFinals, readEvent, useSpeechInput, withBase } from "@/features/intake/useSpeechInput";

type Result = { 0: { transcript: string }; length: 1; isFinal?: boolean };
const res = (transcript: string, isFinal = true): Result => ({ 0: { transcript }, length: 1, isFinal });

describe("speech transcript helpers", () => {
  it("keeps one copy of repeated or cumulative finals", () => {
    expect(joinFinals(["my income", "my income is 2 lakh"])).toBe("my income is 2 lakh");
    expect(joinFinals(["Maharashtra", "Maharashtra"])).toBe("Maharashtra");
    expect(joinFinals(["I am OBC", "and in class 6"])).toBe("I am OBC and in class 6");
    expect(joinFinals(["  ", "होय"])).toBe("होय");
  });

  it("separates interim text from final text", () => {
    expect(readEvent({ results: [res("माझे उत्पन्न", true), res("दोन लाख", false)] })).toEqual({
      final: "माझे उत्पन्न",
      interim: "दोन लाख",
    });
  });

  it("keeps the typed text in front", () => {
    expect(withBase("OBC", "category")).toBe("OBC category");
    expect(withBase("", "हाँ")).toBe("हाँ");
    expect(withBase("typed ", "")).toBe("typed");
  });
});

describe("useSpeechInput", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("rebuilds the answer from the whole event, so repeated events never duplicate", () => {
    const ref: { rec: { onresult: ((e: unknown) => void) | null; lang: string } | null } = { rec: null };
    class MockSpeech {
      lang = "";
      interimResults = false;
      continuous = false;
      onresult = null;
      onerror = null;
      onend = null;
      constructor() {
        ref.rec = this;
      }
      start() {}
      stop() {}
    }
    vi.stubGlobal("SpeechRecognition", MockSpeech);
    const seen: string[] = [];
    const { result } = renderHook(() => useSpeechInput((text) => seen.push(text)));
    act(() => result.current.start("hi", "typed"));
    expect(ref.rec?.lang).toBe("hi-IN");
    act(() => ref.rec?.onresult?.({ results: [res("मेरी आय", false)] }));
    expect(result.current.interim).toBe("मेरी आय");
    expect(seen).toEqual([]); // interim text is never written into the answer
    act(() => ref.rec?.onresult?.({ results: [res("मेरी आय दो लाख")] }));
    act(() => ref.rec?.onresult?.({ results: [res("मेरी आय दो लाख")] })); // duplicate event
    act(() => ref.rec?.onresult?.({ results: [res("मेरी आय"), res("मेरी आय दो लाख")] })); // cumulative
    expect(seen).toEqual(["typed मेरी आय दो लाख"]);
  });
});
