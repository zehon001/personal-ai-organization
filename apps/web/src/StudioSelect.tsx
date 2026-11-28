import { Check, ChevronDown } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import "./studio-select.css";

export type StudioOption = [value: string, label: string, hint?: string];

export function StudioSelect({
  id,
  label,
  options,
  value,
  invalid,
  placeholder = "请选择",
  disabled,
  onChange,
}: {
  id: string;
  label: string;
  options: StudioOption[];
  value: string;
  invalid?: boolean;
  placeholder?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [menu, setMenu] = useState<{ above: boolean; height: number } | null>(
    null,
  );
  const [active, setActive] = useState(0);
  const selected = options.findIndex(([key]) => key === value);
  const index = Math.min(active, options.length - 1);

  useEffect(() => {
    if (!menu) return;
    function closeOutside(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setMenu(null);
    }
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [menu]);

  useEffect(() => {
    const box = list.current;
    const item = box?.children[index];
    if (!box || !item) return;
    const viewport = box.getBoundingClientRect();
    const row = item.getBoundingClientRect();
    if (row.bottom > viewport.bottom)
      box.scrollTop += row.bottom - viewport.bottom;
    if (row.top < viewport.top) box.scrollTop -= viewport.top - row.top;
  }, [index, menu]);

  function open(highlight = Math.max(selected, 0)) {
    const control = root.current?.getBoundingClientRect();
    if (!control || !options.length) return;
    const editor = root.current
      ?.closest(".studio-editor, dialog")
      ?.getBoundingClientRect();
    const above = control.top - Math.max(0, editor?.top ?? 0) - 8;
    const below =
      Math.min(window.innerHeight, editor?.bottom ?? window.innerHeight) -
      control.bottom -
      8;
    const height = Math.min(
      280,
      12 + options.reduce((total, [, , hint]) => total + (hint ? 50 : 32), 0),
    );
    const flip = below < height && above > below;
    setActive(highlight);
    setMenu({
      above: flip,
      height: Math.max(30, Math.min(height, flip ? above : below)),
    });
  }

  function pick(option: StudioOption) {
    setMenu(null);
    if (option[0] !== value) onChange(option[0]);
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    switch (event.key) {
      case "ArrowDown":
      case "ArrowUp": {
        event.preventDefault();
        const step = event.key === "ArrowDown" ? 1 : -1;
        if (menu)
          setActive(Math.max(0, Math.min(options.length - 1, index + step)));
        else
          open(selected >= 0 ? selected : step === 1 ? 0 : options.length - 1);
        break;
      }
      case "Home":
      case "End": {
        event.preventDefault();
        const edge = event.key === "Home" ? 0 : options.length - 1;
        if (menu) setActive(edge);
        else open(edge);
        break;
      }
      case "Enter":
      case " ":
        event.preventDefault();
        if (menu && options[index]) pick(options[index]);
        else open();
        break;
      case "Escape":
        if (menu) {
          event.preventDefault();
          event.stopPropagation();
          setMenu(null);
        }
        break;
    }
  }

  return (
    <div className="studio-select" ref={root}>
      <button
        id={id}
        className="studio-select-trigger"
        type="button"
        role="combobox"
        aria-controls={menu ? id + "-list" : undefined}
        aria-expanded={!!menu}
        aria-activedescendant={
          menu && index >= 0 ? id + "-option-" + index : undefined
        }
        aria-invalid={invalid || undefined}
        aria-describedby={invalid ? id + "-error" : undefined}
        disabled={disabled || options.length === 0}
        onClick={() => (menu ? setMenu(null) : open())}
        onBlur={() => setMenu(null)}
        onKeyDown={onKeyDown}
      >
        <span>{options[selected]?.[1] ?? placeholder}</span>
        <ChevronDown size={13} aria-hidden="true" />
      </button>
      {menu && (
        <ul
          id={id + "-list"}
          className="studio-select-list"
          data-above={menu.above || undefined}
          style={{ maxHeight: menu.height }}
          role="listbox"
          aria-label={label}
          ref={list}
        >
          {options.map((option, i) => (
            <li
              id={id + "-option-" + i}
              key={option[0]}
              role="option"
              aria-selected={i === selected}
              data-active={i === index || undefined}
              onMouseEnter={() => setActive(i)}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => pick(option)}
            >
              <span className="studio-select-check" aria-hidden="true">
                {i === selected && <Check size={12} />}
              </span>
              <span className="studio-select-option-text">
                {option[1]}
                {option[2] && <small>{option[2]}</small>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
