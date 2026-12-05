# 本机备份与离线恢复

备份和恢复使用相同的开发基线 114。恢复需要独立的本机空数据库和新的工作区目录，命令会核对归档摘要、数据库记录与工作区文件。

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

## 恢复当前基线的快照

先创建独立空数据库，记录其名称为 `PAO_RESTORE_DATABASE`，让 `PAO_DATABASE_URL` 指向它。准备一个私有父目录，并把 `PAO_RESTORE_ROOT` 指向其中尚未使用的绝对路径。以下变量使用收到的归档和原备份记录里的 SHA-256。

```sh
.venv/bin/python -m scripts.restore \
  --target-database "$PAO_RESTORE_DATABASE" --workspace-root "$PAO_RESTORE_ROOT" \
  --backup "$PAO_BACKUP" --backup-sha256 "$PAO_BACKUP_SHA256" \
  --workspace-archive "$PAO_ARCHIVE" --workspace-archive-sha256 "$PAO_ARCHIVE_SHA256" \
  --workspace-manifest "$PAO_MANIFEST" --manifest-sha256 "$PAO_MANIFEST_SHA256"
```

核对恢复回执后，让 API 和 Worker 共用目标数据库，并从仓库根目录用恢复时的根路径启动。

```sh
export PAO_WORKSPACE_ROOT="$PAO_RESTORE_ROOT"
export PAO_AVATAR_ROOT="$PAO_RESTORE_ROOT"
./scripts/dev.sh
```

检查原 Bot、历史聊天、任务、产物以及自定义头像。Native Thread 仍由各自的本机 Agent 服务保存，迁移原生状态需使用相应的服务和账号。迁移后无法核验的原生工作区须通过显式重置或对账处理。
