import { useEffect, useState } from "react";

const KEY = "aeromro.engineer";

/** Remembers the selected engineer (a per-viewer convenience; failures are non-fatal). */
export function useEngineerId(): [string, (id: string) => void] {
  const [id, setId] = useState<string>(() => {
    try {
      return localStorage.getItem(KEY) ?? "ENG-001";
    } catch {
      return "ENG-001";
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(KEY, id);
    } catch {
      /* storage unavailable */
    }
  }, [id]);
  return [id, setId];
}
