import { useState, type RefObject } from "react";
import { Files, FolderSync } from "lucide-react";
import { useData } from "./core-client";

export type MigrationPlan = {
  id: string;
  binding_id: string;
  base_generation: number;
  state: string;
  target_parent: string | null;
  files: number;
  conflicts: number;
};

type ManifestEntry = {
  type: "file" | "directory";
  destination: string;
  sha256: string | null;
  deduplicated: boolean;
};
type Manifest = Record<string, Record<string, ManifestEntry> | null>;
const origins: Record<string, string> = {
  organization: "组织工作区",
  "studio-active": "Studio 工作区",
  "studio-default": "Studio 默认目录",
  "studio-built": "Studio 构建目录",
};

function MigrationFiles({ path }: { path: string }) {
  const [open, setOpen] = useState(false);
  const manifest = useData<Manifest>(open ? path : "");
  const entries = Object.entries(manifest.data ?? {}).flatMap(
    ([origin, tree]) =>
      Object.entries(tree ?? {}).flatMap(([source, entry]) => {
        const conflict = entry.destination.startsWith(
          ".pao/migration-conflicts/",
        );
        return entry.type === "file" || conflict
          ? [{ origin, source, entry, conflict }]
          : [];
      }),
  );
  entries.sort((a, b) => Number(b.conflict) - Number(a.conflict));

  return (
    <details
      className="workspace-migration-files"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>查看文件清单</summary>
      {manifest.error ? (
        <p role="alert">
          {manifest.error.message}{" "}
          <button type="button" className="button" onClick={manifest.refresh}>
            重新读取
          </button>
        </p>
      ) : !manifest.data ? (
        <p role="status">正在读取清单…</p>
      ) : (
        <>
          {entries.length ? (
            <ul>
              {entries
                .slice(0, 20)
                .map(({ origin, source, entry, conflict }) => (
                  <li key={origin + "/" + source}>
                    <strong>
                      {origins[origin] ?? origin} / {source}
                    </strong>
                    <span>
                      {conflict
                        ? "冲突另存"
                        : entry.deduplicated
                          ? "相同内容合并"
                          : "目标"}{" "}
                      · {entry.destination}
                    </span>
                    {entry.sha256 && <code>SHA-256 {entry.sha256}</code>}
                  </li>
                ))}
            </ul>
          ) : (
            <p>源目录中没有待复制的文件。</p>
          )}
          <a href={"/api/v1/" + path} target="_blank" rel="noreferrer">
            {entries.length > 20
              ? "已预览前 20 项，打开完整清单"
              : "打开完整清单"}
            （JSON）
          </a>
        </>
      )}
    </details>
  );
}

export function WorkspaceMigration({
  sectionRef,
  base,
  required,
  plan,
  loading,
  error,
  blocked,
  pending,
  onGenerate,
  onApply,
  onRetry,
}: {
  sectionRef: RefObject<HTMLElement | null>;
  base: string;
  required: boolean;
  plan?: MigrationPlan;
  loading: boolean;
  error?: string;
  blocked: string;
  pending?: string;
  onGenerate: () => void;
  onApply: () => void;
  onRetry?: () => void;
}) {
  const disabled = !!blocked || !!pending || loading || !!onRetry;
  return (
    <section
      ref={sectionRef}
      tabIndex={-1}
      className="workspace-migration"
      aria-label="工作区迁移"
    >
      <header>
        <FolderSync size={19} aria-hidden="true" />
        <h3>{plan ? "迁移计划" : required ? "迁移旧工作区" : "工作区迁移"}</h3>
        {plan && <span>待应用</span>}
      </header>
      <p>
        {required ? "这个 Bot 的文件仍在旧目录。" : ""}
        {plan
          ? "应用后，文件会复制到新工作区。旧目录只读保留，已有会话继续使用原目录。"
          : "先生成计划，核对要复制的文件和同名冲突，再决定是否切换工作区。"}
      </p>
      {plan && (
        <div className="workspace-migration-preview">
          <dl>
            <div>
              <dt>目标父目录</dt>
              <dd>{plan.target_parent ?? "默认专用目录"}</dd>
            </div>
            <div>
              <dt>目标文件</dt>
              <dd>{plan.files} 个</dd>
            </div>
            <div>
              <dt>冲突项</dt>
              <dd>{plan.conflicts} 项</dd>
            </div>
          </dl>
          <MigrationFiles
            key={plan.id}
            path={base + "/migrations/" + plan.id + "/manifest"}
          />
        </div>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      <div className="studio-workspace-actions">
        {plan && (
          <button
            type="button"
            className="button primary"
            disabled={disabled}
            onClick={onApply}
          >
            {pending === "apply" ? "正在应用…" : "应用迁移"}
          </button>
        )}
        <button
          type="button"
          className={plan ? "button" : "button primary"}
          disabled={disabled}
          onClick={onGenerate}
        >
          <Files size={15} aria-hidden="true" />
          {loading
            ? "正在读取计划…"
            : pending === "plan"
              ? "正在生成…"
              : plan
                ? "重新生成计划"
                : "生成迁移计划"}
        </button>
        {onRetry && (
          <button type="button" className="button" onClick={onRetry}>
            重新读取计划
          </button>
        )}
        {blocked && <small>{blocked}</small>}
      </div>
    </section>
  );
}
