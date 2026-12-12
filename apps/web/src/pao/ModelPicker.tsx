import { Check, ChevronLeft, ChevronRight, RotateCcw, Zap } from "lucide-react";
import {
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
} from "react";
import type { Agent, Selection } from "./api";
import { effortLabel, orderedEfforts } from "./effort";

type Props = {
  agent: Agent;
  choice: Selection;
  update: (choice: Selection) => void;
  close: () => void;
};

export function modelName(id: string) {
  return id.split("/").at(-1) || id;
}

export function ModelPicker({ agent, choice, update, close }: Props) {
  const [listing, setListing] = useState(false);
  const entry = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const model = agent.models.find((m) => m.id === choice.model);
  const levels = orderedEfforts(model?.efforts ?? []);
  const recommended = model?.efforts[0];
  const index = levels.indexOf(choice.effort);
  const current = effortLabel(choice.effort) || "宿主默认";
  const canChoose = agent.models.length > 1 || !model;

  useLayoutEffect(() => {
    if (!listing) return;
    const selected =
      list.current?.querySelector<HTMLButtonElement>(
        'button[aria-pressed="true"]',
      ) ?? list.current?.querySelector("button");
    selected?.focus({ preventScroll: true });
    selected?.scrollIntoView({ block: "nearest" });
  }, [listing]);

  function back() {
    setListing(false);
    requestAnimationFrame(() => entry.current?.focus({ preventScroll: true }));
  }
  function navigate(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Escape" || e.key === "ArrowLeft") {
      e.preventDefault();
      e.stopPropagation();
      back();
      return;
    }
    const items = Array.from(list.current?.querySelectorAll("button") ?? []);
    const i = items.indexOf(e.target as HTMLButtonElement);
    const next: Record<string, number> = {
      Home: 0,
      End: items.length - 1,
      ArrowUp: Math.max(0, i - 1),
      ArrowDown: Math.min(items.length - 1, i + 1),
    };
    if (items[next[e.key]]) {
      e.preventDefault();
      items[next[e.key]].focus();
    }
  }
  if (listing) {
    const counts = new Map<string, number>();
    for (const { id } of agent.models)
      counts.set(modelName(id), (counts.get(modelName(id)) ?? 0) + 1);
    return (
      <div className="model-list" onKeyDown={navigate}>
        <button
          className="models-back"
          aria-label="返回思考强度"
          onClick={back}
        >
          <ChevronLeft />
          选择模型
        </button>
        <div
          className="model-options"
          ref={list}
          role="group"
          aria-label="可选模型"
        >
          {agent.models.map((m) => {
            const name = modelName(m.id);
            return (
              <button
                key={m.id}
                title={m.id}
                aria-pressed={choice.model === m.id}
                onClick={() => {
                  if (m.id !== choice.model || (m.efforts.length && index < 0))
                    update({
                      ...choice,
                      model: m.id,
                      effort: m.efforts[0] ?? "",
                    });
                  close();
                }}
              >
                <span>
                  {name}
                  {(counts.get(name) ?? 0) > 1 && (
                    <small>{m.id.slice(0, -name.length - 1)}</small>
                  )}
                </span>
                {choice.model === m.id && (
                  <Check aria-hidden="true" strokeWidth={2.2} />
                )}
              </button>
            );
          })}
        </div>
      </div>
    );
  }
  const caption = <span>{modelName(choice.model)}</span>;
  return (
    <div className="effort-panel">
      {recommended && (
        <div className="effort-head">
          <Zap size={14} fill="currentColor" aria-hidden="true" />
          <strong key={choice.effort}>{current}</strong>
          <button
            aria-label="恢复默认思考强度"
            title={"恢复默认思考强度 · " + effortLabel(recommended)}
            disabled={choice.effort === recommended}
            onClick={() => update({ ...choice, effort: recommended })}
          >
            <RotateCcw size={14} />
          </button>
        </div>
      )}
      {canChoose ? (
        <button
          ref={entry}
          className="model-entry"
          title={choice.model}
          aria-label="选择模型"
          onClick={() => setListing(true)}
        >
          {caption}
          <ChevronRight size={13} />
        </button>
      ) : (
        <div className="model-entry" title={choice.model}>
          {caption}
        </div>
      )}
      {levels.length > 1 && (
        <div
          className="effort-slider"
          style={
            {
              "--progress": Math.max(index, 0) / (levels.length - 1),
            } as CSSProperties
          }
        >
          <div className="effort-track" aria-hidden="true">
            <div className="effort-fill" />
            {levels.slice(1, -1).map((key, i) => (
              <i
                key={key}
                style={{ left: ((i + 1) * 100) / (levels.length - 1) + "%" }}
              />
            ))}
            <div className="effort-thumb" />
          </div>
          <input
            aria-label="思考强度"
            aria-valuetext={current}
            type="range"
            min={0}
            max={levels.length - 1}
            step={1}
            value={Math.max(index, 0)}
            onChange={(e) =>
              update({ ...choice, effort: levels[e.target.valueAsNumber] })
            }
          />
        </div>
      )}
    </div>
  );
}
