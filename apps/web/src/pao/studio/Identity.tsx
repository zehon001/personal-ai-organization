import { SelectField } from "../SelectField";
import { Bot as BotIcon, Camera } from "lucide-react";
import type { State } from "../api";
import { Modal, Notice, Spinner, useAction } from "./ui";

export function GroupField({
  state,
  value,
  onChange,
}: {
  state: State;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <SelectField
      label="Bot 分组"
      value={value}
      onChange={onChange}
      options={[
        { value: "", label: "未分组" },
        ...state.settings.groups.filter((g) => g.id).map((g) => ({ value: g.id, label: g.name })),
      ]}
    />
  );
}

async function cropAvatar(file: File) {
  if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 5 * 1024 * 1024)
    throw new Error("请选择 5 MB 以内的 PNG、JPEG 或 WebP 图片。");
  const bitmap = await createImageBitmap(file).catch(() => {
    throw new Error("无法读取该图片，请重新选择。");
  });
  try {
    const canvas = document.createElement("canvas");
    canvas.height = canvas.width = 256;
    const side = Math.min(bitmap.width, bitmap.height);
    const context = canvas.getContext("2d");
    if (!context) throw new Error("当前浏览器无法处理图片。");
    context.imageSmoothingQuality = "high";
    context.drawImage(
      bitmap,
      (bitmap.width - side) / 2,
      (bitmap.height - side) / 2,
      side,
      side,
      0,
      0,
      256,
      256,
    );
    return canvas.toDataURL("image/png");
  } finally {
    bitmap.close();
  }
}

export function AvatarField({ avatar, onChange }: { avatar: string; onChange: (avatar: string) => void }) {
  const { busy, run, error, setError } = useAction();
  return (
    <div>
      <label className="st-avatar" title="更换头像">
        {busy ? <Spinner /> : avatar ? <img alt="" src={avatar} /> : <BotIcon size={30} />}
        <span>
          <Camera size={12} />
        </span>
        <input
          aria-label="更换头像"
          type="file"
          disabled={busy}
          accept="image/png,image/jpeg,image/webp"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) void run(async () => onChange(await cropAvatar(file)));
          }}
        />
      </label>
      {error && (
        <Modal title="更换头像失败" onClose={() => setError("")}>
          <div className="st-body">
            <Notice>{error}</Notice>
          </div>
        </Modal>
      )}
    </div>
  );
}
