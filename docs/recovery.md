# 本机备份与离线恢复

当前在线基线为 115。API 和 Worker 可重复引导空库。基线 112 启动时增量添加连接登记字段，113 升级按用途保存运行选择，114 升级 Skill 回执。旧任务使用记录保留 ID 和归属，新字段从后续执行开始写入。更早的基线通过离线恢复。转换使用独立的空目标库和私有目录，原数据库、原 Workspace 和原备份可留作回查。请在专用本机 PostgreSQL 实例上演练。

从共享选择迁移到 114 时，聊天和任务分别沿用适用于该用途的有效绑定，并保留原修订和时间。绑定和实例登记须启用，当前绑定版本须提供运行配置。默认绑定无法沿用时，该用途留待 Owner 选择。默认兼容但备用需要核对时，仍会保留默认，并将备用留空。运行时继续复核当前项目权限和原生连接。

启动或离线导入日志会报告待确认的用途数。用以下只读查询查看迁移时的原选择及原因，再到「运行绑定与版本」处理对应的聊天或任务选择。历史会话、运行版本、回执与事件保留原记录。

```sql
SELECT original
FROM configuration_migration_archive
WHERE record_type = 'runtime_preferences_review'
ORDER BY source_key;
```

## 备份当前组织

在仓库根目录操作。备份进程使用源组织的 `PAO_DATABASE_URL`、`PAO_WORKSPACE_ROOT` 和 `PAO_AVATAR_ROOT`。工作区与头像使用自己的配置时，确保进程继承这些值。选择尚未使用的文件名。

```sh
umask 077
mkdir -p .local/backups
.venv/bin/python -m scripts.backup \
  --output .local/backups/organization.dump \
  --workspace-output .local/backups/workspace.tar.gz
shasum -a 256 .local/backups/organization.dump .local/backups/workspace.tar.gz \
  .local/backups/workspace.tar.gz.manifest.json
```

保留 dump、归档、清单及各自的 SHA-256。备份工具在同一数据库快照下打包已登记的工作区，包含迁移保留代次和发布版本、草稿引用的头像。它会向新建的临时数据库恢复并核对所有表的行数和指纹，向空目录试解工作区并核对文件摘要。只校验工作区时，使用 `python -m scripts.workspace_backup --help`。

## 将 115、114、113、112 或 111 恢复到当前版本

先创建独立空数据库，记录其名称为 `PAO_RESTORE_DATABASE`，让 `PAO_DATABASE_URL` 指向它。准备一个私有父目录，并把 `PAO_RESTORE_ROOT` 指向其中尚未使用的绝对路径。以下变量使用收到的归档和原备份记录里的 SHA-256。

```sh
.venv/bin/python -m scripts.import_history \
  --target-database "$PAO_RESTORE_DATABASE" --workspace-root "$PAO_RESTORE_ROOT" \
  --backup "$PAO_BACKUP" --backup-sha256 "$PAO_BACKUP_SHA256" \
  --workspace-archive "$PAO_ARCHIVE" --workspace-archive-sha256 "$PAO_ARCHIVE_SHA256" \
  --workspace-manifest "$PAO_MANIFEST" --manifest-sha256 "$PAO_MANIFEST_SHA256"
```

- 组织从未安装 Dolphin 时，111 备份可能只有一条 `enabled=false` 的扩展状态。可以直接恢复，原状态和修订保存在 `offline_import_facts`，原状态变更事件继续可回查。
- 111 备份包含完整的 Dolphin 表时，同一条命令还需传入 `--retired-output "$PAO_RETIRED_OUTPUT"`，指定私有目录下新的 JSON 文件名。导出保留报表及关联记录的原 ID、范围和摘要，恢复回执记录文件 SHA-256 和行数。已有安装回执却缺少全部业务表、处于启用状态却没有业务表、或业务表残缺时，导入会明确报错。若已生成导出后恢复失败，保留该文件并选择新的导出路径重试。
- 恢复 111 或 112 时，导入器撤销退役能力的活动绑定与工具授权，并停用依赖这些绑定的自动化。`retired_changes` 记录处理数量，`offline_import_facts` 按原 ID 保存变更前的行。规则、历史运行、调用、审批、Evidence 和 Artifact 保留原关联，可用正式 API 回查。通用自动化会按原计划继续调度。
- 项目问答 v1 的契约、调用和审批按原值保留。Owner 可按当前项目范围撤销 v1 绑定并授予 v2。已有问题、答案、修订和知识缺口由 v2 使用原适用版本读取。

核对恢复回执后，让 API 和 Worker 共用目标数据库，并从仓库根目录用恢复时的根路径启动。

```sh
export PAO_WORKSPACE_ROOT="$PAO_RESTORE_ROOT"
export PAO_AVATAR_ROOT="$PAO_RESTORE_ROOT"
./scripts/dev.sh
```

检查原 Bot、历史聊天、任务、产物以及自定义头像。Native Thread 仍由各自的本机 Agent 服务保存，迁移原生状态需使用相应的服务和账号。迁移后无法核验的原生工作区须通过显式重置或对账处理。

## 旧快照先离线转为 111

101、107、110 均已复验。用固定的旧 checkout 仅运行一次性转换，无需启动旧 API 或 Worker。

1. 在当前仓库根目录保存 `PAO_REPO="$PWD"`，在私有目录创建旧 checkout。

   ```sh
   mkdir -p -m 700 "$PAO_REPO/.local/recovery"
   git worktree add --detach "$PAO_REPO/.local/recovery/source-111" \
     8272c3d5aa0b7b1794d76f37a21ead202d65da1a
   ```

2. 另建一个空的中间数据库和空的 Workspace。切换到旧 checkout，将上段恢复命令开头的 `.venv/bin/python` 改成 `"$PAO_REPO/.venv/bin/python"`，使用旧快照的三份输入、各自的 SHA-256 和中间目标。此阶段开始时使用原快照的清单及权限记录，导入回执的 `source_revision` 应为原快照版本。
3. 保持当前目录为旧 checkout，令 `PAO_DATABASE_URL` 指向刚得到的中间库，`PAO_WORKSPACE_ROOT` 和 `PAO_AVATAR_ROOT` 指向中间 Workspace。用同一解释器运行 `-m scripts.backup --output "$PAO_BASELINE_111_DUMP" --workspace-output "$PAO_BASELINE_111_ARCHIVE"`，记录新文件和清单的 SHA-256。
4. 回到当前 checkout。以基线 111 的新备份为输入，按上段操作恢复进另一个空目标库。准备新的 Workspace，包含完整 Dolphin 表时指定 `--retired-output`。保留三份原备份、中间阶段回执和生成的导出，核对完成后再单独决定是否切换日常连接。

固定提交包含旧迁移器及其历史证据。 [旧快照验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A5-acceptance.md#离线历史导入)

在当前 checkout 运行下列专项可复现 111 恢复与调度检查。`PAO_DATABASE_URL` 使用专用本机测试实例，测试会在该实例创建临时数据库和私有 Workspace。

```sh
PAO_TEST_111_CHECKOUT="$PWD/.local/recovery/source-111" \
  .venv/bin/python -m pytest -q tests/recovery/test_retired_dolphin_restore.py
```
