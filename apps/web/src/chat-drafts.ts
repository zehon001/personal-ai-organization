import { readSaved, saveLocal } from "./draft-storage";
import type { ComposerReference } from "./core-client";

export const chatDraftKey = (conversation: string, thread?: string) =>
  `pao-chat-draft:${conversation}:${thread ?? "main"}`;
export function referenceToComposer(
  conversation: string,
  thread: string | undefined,
  reference: ComposerReference,
) {
  const key = chatDraftKey(conversation, thread);
  const current =
    readSaved<{
      text?: string;
      images?: unknown[];
      documents?: unknown[];
      references?: ComposerReference[];
    }>(key) ?? {};
  if (current.references?.some((item) => item.id === reference.id)) return;
  if (
    (current.images?.length ?? 0) +
      (current.documents?.length ?? 0) +
      (current.references?.length ?? 0) >=
    10
  )
    throw new Error("每条消息最多 10 个附件，请先在输入框移除部分文件。");
  const saved = saveLocal(key, {
    ...current,
    editId: crypto.randomUUID(),
    references: [...(current.references ?? []), reference],
  });
  window.dispatchEvent(
    new CustomEvent("pao-compose-reference", { detail: { key, reference } }),
  );
  if (!saved)
    throw new Error("已加入本页草稿，但浏览器无法持久保存；请勿刷新。");
}
