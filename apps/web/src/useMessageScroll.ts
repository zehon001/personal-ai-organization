import {
  useCallback,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import type { Msg } from "./core-client";

type ScrollState = { follow: boolean; loaded: boolean };
export default function useMessageScroll(
  viewport: RefObject<HTMLDivElement | null>,
  messages: Msg[] | undefined,
  position: RefObject<ScrollState>,
  lane: string,
  enabled: boolean,
  loadEarlier: () => Promise<void>,
  hasEarlier: boolean,
) {
  const anchor = useRef<{ id: string; offset: number } | undefined>(undefined);
  const previous = useRef({ lane: "", tail: "" });
  const [away, setAway] = useState(false);
  const [hasNew, setHasNew] = useState(false);
  const capture = useCallback(() => {
    const box = viewport.current;
    if (!box?.clientHeight) return;
    const top = box.getBoundingClientRect().top;
    const visible = [...box.querySelectorAll<HTMLElement>(".message[id]")].find(
      (item) => item.getBoundingClientRect().bottom > top + 1,
    );
    anchor.current = visible
      ? { id: visible.id, offset: visible.getBoundingClientRect().top - top }
      : undefined;
  }, [viewport]);
  const keepPosition = useCallback(() => {
    const box = viewport.current;
    if (!enabled || !box?.clientHeight) return;
    if (position.current.follow) {
      box.scrollTop = box.scrollHeight;
      setAway(false);
      setHasNew(false);
    } else if (anchor.current) {
      const item = document.getElementById(anchor.current.id);
      if (item && box.contains(item))
        box.scrollTop +=
          item.getBoundingClientRect().top -
          box.getBoundingClientRect().top -
          anchor.current.offset;
    }
    capture();
  }, [capture, enabled, position, viewport]);
  useLayoutEffect(() => {
    const tail = messages?.at(-1);
    const signature = tail
      ? `${tail.id}:${tail.content.text}:${tail.content.generation_state}`
      : "";
    if (previous.current.lane !== lane) {
      anchor.current = undefined;
      previous.current = { lane, tail: signature };
    } else if (previous.current.tail !== signature && !position.current.follow)
      setHasNew(true);
    previous.current.tail = signature;
    keepPosition();
  }, [messages, keepPosition, lane, position]);
  useLayoutEffect(() => {
    const box = viewport.current;
    if (!box || !enabled) return;
    const content = box.querySelector(".message-flow");
    if (!content) return;
    const observer = new ResizeObserver(keepPosition);
    observer.observe(content);
    return () => observer.disconnect();
  }, [enabled, keepPosition, lane, messages, viewport]);
  const onScroll = useCallback(() => {
    const box = viewport.current;
    if (!box?.clientHeight) return;
    position.current.follow =
      box.scrollHeight - box.clientHeight - box.scrollTop < 70;
    position.current.loaded = true;
    setAway(!position.current.follow);
    if (position.current.follow) setHasNew(false);
    capture();
    if (enabled && box.scrollTop < 80 && hasEarlier) void loadEarlier();
  }, [capture, enabled, hasEarlier, loadEarlier, position, viewport]);
  const bottom = useCallback(() => {
    position.current.follow = true;
    keepPosition();
  }, [keepPosition, position]);
  return { onScroll, away, hasNew, bottom, capture };
}
