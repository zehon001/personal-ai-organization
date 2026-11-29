import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Msg, type EventItem, type Topic } from "./core-client";

const PAGE = 50;
export default function useMessages(conversationId: string, threadId?: string) {
  const lane =
    threadId === "" ? "" : conversationId + "/" + (threadId ?? "main");
  const [state, setState] = useState<{
    lane: string;
    data?: Msg[];
    topic?: Topic;
    error?: Error;
    connected?: boolean;
    hasEarlier?: boolean;
    loadingEarlier?: boolean;
  }>({ lane: "" });
  const sync = useRef<() => void>(() => {});
  const earlier = useRef<() => Promise<void>>(async () => {});
  const locate = useRef<(id: string) => Promise<Msg | undefined>>(
    async () => undefined,
  );
  useEffect(() => {
    if (!lane) return;
    let active = true,
      reading = false,
      again = false,
      sequence = 0,
      initialized = false;
    let paging: Promise<void> | undefined;
    let hasEarlier = false;
    let topic: Topic | undefined;
    let stream: EventSource | undefined;
    const collection = new Map<number, Msg>();
    const changed = new Set<number>();
    const conversation = "conversations/" + conversationId;
    const thread = threadId ? "threads/" + encodeURIComponent(threadId) : "";
    function update(next: Partial<typeof state>) {
      if (active)
        setState((previous) => ({
          ...(previous.lane === lane ? previous : {}),
          ...next,
          lane,
        }));
    }
    function publish() {
      update({
        data: [...collection.values()].sort((a, b) => a.sequence - b.sequence),
        topic,
        hasEarlier,
        error: undefined,
      });
    }
    function markPending(refreshSummaries = false) {
      for (const [number, message] of collection) {
        if (
          ["queued", "generating"].includes(
            message.content.generation_state ?? "",
          ) ||
          (refreshSummaries && message.root_thread_id)
        )
          changed.add(number);
      }
      return changed.size > 0;
    }
    async function page(params: Record<string, string | number | boolean>) {
      const range = new URLSearchParams(
        Object.entries({ limit: PAGE, ...params }).map(([key, value]) => [
          key,
          String(value),
        ]),
      );
      if (thread) {
        const detail = await api<Topic>(
          thread + "?conversation_id=" + conversationId + "&" + range,
        );
        if (detail.conversation_id !== conversationId)
          throw new Error("此 Thread 不属于当前会话。");
        if (active) topic = detail;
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
          if (!initialized) {
            const batch = await page({ latest: true });
            if (!active) return;
            batch.forEach((message) =>
              collection.set(message.sequence, message),
            );
            sequence = batch.at(-1)?.sequence ?? 0;
            hasEarlier = batch.length === PAGE;
            initialized = true;
            publish();
          } else {
            const batch = await page({ after: sequence });
            if (!active) return;
            for (const message of batch) {
              collection.set(message.sequence, message);
              sequence = Math.max(sequence, message.sequence);
            }
            if (batch.length === PAGE) again = true;
          }
          // Completion updates preserve their sequence; only reload already visible records.
          for (const number of Array.from(changed)) {
            changed.delete(number);
            if (!collection.has(number)) continue;
            try {
              const rows = await page({ after: number - 1, limit: 1 });
              if (!active) return;
              if (rows[0]?.sequence === number) collection.set(number, rows[0]);
            } catch (error) {
              changed.add(number);
              throw error;
            }
          }
        } while (again && active);
        if (active) publish();
      } catch (reason) {
        update({
          error: reason as Error,
          ...(reason instanceof TypeError
            ? {}
            : { data: undefined, topic: undefined }),
        });
      } finally {
        reading = false;
      }
    }
    async function loadEarlier() {
      if (paging) return paging;
      if (!hasEarlier || !collection.size || !active) return;
      const before = Math.min(...collection.keys());
      update({ loadingEarlier: true });
      paging = (async () => {
        try {
          const batch = await page({ before });
          if (!active) return;
          for (const message of batch)
            if (!collection.has(message.sequence))
              collection.set(message.sequence, message);
          hasEarlier = batch.length === PAGE;
          publish();
        } catch (reason) {
          update({ error: reason as Error });
        } finally {
          paging = undefined;
          update({ loadingEarlier: false });
        }
      })();
      return paging;
    }
    earlier.current = loadEarlier;
    locate.current = async (id) => {
      const found = [...collection.values()].find(
        (message) => message.id === id,
      );
      if (found) return found;
      const target = await api<Msg>(
        conversation + "/messages/" + encodeURIComponent(id),
      );
      if (!active || (target.thread_id ?? undefined) !== threadId)
        return target;
      // A deliberate cross-page jump expands the contiguous history; normal entry only loads one page.
      while (
        active &&
        hasEarlier &&
        Math.min(...collection.keys()) > target.sequence
      ) {
        const before = Math.min(...collection.keys());
        await loadEarlier();
        if (Math.min(...collection.keys()) === before) break;
      }
      return target;
    };
    function messageEvent(event: MessageEvent, updated: boolean) {
      try {
        const payload = JSON.parse(event.data).payload ?? {};
        if (threadId && payload.thread_id && payload.thread_id !== threadId)
          return;
        const number =
          !threadId && payload.thread_id
            ? (payload.root_sequence ??
              (event.type === "thread.created" ? payload.sequence : undefined))
            : updated
              ? payload.sequence
              : undefined;
        if (Number.isSafeInteger(number) && collection.has(number))
          changed.add(number);
        else if (updated || payload.thread_id) markPending(!threadId);
        window.dispatchEvent(
          new CustomEvent("pao-chat-activity", { detail: conversationId }),
        );
      } catch {
        markPending(!threadId);
      }
      void read();
    }
    async function connect() {
      try {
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
        stream.addEventListener("message.updated", (event) =>
          messageEvent(event, true),
        );
        stream.addEventListener("thread.created", (event) =>
          messageEvent(event, true),
        );
        for (const kind of [
          "agent.session.created",
          "agent.session.unavailable",
          "agent.session.closed",
          "agent.invocation.unknown_outcome",
          "agent.invocation.completed",
          "agent.invocation.failed",
        ])
          stream.addEventListener(kind, () => {
            markPending();
            void read();
          });
        await read();
      } catch (reason) {
        update({ error: reason as Error });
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
      earlier.current = async () => {};
      locate.current = async () => undefined;
    };
  }, [conversationId, lane, threadId]);
  const current = state.lane === lane ? state : undefined;
  const refresh = useCallback(() => sync.current(), []);
  const loadEarlier = useCallback(() => earlier.current(), []);
  const ensure = useCallback((id: string) => locate.current(id), []);
  return {
    data: current?.data,
    topic: current?.topic,
    error: current?.error,
    connected: current?.connected ?? false,
    hasEarlier: current?.hasEarlier ?? false,
    loadingEarlier: current?.loadingEarlier ?? false,
    refresh,
    loadEarlier,
    ensure,
  };
}
