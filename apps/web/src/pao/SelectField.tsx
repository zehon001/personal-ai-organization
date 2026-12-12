import { Check, ChevronDown } from "lucide-react";
import {
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";

type Option = { value: string; label: string; disabled?: boolean };

type Props = {
  label: string;
  value: string;
  options: Option[];
  onChange: (value: string) => void;
  hint?: string;
  hideLabel?: boolean;
  disabled?: boolean;
};

export function SelectField({
  label,
  value,
  options,
  onChange,
  hint,
  hideLabel,
  disabled,
}: Props) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLUListElement>(null);
  const search = useRef({ text: "", time: 0 });
  // Highlighting an item must not change the field until the user commits.
  const [active, setActive] = useState(-1);
  const open = active >= 0;
  const selected = options.findIndex((option) => option.value === value);
  const enabled = options
    .map((_, index) => index)
    .filter((index) => !options[index].disabled);
  const initial = enabled.includes(selected) ? selected : enabled[0];
  const text = options[selected]?.label ?? (value || "请选择");

  useLayoutEffect(() => {
    const button = trigger.current;
    const list = menu.current;
    if (!open || !button || !list) return;

    // Keep the list in its modal's focus scope but out of the scrolling fieldset.
    list.showPopover?.();
    const container = button.closest(".st-body");
    const position = () => {
      const box = button.getBoundingClientRect();
      const frame = container?.getBoundingClientRect();
      if (frame && (box.bottom <= frame.top || box.top >= frame.bottom)) {
        setActive(-1);
        return;
      }
      const gap = 6,
        edge = 10;
      const below = window.innerHeight - box.bottom - gap - edge;
      const above = box.top - gap - edge;
      list.style.width = box.width + "px";
      list.style.left = box.left + "px";
      const flip =
        Math.min(list.scrollHeight + 2, 288) > below && above > below;
      list.style.maxHeight =
        Math.min(288, Math.max(0, flip ? above : below)) + "px";
      list.style.top =
        (flip ? box.top - gap - list.offsetHeight : box.bottom + gap) + "px";
    };
    position();

    const dismiss = (event: PointerEvent) => {
      const path = event.composedPath();
      if (!path.includes(button) && !path.includes(list)) setActive(-1);
    };
    document.addEventListener("pointerdown", dismiss, true);
    container?.addEventListener("scroll", position);
    window.addEventListener("resize", position);
    return () => {
      document.removeEventListener("pointerdown", dismiss, true);
      container?.removeEventListener("scroll", position);
      window.removeEventListener("resize", position);
    };
  }, [open]);

  useLayoutEffect(() => {
    const list = menu.current;
    const row = list?.children[active] as HTMLElement | undefined;
    if (!row || !list) return;
    if (row.offsetTop < list.scrollTop) list.scrollTop = row.offsetTop;
    if (row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight)
      list.scrollTop = row.offsetTop + row.offsetHeight - list.clientHeight;
  }, [active]);

  function choose(index: number) {
    const option = options[index];
    if (!option || option.disabled) return;
    setActive(-1);
    if (option.value !== value) onChange(option.value);
  }

  function keyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.nativeEvent.isComposing) return;
    const { key } = event;
    if (key === "Tab") {
      setActive(-1);
      return;
    }
    if (key === "Escape") {
      if (!open) return;
      event.stopPropagation();
      setActive(-1);
    } else if (key === "Enter" || key === " ") {
      if (open) choose(active);
      else setActive(initial);
    } else if (key === "Home" || key === "End") {
      setActive(enabled[key === "Home" ? 0 : enabled.length - 1]);
    } else if (key === "ArrowDown" || key === "ArrowUp") {
      const next = enabled.indexOf(active) + (key === "ArrowDown" ? 1 : -1);
      setActive(open ? (enabled[next] ?? active) : initial);
    } else if (
      key.length === 1 &&
      !event.metaKey &&
      !event.altKey &&
      !event.ctrlKey
    ) {
      const now = event.timeStamp;
      const prefix = now - search.current.time < 650 ? search.current.text : "";
      search.current = { text: prefix + key.toLowerCase(), time: now };
      const match = enabled.find((i) =>
        options[i].label.toLowerCase().startsWith(search.current.text),
      );
      if (match !== undefined) setActive(match);
    } else return;
    event.preventDefault();
  }

  return (
    <div className="st-field">
      {!hideLabel && <label htmlFor={id}>{label}</label>}
      <button
        type="button"
        role="combobox"
        ref={trigger}
        className="st-select"
        id={id}
        aria-label={label}
        aria-describedby={hint ? id + "-hint" : undefined}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={open ? id + "-options" : undefined}
        aria-activedescendant={open ? id + "-" + active : undefined}
        disabled={disabled || !enabled.length}
        onBlur={() => setActive(-1)}
        onKeyDown={keyDown}
        onClick={(event) => {
          event.currentTarget.focus({ preventScroll: true });
          setActive(open ? -1 : initial);
        }}
      >
        <span title={text}>{text}</span>
        <ChevronDown size={16} aria-hidden="true" />
      </button>
      {hint && <small id={id + "-hint"}>{hint}</small>}
      {open && (
        <ul
          popover="manual"
          role="listbox"
          id={id + "-options"}
          className="st-options"
          aria-label={label}
          ref={menu}
          onMouseDown={(event) => event.preventDefault()}
        >
          {options.map((option, i) => (
            <li
              key={option.value}
              id={id + "-" + i}
              role="option"
              aria-selected={i === selected}
              aria-disabled={option.disabled || undefined}
              data-active={i === active || undefined}
              onMouseMove={() => {
                if (!option.disabled) setActive(i);
              }}
              onClick={() => choose(i)}
            >
              <span>{option.label}</span>
              {i === selected && (
                <Check size={16} strokeWidth={2.4} aria-hidden="true" />
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
