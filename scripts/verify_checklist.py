#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清单生成后的自动复核。

它检查的是「机器能判断的那部分」：身份标识、结构完整性、数据字段、多清单隔离所需的约束。
内容质量（场景写得够不够、来源是否可追溯）仍需人工判断，脚本只做结构性拦截。

用法：
    python verify_checklist.py 项目名_执行待办清单.html
    python verify_checklist.py 清单.html --new      # 新建时必须带完整身份标识
    python verify_checklist.py 清单.html --update 原清单.html   # 更新时对比旧文件

退出码：
    0 全部通过
    1 有错误（必须修完再交付）
    2 仅警告（可交付，但建议看一眼）

配合 SKILL.md 第 6 步使用：复核通过才能进入清理与交付。
"""

import argparse
import html
import re
import sys
from pathlib import Path

# Windows 控制台默认代码页常常不是 UTF-8，直接 print 中文会乱码。
# 这里把标准输出切到 UTF-8，且在老终端不支持的字符上容错。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ---------- 结果收集 ----------

class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.infos = []

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def info(self, msg):
        self.infos.append(msg)

    def dump(self):
        for m in self.infos:
            print(f"  [信息] {m}")
        for m in self.warnings:
            print(f"  [警告] {m}")
        for m in self.errors:
            print(f"  [错误] {m}")


# ---------- 解析 ----------

META_RE = re.compile(
    r'<meta\s+[^>]*name\s*=\s*["\']([^"\']+)["\'][^>]*content\s*=\s*["\']([^"\']*)["\']',
    re.I,
)
META_RE_REV = re.compile(
    r'<meta\s+[^>]*content\s*=\s*["\']([^"\']*)["\'][^>]*name\s*=\s*["\']([^"\']+)["\']',
    re.I,
)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)


def read_meta(text):
    meta = {}
    for m in META_RE.finditer(text):
        meta[m.group(1).strip().lower()] = html.unescape(m.group(2)).strip()
    for m in META_RE_REV.finditer(text):
        meta.setdefault(m.group(2).strip().lower(), html.unescape(m.group(1)).strip())
    return meta


def read_script_data(text):
    """把数据脚本里 META / APPS / PENDING 抽出来。

    只做正则级解析，不求完整 JS 语法：清单由本技能模板生成，结构可预期。
    """
    out = {}

    # META.title
    m = re.search(r"var\s+META\s*=\s*\{(.*?)\n\};", text, re.S)
    if m:
        body = m.group(1)
        t = re.search(r"title\s*:\s*['\"](.*?)['\"]\s*,", body, re.S)
        if t:
            out["meta_title"] = t.group(1).strip()

    # APPS 里的条目：id + title 成对出现
    apps_idx = text.find("var APPS")
    if apps_idx >= 0:
        # 截到 PENDING 定义之前，避免把待明确事项算进来
        pend_idx = text.find("var PENDING", apps_idx)
        apps_body = text[apps_idx: pend_idx if pend_idx > 0 else len(text)]

        items = []
        # 每个 item 对象的边界：{ ... id: '..' ...  title: '..' ... }
        for m in re.finditer(
            r"\{\s*id\s*:\s*['\"]([^'\"]+)['\"]([\s\S]*?)\n\s{6,}\}",
            apps_body,
        ):
            item_id = m.group(1).strip()
            tail = m.group(2)
            t = re.search(r"title\s*:\s*['\"]([\s\S]*?)['\"]\s*,", tail)
            title = t.group(1).strip() if t else ""
            fields = {
                "origin": bool(re.search(r"origin\s*:\s*['\"][^'\"]", tail)),
                "background": bool(re.search(r"background\s*:\s*['\"][^'\"]", tail)),
                "form": bool(re.search(r"form\s*:\s*['\"][^'\"]", tail)),
                "trigger": bool(re.search(r"trigger\s*:\s*['\"][^'\"]", tail)),
                "plan": bool(re.search(r"plan\s*:\s*['\"][^'\"]", tail)),
                "steps": bool(re.search(r"steps\s*:\s*['\"][^'\"]", tail)),
                "standard": bool(re.search(r"standard\s*:\s*['\"][^'\"]", tail)),
            }
            items.append({"id": item_id, "title": title, "fields": fields})

        out["items"] = items

        # 分组数量
        out["groups"] = len(re.findall(r"name\s*:\s*['\"][^'\"]+['\"]\s*,\s*forms\s*:", apps_body))

    # PENDING 数量
    pend_idx = text.find("var PENDING")
    if pend_idx >= 0:
        pend_body = text[pend_idx: pend_idx + 200000]
        out["pending"] = len(re.findall(r"\{\s*id\s*:\s*['\"]Q", pend_body))

    return out


# ---------- 检查项 ----------

ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)+$")


def check_identity(meta, report, mode):
    """清单身份标识：这是进度能不能跨版本、跨设备接上的根。"""
    cid = meta.get("checklist-id", "")
    ctitle = meta.get("checklist-title", "")
    cver = meta.get("checklist-version", "")

    if not cid:
        report.error(
            "缺少 <meta name=\"checklist-id\">。没有它，改文件名或重新上传后进度会被当成新清单。"
        )
    elif cid in ("PROJECT-CHECKLIST", "未填", "TODO", "xxx"):
        report.error(f"checklist-id 还是模板占位值「{cid}」，必须替换成真实标识。")
    elif not ID_PATTERN.match(cid):
        report.warn(
            f"checklist-id「{cid}」不符合「项目简写-清单主题」格式（小写字母数字，至少一个短横线）。"
            "不影响运行，但同项目多清单时容易撞车。"
        )
    else:
        report.info(f"checklist-id = {cid}")

    if not ctitle:
        report.error("缺少 <meta name=\"checklist-title\">。")
    if not cver:
        report.error("缺少 <meta name=\"checklist-version\">。更新清单时靠它标记版本。")
    elif not re.match(r"^(\d+|\d{4}-\d{2}-\d{2})$", cver):
        report.warn(f"checklist-version「{cver}」建议用递增数字或 YYYY-MM-DD。")

    return cid


def check_template_leftovers(text, report):
    """模板痕迹：占位符没替换、示例数据残留。"""
    if "/*__DATA__*/" in text:
        report.error("模板占位符 /*__DATA__*/ 还在，数据没有替换。")
    if "PROJECT-CHECKLIST" in text:
        report.error("模板里的 PROJECT-CHECKLIST 占位值还残留，checklist-id 没填。")
    if "示例项目 · 生产板块" in text:
        report.error("检测到示例数据（example-data.js 的 kicker），没有替换成真实内容。")


def check_items(data, report):
    """条目结构：数量和七要素。"""
    items = data.get("items") or []
    if not items:
        report.error("没有解析到任何待办条目。检查 APPS 结构是否被破坏。")
        return

    report.info(f"解析到 {len(items)} 条待办，{data.get('groups', 0)} 个业务分组")

    seen = {}
    for it in items:
        iid = it["id"]
        if not iid:
            report.error("存在没有 id 的条目。")
            continue
        if iid in seen:
            report.error(f"条目编号重复：{iid}。同一份清单内编号必须唯一。")
        seen[iid] = True

        if not it["title"]:
            report.error(f"{iid} 没有标题。")

        missing = [k for k, ok in it["fields"].items() if not ok]
        if missing:
            report.error(f"{iid}「{it['title'][:20]}」缺少字段：{', '.join(missing)}")


def check_duplicate_titles(items, report):
    """标题重复会让进度匹配出现歧义。"""
    seen = {}
    for it in items:
        t = re.sub(r"\s+", "", it["title"])
        if not t:
            continue
        if t in seen:
            report.warn(
                f"标题重复：{seen[t]} 与 {it['id']} 都叫「{it['title'][:24]}」。"
                "更新清单时按标题匹配勾选，重复标题会导致进度无法区分。"
            )
        else:
            seen[t] = it["id"]


def check_multi_checklist_safety(text, report):
    """多清单共存的必要条件：缓存键必须按清单区分，不能写死全局键。"""
    if re.search(r"var\s+STORE\s*=\s*['\"]checklist_workshop_v1['\"]", text):
        report.error(
            "用的是旧版全局缓存键（checklist_workshop_v1）。"
            "同一台设备打开多份清单时勾选会互相覆盖，必须改成按 checklist-id 区分。"
        )

    has_id_read = "checklist-id" in text and "CHECKLIST_ID" in text
    if not has_id_read:
        report.warn(
            "页面没有读取 checklist-id 来区分本机缓存。"
            "若用户会在同一浏览器打开多份清单，勾选可能串掉。"
        )


def check_offline(text, report):
    """必须能双击离线打开，不能依赖网络资源。"""
    external = re.findall(r'(?:src|href)\s*=\s*["\'](https?:)?//[^"\']+', text, re.I)
    if external:
        report.error(f"引用了外部资源 {len(external)} 处，双击离线打开会缺样式或脚本。")

    # 同步层是可选的：只要页面加载了 sync.js，未配置时它会自己退出，不会报错。
    if "__SYNC_CONFIG__" in text and "sync.js" not in text:
        report.warn("页面引用了同步配置，但没有加载 sync.js，同步不会生效。")


def check_cross_origin(text, report):
    """同步方式：页面只应有一行 sync.js 引用，逻辑全在服务端。

    这样可以避免清单 HTML 里混入接口路径、重试逻辑、CORS 处理，
    也让服务端升级同步逻辑时不必重新生成 HTML。
    """
    refs = re.findall(r'<script[^>]*\ssrc\s*=\s*["\']([^"\']*sync\.js[^"\']*)["\']', text, re.I)

    if not refs:
        report.info("没有引用 sync.js：纯本机模式，勾选只存本机浏览器。")
        return

    if len(refs) > 1:
        report.error(
            f"sync.js 被引用了 {len(refs)} 次。重复加载会重复绑定事件，必须只留一处。"
        )

    src = refs[0].strip()
    if src.startswith("/") and not src.startswith("//"):
        report.info("同步脚本用相对路径：适用于通过服务访问（/c/{slug}），服务会自动补全。")
    elif re.match(r"^https?://", src, re.I):
        report.info(f"同步脚本用绝对地址：{src}（适用于双击本地打开）")
    else:
        report.warn(f"sync.js 的 src「{src}」既不是相对路径也不是完整地址，可能加载失败。")

    # 页面里不该再内嵌同步逻辑：接口调用、SSE、重试等都应在服务端脚本中
    inline_sync_markers = [
        "/api/checklists/",
        "EventSource(",
        "Access-Control-Allow-Origin",
    ]
    for marker in inline_sync_markers:
        if marker in text:
            report.warn(
                f"页面里出现了「{marker}」，说明同步逻辑被内嵌进了 HTML。"
                "应删除内嵌部分，只保留一行 <script src=\"...sync.js\">，"
                "否则服务端升级同步逻辑时这份清单不会跟着更新。"
            )
            break

    # 页面需保留按清单隔离的本地缓存键
    if "checklist_progress_v2:" not in text:
        report.error(
            "页面没有按清单身份分开的本地缓存键（应为 checklist_progress_v2:<checklist-id>）。"
            "同一台设备打开多份清单时勾选会互相覆盖。"
        )


def check_update_mode(new_text, old_text, report):
    """更新已有清单时，身份与未动条目必须保持。"""
    new_meta = read_meta(new_text)
    old_meta = read_meta(old_text)

    old_cid = old_meta.get("checklist-id", "")
    new_cid = new_meta.get("checklist-id", "")

    if old_cid and new_cid and old_cid != new_cid:
        report.error(
            f"checklist-id 被改了：{old_cid} → {new_cid}。"
            "这会切断与旧进度的联系，之前勾选全部看不到。必须改回原值。"
        )

    old_ver = old_meta.get("checklist-version", "")
    new_ver = new_meta.get("checklist-version", "")
    if old_ver and new_ver and old_ver == new_ver:
        report.warn(f"checklist-version 没有变化（仍是 {new_ver}）。更新后建议递增。")

    old_data = read_script_data(old_text)
    new_data = read_script_data(new_text)
    old_items = {i["id"]: i for i in (old_data.get("items") or [])}
    new_items = {i["id"]: i for i in (new_data.get("items") or [])}

    removed = [i for i in old_items if i not in new_items]
    added = [i for i in new_items if i not in old_items]

    if added:
        report.info(f"新增条目 {len(added)} 条：{', '.join(added)}")
    if removed:
        report.warn(
            f"删除条目 {len(removed)} 条：{', '.join(removed)}。"
            "它们的勾选会进入归档池，不再计入进度。"
        )

    # 保留条目禁止改标题（否则按标题匹配的勾选会断）
    renamed = []
    for iid in old_items:
        if iid in new_items:
            ot = old_items[iid]["title"]
            nt = new_items[iid]["title"]
            if ot and nt and ot != nt:
                renamed.append((iid, ot, nt))

    if renamed:
        detail = "；".join(f"{i}：「{o[:16]}」→「{n[:16]}」" for i, o, n in renamed[:5])
        report.warn(f"{len(renamed)} 条未删条目改了标题，勾选将按新标题重新匹配：{detail}")

    # 编号前移补位检测：删除后后面整体改号，是最容易丢进度的操作
    if removed and not renamed:
        report.warn(
            "有删除操作，请确认没有把后面的条目编号整体前移补位。"
            "补位会让所有后续条目的编号变化，建议保留空号。"
        )

    report.info(
        f"更新前后：{len(old_items)} → {len(new_items)} 条"
        f"（新增 {len(added)}，删除 {len(removed)}，保留 {len(new_items) - len(added)}）"
    )


# ---------- 主流程 ----------

def main():
    ap = argparse.ArgumentParser(description="清单生成后的自动复核")
    ap.add_argument("path", help="待复核的清单 HTML")
    ap.add_argument("--update", metavar="OLD", help="更新场景：传入原清单，对比身份与条目变化")
    ap.add_argument("--new", action="store_true", help="新建场景：身份标识必须完整")
    args = ap.parse_args()

    p = Path(args.path)
    if not p.exists():
        print(f"文件不存在：{p}")
        return 1

    text = p.read_text(encoding="utf-8")
    report = Report()

    mode = "更新" if args.update else ("新建" if args.new else "通用")
    print(f"复核 {p.name}（{mode}）")
    print(f"大小 {len(text):,} 字符")

    meta = read_meta(text)
    check_identity(meta, report, mode)
    check_template_leftovers(text, report)

    # checklist-title 与 META.title 一致性
    data = read_script_data(text)
    if meta.get("checklist-title") and data.get("meta_title"):
        if meta["checklist-title"] != data["meta_title"]:
            report.warn(
                "checklist-title 与 META.title 不一致：\n"
                f"    meta: {meta['checklist-title']}\n"
                f"    META: {data['meta_title']}"
            )

    check_items(data, report)
    check_duplicate_titles(data.get("items") or [], report)
    check_multi_checklist_safety(text, report)
    check_offline(text, report)
    check_cross_origin(text, report)

    if args.update:
        old = Path(args.update)
        if not old.exists():
            report.error(f"--update 指定的原清单不存在：{old}")
        else:
            check_update_mode(text, old.read_text(encoding="utf-8"), report)

    report.dump()

    print()
    if report.errors:
        print(f"复核未通过：{len(report.errors)} 个错误，{len(report.warnings)} 个警告")
        print("修完错误后再交付。")
        return 1
    if report.warnings:
        print(f"复核通过，但有 {len(report.warnings)} 个警告需要确认。")
        return 2
    print("复核通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
