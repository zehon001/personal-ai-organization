import { useEffect, useRef, useState } from "react";
import { api, type Msg, type EventItem, type Topic } from "./core-client";

export default function useMessages(conversationId: string, threadId?: string) {
  const lane =
    threadId === "" ? "" : conversationId + "/" + (threadId ?? "main");
  const [state, setState] = useState<{
    lane: string;
    data?: Msg[];
    topic?: Topic;
    error?: Error;
    connected?: boolean;
  }>({ lane: "" });
  const sync = useRef<() => void>(() => {});
  useEffect(() => {
    if (!lane) return;
    let active = true,
      reading = false,
      again = false,
      sequence = 0;
    let topic: Topic | undefined;
    let stream: EventSource | undefined;
    const collection = new Map<number, Msg>();
    const changed = new Set<number>();
    const conversation = "conversations/" + conversationId;
    const thread = threadId ? "threads/" + encodeURIComponent(threadId) : "";
    function update(next: Partial<typeof state>) {
      setState((previous) => ({
        ...(previous.lane === lane ? previous : {}),
        ...next,
        lane,
      }));
    }
    function markPending(refreshSummaries = false) {
      for (const [number, m] of collection) {
        if (
          m.content.generation_state === "queued" ||
          m.content.generation_state === "generating" ||
          (refreshSummaries && m.root_thread_id)
        )
          changed.add(number);
      }
      return changed.size > 0;
    }
    async function page(after: number, limit: number) {
      const range = "after=" + after + "&limit=" + limit;
      if (thread) {
        const detail = await api<Topic>(
          thread + "?conversation_id=" + conversationId + "&" + range,
        );
        if (detail.conversation_id !== conversationId)
          throw new Error("此 Thread 不属于当前会话。");
        topic = detail;
        return detail.messages;
      }
      return api<Msg[]>(conversation + "/messages?scope=main&" + range);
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
              const rows = await page(number - 1, 1);
              if (!active) return;
              if (rows[0]?.sequence === number) collection.set(number, rows[0]);
            } catch (error) {
              changed.add(number);
              throw error;
            }
          }
          const batch = await page(sequence, 500);
          if (!active) return;
          for (const record of batch) {
            collection.set(record.sequence, record);
            sequence = record.sequence;
          }
          if (batch.length === 500) again = true;
        } while ((again || changed.size) && active);
        if (active) {
          update({
            data: [...collection.values()].sort(
              (a, b) => a.sequence - b.sequence,
            ),
            topic,
            error: undefined,
          });
        }
      } catch (reason) {
        if (active) {
          update({
            error: reason as Error,
            ...(reason instanceof TypeError
              ? {}
              : { data: undefined, topic: undefined }),
          });
        }
      } finally {
        reading = false;
      }
    }
    function messageEvent(event: MessageEvent, updated: boolean) {
      try {
        const payload = JSON.parse(event.data).payload ?? {};
        if (threadId && payload.thread_id && payload.thread_id !== threadId)
          return;
        const number =
          !threadId && payload.thread_id
            ? payload.root_sequence
            : updated
              ? payload.sequence
              : undefined;
        if (Number.isSafeInteger(number) && number > 0) changed.add(number);
        else if (updated || payload.thread_id) markPending(!threadId);
      } catch {
        markPending(!threadId);
      }
      void read();
    }
    async function connect() {
      try {
        // Starting the subscription at this watermark covers commits while the first snapshot is loading.
        const latest = await api<EventItem[]>("events?limit=1");
        if (!active) return;
        const path = thread
          ? thread + "/stream?conversation_id=" + conversationId + "&"
          : conversation + "/stream?";
        stream = new EventSource(
          "/api/v1/" + path + "cursor=" + (latest[0]?.cursor ?? 0),
        );
        stream.onopen = () => {
          if (active) {
            update({ connected: true });
            markPending(!threadId);
            void read();
          }
        };
        stream.onerror = () => {
          if (active) {
            update({ connected: false });
            void read();
          }
        };
        stream.addEventListener("message.created", (event) =>
          messageEvent(event, false),
        );
        stream.addEventListener("thread.created", (event) => {
          try {
            const sequence = JSON.parse(event.data).payload?.sequence;
            if (Number.isSafeInteger(sequence)) changed.add(sequence);
          } catch {
            /* A subsequent refresh reads persistent thread data. */
          }
          void read();
        });
        stream.addEventListener("message.updated", (event) =>
          messageEvent(event, true),
        );
        if (thread)
          for (const kind of [
            "agent.session.created",
            "agent.session.unavailable",
            "agent.session.closed",
            "agent.invocation.unknown_outcome",
            "agent.invocation.completed",
            "agent.invocation.failed",
          ])
            stream.addEventListener(kind, read);
        await read();
      } catch (reason) {
        if (active) update({ error: reason as Error });
      }
    }
    sync.current = () => {
      if (stream) {
        markPending(!threadId);
        void read();
      } else void connect();
    };
    void connect();
    const statusPoll = window.setInterval(() => {
      if (!document.hidden && (markPending() || thread)) void read();
    }, 5000);
    return () => {
      active = false;
      stream?.close();
      window.clearInterval(statusPoll);
      sync.current = () => {};
    };
  }, [conversationId, lane, threadId]);
  const current = state.lane === lane ? state : undefined;
  return {
    data: current?.data,
    topic: current?.topic,
    error: current?.error,
    connected: current?.connected ?? false,
    refresh: () => sync.current(),
  };
}
