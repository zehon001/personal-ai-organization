import { useEffect, useRef, useState } from "react";
import { api, type Msg, type EventItem } from "./core-client";

export default function useMessages(conversationId: string) {
  const [data, setData] = useState<Msg[]>(),
    [error, setError] = useState<Error>(),
    [connected, setConnected] = useState(false);
  const sync = useRef<() => void>(() => {});
  useEffect(() => {
    let active = true,
      reading = false,
      again = false,
      sequence = 0;
    let stream: EventSource | undefined;
    const collection = new Map<number, Msg>();
    const changed = new Set<number>();
    const prefix = "conversations/" + conversationId;
    function markPending() {
      for (const [number, m] of collection) {
        if (
          m.content.generation_state === "queued" ||
          m.content.generation_state === "generating"
        )
          changed.add(number);
      }
    }
    async function read() {
      if (reading) {
        again = true;
        return;
      }
      reading = true;
      try {
        do {
          again = false;
          // In-place completions keep their sequence. Fetch the changed records alongside the append cursor.
          for (const number of Array.from(changed)) {
            changed.delete(number);
            try {
              const rows = await api<Msg[]>(
                prefix + "/messages?after=" + (number - 1) + "&limit=1",
              );
              if (!active) return;
              if (rows[0]?.sequence === number) collection.set(number, rows[0]);
            } catch (error) {
              changed.add(number);
              throw error;
            }
          }
          const batch = await api<Msg[]>(
            prefix + "/messages?after=" + sequence + "&limit=500",
          );
          if (!active) return;
          for (const record of batch) {
            collection.set(record.sequence, record);
            sequence = record.sequence;
          }
          if (batch.length === 500) again = true;
        } while ((again || changed.size) && active);
        if (active) {
          setData(
            [...collection.values()].sort((a, b) => a.sequence - b.sequence),
          );
          setError(undefined);
        }
      } catch (reason) {
        if (active) {
          setError(reason as Error);
          if (!(reason instanceof TypeError)) setData(undefined);
        }
      } finally {
        reading = false;
      }
    }
    async function connect() {
      try {
        // Starting the subscription at this watermark covers commits while the first snapshot is loading.
        const latest = await api<EventItem[]>("events?limit=1");
        if (!active) return;
        stream = new EventSource(
          "/api/v1/" + prefix + "/stream?cursor=" + (latest[0]?.cursor ?? 0),
        );
        stream.onopen = () => {
          if (active) {
            setConnected(true);
            markPending();
            void read();
          }
        };
        stream.onerror = () => {
          if (active) {
            setConnected(false);
            void read();
          }
        };
        stream.addEventListener("message.created", read);
        stream.addEventListener("thread.created", (event) => {
          try {
            const sequence = JSON.parse(event.data).payload?.sequence;
            if (Number.isSafeInteger(sequence)) changed.add(sequence);
          } catch {
            /* A subsequent refresh reads persistent thread data. */
          }
          void read();
        });
        stream.addEventListener("message.updated", (event) => {
          try {
            const number = JSON.parse(event.data).payload?.sequence;
            if (Number.isSafeInteger(number) && number > 0) changed.add(number);
            else markPending();
          } catch {
            markPending();
          }
          void read();
        });
        await read();
      } catch (reason) {
        if (active) setError(reason as Error);
      }
    }
    sync.current = () => {
      if (stream) {
        markPending();
        void read();
      } else void connect();
    };
    void connect();
    return () => {
      active = false;
      stream?.close();
    };
  }, [conversationId]);
  return { data, error, connected, refresh: () => sync.current() };
}
