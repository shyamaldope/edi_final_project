import "@testing-library/jest-dom/vitest";
import "@/i18n";

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

import { changeLanguage } from "@/i18n";

function memoryStorage(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear() {
      store.clear();
    },
    getItem(key: string) {
      return store.get(key) ?? null;
    },
    key(index: number) {
      return Array.from(store.keys())[index] ?? null;
    },
    removeItem(key: string) {
      store.delete(key);
    },
    setItem(key: string, value: string) {
      store.set(key, String(value));
    },
  };
}

if (typeof window.localStorage?.clear !== "function") {
  Object.defineProperty(window, "localStorage", { value: memoryStorage(), configurable: true });
}
if (typeof window.sessionStorage?.clear !== "function") {
  Object.defineProperty(window, "sessionStorage", { value: memoryStorage(), configurable: true });
}

afterEach(() => {
  cleanup();
  changeLanguage("en"); // every test starts in English
});
