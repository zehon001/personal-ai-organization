import { Bot as Robot } from "lucide-react";
import type { Bot, Profile } from "./api";

export const lead = (p: Profile) =>
  p.cards.find((c) => c.id === p.active_card)?.lead;
export const timeLabel = (t: number) =>
  new Date(t * 1000).toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
export function Avatar({ bot, image }: { bot: Bot; image?: string }) {
  const img = image ?? (bot.published ?? bot.draft).avatar;
  return (
    <span className={"avatar tone" + (bot.slug.charCodeAt(0) % 4)}>
      {img ? <img alt="" src={img} /> : <Robot aria-hidden />}
    </span>
  );
}

export function Glyph() {
  return (
    <svg className="glyph" viewBox="0 0 340 186" aria-hidden>
      <defs>
        <radialGradient id="mist">
          <stop stopColor="#7468ff" stopOpacity=".38" />
          <stop offset="1" stopColor="#4433ff" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="orb" x1="0" y1="0" x2=".75" y2="1">
          <stop stopColor="#b4dfff" />
          <stop offset=".45" stopColor="#9588ff" />
          <stop offset="1" stopColor="#4734d0" />
        </linearGradient>
        <linearGradient id="glass" x2="1" y2="1">
          <stop stopColor="#d8f4ff" />
          <stop offset=".48" stopColor="#a6c2ff" />
          <stop offset="1" stopColor="#7465ff" />
        </linearGradient>
        <path id="star" d="M0 -8 Q1 -1 8 0 Q1 1 0 8 Q-1 1 -8 0 Q-1 -1 0 -8" />
      </defs>
      <ellipse fill="url(#mist)" cx="170" cy="96" rx="165" ry="91" />
      <g transform="translate(170 96) rotate(-15)" fill="none" stroke="#9184ff">
        <ellipse rx="130" ry="42" opacity=".33" />
        <ellipse rx="113" ry="56" opacity=".33" strokeDasharray="2 6" />
        <ellipse rx="87" ry="69" opacity=".2" />
        <circle cx="-119" cy="-17" r="4" fill="#998bff" />
        <circle cx="97" cy="28" r="3.5" fill="#a4eeff" />
      </g>
      <path d="M130 65 170 43 211 65 170 89Z" fill="url(#glass)" />
      <path d="M130 70 168 93 168 137 130 114Z" fill="url(#orb)" />
      <path d="M173 93 211 70 211 114 173 137Z" fill="url(#orb)" opacity=".8" />
      <path d="m130 120 40 24 41-24-41 32Z" fill="#7664fb" opacity=".45" />
      <use
        href="#star"
        transform="translate(191 102) skewY(-30) scale(1.5)"
        fill="white"
      />
      <use
        href="#star"
        transform="translate(228 38) scale(1.25)"
        fill="#ccc8ff"
      />
      <use href="#star" transform="translate(108 126)" fill="#b9f8ff" />
      <use
        href="#star"
        transform="translate(83 57) scale(.65)"
        fill="#7977ed"
      />
    </svg>
  );
}
