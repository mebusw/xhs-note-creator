#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小红书笔记合规自检：站外引流词 + 链接 + 字数 + 标题长度。

小红书对站外引流零容忍：正文 / 卡片文字 / 标题 / 话题里出现其他平台名称
或导流话术，会被判定为导流并直接限流（不通知，笔记沉底）。一个都不能有。

用法:
    python3 scripts/check_xhs.py 笔记正文.md            # 检查笔记（标题+正文+话题）
    python3 scripts/check_xhs.py --card 卡片.md          # 检查卡片源文件（含 YAML 标题）
    python3 scripts/check_xhs.py --json 笔记正文.md      # 机器可读输出
    python3 scripts/check_xhs.py --strict 笔记正文.md     # 有命中则退出码 1（可接 CI）

退出码: 0 = 通过；1 = 有命中（--strict）；2 = 用法错误
"""

from __future__ import print_function

import argparse
import io
import json
import os
import re
import sys

# ── 其他平台名称（含中英文与常见变体）──────────────────────────────
PLATFORM_WORDS = [
    "微信", "公众号", "视频号", "朋友圈", "微信号", "公众号长文", "公众号后台", "微信群",
    "抖音", "快手", "知乎", "微博", "B站", "b站", "哔哩哔哩", "今日头条", "头条号",
    "西瓜视频", "知识星球", "小鹅通", "得到", "喜马拉雅", "网易云音乐", "简书", "知乎盐选",
    "QQ", "qq群", "vx", "威信", "微商", "企业微信", "飞书", "钉钉", "淘宝", "闲鱼",
    "wechat", "weixin", "wechat official", "official account", "douyin", "tiktok",
    "zhihu", "weibo", "bilibili", "kuaishou", "xiaohongshu link",
]

# ── 导流话术 ────────────────────────────────────────────────────
REFERRAL_WORDS = [
    "见公众号", "见长文", "完整版", "完整全文", "完整篇", "全文见", "全文在", "全文可",
    "详细版", "完整版在", "更多内容见", "更多详见", "更多在", "下集", "下篇更", "见下篇",
    "见下集", "见文末", "文末有", "详见", "详情见", "主页", "个人主页", "首页链接",
    "私信我", "私信领取", "私信获取", "加群", "进群", "拉群", "扫码", "二维码", "长按",
    "复制链接", "点击链接", "戳链接", "戳我", "链接在", "入口在", "关注我", "关注+",
    "关注公众号", "领取", "领资料", "免费领", "回复关键词", "扣1", "扣 1", "加我微信",
    "加微信", "vx我", "扫码领", "戳链接领", "自取", "跳转", "跳转链接",
]

# ── 外部链接 / 联系方式 ──────────────────────────────────────────
URL_RE = re.compile(r"https?://|www\.[a-z0-9\-]+\.[a-z]{2,}", re.I)
CONTACT_RE = re.compile(r"1[3-9]\d{9}|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", re.I)

# 中文引号内的内容也照样是内容，不豁免


def load(path):
    with io.open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def split_note(text):
    """笔记文件：首行 `标题：xxx`，其余为正文（含话题）。"""
    title, body = "", text
    m = re.match(r"^\s*标题[:：]\s*(.+?)\s*\n", text)
    if m:
        title = m.group(1)
        body = text[m.end():]
    return title, body


def yaml_fields(text):
    out = {}
    m = re.match(r"\A---\s*\n(.*?)\n---\s*\n", text, re.S)
    if not m:
        return out
    for line in m.group(1).split("\n"):
        if ":" in line:
            k, v = line.split(":", 1)
            v = v.strip().strip('"').strip("'")
            out[k.strip()] = v
    return out


def scan(text, fields):
    """fields: [(字段名, 内容)] → [{字段, 词, 行号}]"""
    hits = []
    for name, content in fields:
        for lineno, line in enumerate(content.split("\n"), 1):
            for word in PLATFORM_WORDS:
                if word in line:
                    hits.append({"field": name, "word": word, "kind": "平台名", "line": lineno,
                                 "context": line.strip()[:60]})
            for word in REFERRAL_WORDS:
                if word in line:
                    hits.append({"field": name, "word": word, "kind": "导流话术", "line": lineno,
                                 "context": line.strip()[:60]})
            m = URL_RE.search(line)
            if m:
                hits.append({"field": name, "word": m.group(0), "kind": "外部链接", "line": lineno,
                             "context": line.strip()[:60]})
            m = CONTACT_RE.search(line)
            if m:
                hits.append({"field": name, "word": m.group(0), "kind": "联系方式", "line": lineno,
                             "context": line.strip()[:60]})
    return hits


def check_note(path, text):
    title, body = split_note(text)
    body_no_tags = re.sub(r"[#＃][^\s#＃]+", "", body)
    hits = scan(text, [("标题", title), ("正文", body)])
    issues = []
    if len(title) > 20:
        issues.append("标题 %d 字，超过 20 字上限" % len(title))
    if len(body.strip()) > 1000:
        issues.append("正文 %d 字，超过 1000 字上限" % len(body.strip()))
    return hits, issues, {"title_len": len(title), "body_len": len(body.strip()),
                           "body_without_tags_len": len(body_no_tags.strip())}


def check_card(path, text):
    meta = yaml_fields(text)
    hits = scan(text, [("卡片正文", text)])
    if meta.get("title"):
        hits += scan(meta["title"], [("封面标题", meta["title"])])
    if meta.get("subtitle"):
        hits += scan(meta["subtitle"], [("封面副标题", meta["subtitle"])])
    issues = []
    if len(meta.get("title", "")) > 15:
        issues.append("封面标题 %d 字，超过 15 字" % len(meta["title"]))
    if len(meta.get("subtitle", "")) > 15:
        issues.append("封面副标题 %d 字，超过 15 字" % len(meta["subtitle"]))
    if not meta:
        issues.append("缺少 YAML 头部（emoji / title / subtitle）")
    return hits, issues, meta


def main():
    ap = argparse.ArgumentParser(description="小红书笔记合规自检")
    ap.add_argument("files", nargs="+", help="要检查的文件")
    ap.add_argument("--card", action="store_true", help="按卡片源文件检查（含 YAML 头部）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--strict", action="store_true", help="有命中时退出码为 1")
    args = ap.parse_args()

    total_hits, total_issues, summary = [], [], []
    for path in args.files:
        if not os.path.exists(path):
            print("文件不存在：%s" % path, file=sys.stderr)
            return 2
        text = load(path)
        if args.card:
            hits, issues, meta = check_card(path, text)
            summary.append({"file": path, "type": "card", "meta": meta})
        else:
            hits, issues, meta = check_note(path, text)
            summary.append({"file": path, "type": "note", **meta})
        total_hits += hits
        total_issues += issues

    if args.json:
        print(json.dumps({"hits": total_hits, "issues": total_issues, "summary": summary},
                         ensure_ascii=False, indent=2))
        return 1 if (args.strict and (total_hits or total_issues)) else 0

    for s in summary:
        if s["type"] == "note":
            print("── %s" % s["file"])
            print("   标题 %d 字｜正文 %d 字｜去话题标签 %d 字（上限 1000）"
                  % (s["title_len"], s["body_len"], s["body_without_tags_len"]))
        else:
            print("── %s" % s["file"])

    if total_issues:
        print("\n【字数/结构问题】")
        for i in total_issues:
            print("  ✗ %s" % i)

    if total_hits:
        print("\n【站外引流命中】共 %d 处 —— 一律必须改掉" % len(total_hits))
        seen = set()
        for h in total_hits:
            key = (h["file"] if "file" in h else "", h["field"], h["word"], h["line"])
            if key in seen:
                continue
            seen.add(key)
            print("  ✗ [%s] %s（%s）  第 %d 行：%s"
                  % (h["field"], h["word"], h["kind"], h["line"], h["context"]))
        print("\n  替代做法：把最完整的版本直接放进本篇；站内引导用「评论区置顶 / 合集 / 同系列第 N 篇」。")
    else:
        print("\n✅ 未发现站外引流词、外部链接或联系方式。")

    return 1 if (args.strict and (total_hits or total_issues)) else 0


if __name__ == "__main__":
    sys.exit(main())
