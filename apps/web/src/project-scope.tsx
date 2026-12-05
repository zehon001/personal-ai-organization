import { HttpError, type ProjectChoice } from "./core-client";
import { Action, State } from "./ui";

type Directory = { data?: ProjectChoice[]; error?: Error; loading: boolean };

export function projectFromQuery(query: URLSearchParams) {
  return query.getAll("project").length > 1 ? "" : query.get("project");
}

export function projectScope(directory: Directory, requested: string | null) {
  if (directory.loading) return { kind: "loading" } as const;
  if (directory.error)
    return { kind: "error", error: directory.error } as const;
  if (requested === null) return { kind: "unselected" } as const;
  const project = directory.data?.find((item) => item.id === requested);
  return project
    ? ({ kind: "ready", project } as const)
    : ({ kind: "invalid" } as const);
}

export function ProjectScopeNotice({
  scope,
  retry,
  hasProjects,
}: {
  scope: ReturnType<typeof projectScope>;
  retry: () => void;
  hasProjects?: boolean;
}) {
  if (scope.kind === "ready") return null;
  if (scope.kind === "loading")
    return <State kind="loading" title="正在核验项目范围" />;
  if (scope.kind === "error") {
    const denied =
      scope.error instanceof HttpError && scope.error.status === 403;
    return (
      <State
        kind={denied ? "denied" : "error"}
        title="无法核验项目范围"
        body={scope.error.message}
        retry={retry}
      />
    );
  }
  if (scope.kind === "invalid") {
    return (
      <State
        kind="denied"
        title="项目链接已失效或无权访问"
        body="请明确选择一个有权访问的项目，再继续当前操作。"
        retry={retry}
      />
    );
  }
  return (
    <>
      <State
        kind="empty"
        title={hasProjects ? "请先选择项目" : "暂无可访问的项目"}
        body={
          hasProjects
            ? "选择项目后可查看和保存该项目的内容。"
            : "创建项目或核对项目访问后再继续。"
        }
      />
      {!hasProjects && <Action to="projects">打开项目</Action>}
    </>
  );
}
