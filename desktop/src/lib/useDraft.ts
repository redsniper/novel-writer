import { useEffect, useState } from "react";

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

/**
 * Local editable copy with explicit dirtiness. Incoming session snapshots do
 * not overwrite what the user is typing; after save the caller marks it clean
 * and the fresh server copy replaces the draft.
 */
export function useDraft<T>(source: T) {
  const [draft, setDraft] = useState<T>(() => clone(source));
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (!dirty) setDraft(clone(source));
  }, [source, dirty]);

  function update(next: T | ((current: T) => T)) {
    setDirty(true);
    setDraft((current) =>
      typeof next === "function" ? (next as (value: T) => T)(current) : next,
    );
  }

  function markClean() {
    setDirty(false);
  }

  function reset() {
    setDraft(clone(source));
    setDirty(false);
  }

  return { draft, update, dirty, markClean, reset };
}
