"""Read SKILL.md metadata and known document sections as text."""

import hashlib
import re

import yaml

HEADINGS = {
    "applicability": {"applicability", "when to use", "use cases", "用途", "适用范围"},
    "preconditions": {"prerequisites", "preconditions", "前置条件"},
    "steps": {"steps", "workflow", "步骤", "工作流程"},
    "limitations": {"limitations", "constraints", "限制", "边界"},
    "stop_conditions": {"stop conditions", "停止条件", "拒绝条件"},
}


def preview_markdown(markdown):
    source = markdown.lstrip("\ufeff")
    lines = source.splitlines()
    metadata = {}
    if lines and lines[0].strip() == "---":
        stop = next(
            (i for i, line in enumerate(lines[1:101], 1) if line.strip() == "---"), None
        )
        if stop is None:
            raise ValueError("文件开头的元数据需要用两行 --- 包围")
        header = "\n".join(lines[1:stop])
        if len(header) > 8192:
            raise ValueError("Skill 元数据超过 8192 字符")
        try:
            if any(
                isinstance(
                    token,
                    (
                        yaml.tokens.AliasToken,
                        yaml.tokens.AnchorToken,
                        yaml.tokens.TagToken,
                    ),
                )
                for token in yaml.scan(header)
            ):
                raise ValueError("元数据只支持独立的 YAML 字段")
            metadata = yaml.load(header, Loader=yaml.BaseLoader) or {}
        except (yaml.YAMLError, RecursionError) as error:
            raise ValueError("无法读取文件开头的 YAML 元数据") from error
        if not isinstance(metadata, dict) or any(
            not isinstance(key, str) for key in metadata
        ):
            raise ValueError("元数据需要使用键和值")
        lines = lines[stop + 1 :]

    mapped = {key: [] for key in HEADINGS}
    title = ""
    selected = None
    fence = ""
    has_code = False
    for line in lines:
        text = line.strip()
        if text.startswith(("```", "~~~")):
            marker = text[:3]
            if not fence:
                fence, has_code = marker, True
            elif fence == marker:
                fence = ""
            continue
        if fence:
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", text)
        if heading:
            label = heading[2].strip()
            if heading[1] == "#" and not title:
                title = label
            selected = next(
                (key for key, names in HEADINGS.items() if label.casefold() in names),
                None,
            )
        elif selected and text and len(mapped[selected]) < 30:
            mapped[selected].append(
                re.sub(r"^(?:[-*+]\s+|\d+[.)]\s+)", "", text)[:1000]
            )

    def scalar(key, limit):
        value = metadata.get(key)
        return value.strip()[:limit] if isinstance(value, str) else ""

    title = title[:200] or scalar("name", 200)
    description = scalar("description", 2400)
    unsupported = sorted(
        key[:100] for key in metadata if key not in {"name", "description"}
    )[:35]
    if has_code:
        unsupported.append("代码块与命令")
    return {
        "source": {
            "name": "SKILL.md",
            "sha256": hashlib.sha256(markdown.encode()).hexdigest(),
        },
        "title": title,
        "summary": description,
        "mapped": mapped,
        "missing": [
            name
            for name, present in (
                ("标题", title),
                ("说明", description),
                ("用途", mapped["applicability"]),
                ("步骤", mapped["steps"]),
                ("拒绝条件", mapped["stop_conditions"]),
            )
            if not present
        ]
        + ["输入与输出映射", "独立测试用例"],
        "unsupported": unsupported,
    }
