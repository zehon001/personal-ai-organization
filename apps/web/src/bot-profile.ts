import { DSH_DEFAULT_MODEL, DSH_DEFAULT_PERMISSION } from "./core-client";
import type { Value, Values } from "./studio-fields";

export type Version = {
  id: string;
  version_number: number;
  status: string;
  profile: Values;
  change_reason: string;
  created_at: string;
  restored_from_id?: string;
  default_conversation_id?: string | null;
};
export const lifeNames: Record<string, string> = {
  draft: "草稿",
  configured: "已配置",
  active: "可用",
  paused: "已暂停",
  retired: "已退役",
  archived: "已归档",
};
export const asValues = (value: Value | undefined) => (value ?? {}) as Values;
export const asList = (value: Value | undefined) => (value ?? []) as Value[];
export function profileModelSelection(profile?: Values) {
  const model = asValues(profile?.model);
  return {
    modelRef: String(model.model_profile_id ?? DSH_DEFAULT_MODEL),
    permissionMode: String(model.dsh_permission ?? DSH_DEFAULT_PERMISSION),
  };
}
export const profileRoleCard = (profile?: Values) =>
  asValues(profile?.role_card);
export const profileIdentity = (profile?: Values) =>
  asValues(profileRoleCard(profile).identity);
export function profileActiveRole(profile?: Values) {
  const role = profileRoleCard(profile);
  return (
    asList(role.cards)
      .map(asValues)
      .find((card) => card.id === role.active_card_id) ?? {}
  );
}
export const profileRoleSections = (profile?: Values) =>
  asList(profileActiveRole(profile).sections).map(asValues);

export const profileRoleDescription = (profile?: Values, fallback = "") =>
  String(profile ? (profileActiveRole(profile).lead ?? "") : fallback);

export const profileRoleTags = (profile?: Values) =>
  asList(profileActiveRole(profile).tags).map(String);

export function profileAvatarSrc(botId: string, asset: Value | undefined) {
  if (typeof asset !== "string" || !/^avatar-[a-f0-9]{64}$/.test(asset))
    return undefined;
  return `/api/v1/bots/${encodeURIComponent(botId)}/profile/avatar/${asset}`;
}
