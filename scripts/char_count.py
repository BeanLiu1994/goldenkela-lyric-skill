#!/usr/bin/env python3
"""
中文字数统计工具 - 用于金坷垃歌词改编时的字数对齐与节奏验证。

用法:
    python char_count.py "一句歌词"                  # 统计单句字数
    python char_count.py --file lyrics.txt           # 统计文件每行字数
    python char_count.py --file lyrics.txt --weighted # 实字数/总字数模式
    python char_count.py --file lyrics.txt --weighted --verbose  # 标注虚字位置
    python char_count.py --file lyrics.txt --json    # JSON格式输出

普通模式输出:
    每行: [字数] 原文

加权模式输出:
    每行: [实字数/总字数] 原文
    --verbose 时额外显示虚字标记行

字数规则:
    - 汉字/中文标点算 1 字
    - 英文单词（连续字母）整体算 1 字
    - 连续数字整体算 1 字
    - 空白和ASCII标点不计

实字/虚字规则（加权模式）:
    - 虚字 = 在演唱中几乎不占实拍的轻声/功能字（的、了、着、吧、吗、呢、啊…）
    - 实字 = 有实质含义、演唱中占有清晰节拍的字
    - 改编时应在虚字位置保留虚字，避免用实词挤占虚拍
"""

import sys
import json
import re
import argparse
from typing import Optional

# ── 虚字集合 ──────────────────────────────────────────────
# 这些字在演唱中通常轻声滑过，不占独立实拍

# 绝对轻字：在任何上下文中都几乎不占拍
LIGHT_CHARS: set[str] = {
    # 语气助词
    '吧', '吗', '呢', '啊', '呀', '嘛', '哦', '啦', '哟', '呗',
    '哩', '呐', '哇', '哎', '唉', '哈', '呵', '嗯', '咳', '喂',
    '嗨', '嚯', '嘻', '噢', '呃', '咚', '哒', '咚', '嘞',
    # 结构助词
    '的', '地', '得',
    # 动态助词（句尾/动词后）
    '了', '着', '过',
}

# 弱字：通常轻读，但在强调或特定旋律中可能占拍
WEAK_CHARS: set[str] = {
    # 轻读副词
    '就', '才', '都', '也', '还', '又', '再', '只', '不', '没',
    # 程度副词
    '很', '太', '更', '挺', '最', '可', '蛮',
    # 介词
    '在', '把', '被', '让', '给', '从', '对', '向', '往', '到', '为', '跟',
    '于', '以', '当', '按', '照', '凭', '据', '靠', '沿', '顺', '朝',
    # 连词
    '和', '与', '而', '且', '但', '却', '虽', '或', '并', '及', '则',
    # 代词（虚化时）
    '这', '那', '哪', '什', '么', '怎', '们', '其', '之', '所', '各', '每',
    '它', '她', '他', '你', '我', '您', '咱',
    # 能愿动词（轻读时）
    '会', '能', '要', '想', '敢', '肯', '愿',
    # 其他常用虚字
    '来', '去', '上', '下', '出', '进', '回', '过', '起', '开',  # 趋向补语
    '一', '两', '几',  # 虚化数词（"看一看"中的"一"）
    '被',  # 被动标记（与介词重复但保留）
    '着',  # 进行体标记（与动态助词重复但保留）
}

# 合并虚字集
ALL_WEAK = LIGHT_CHARS | WEAK_CHARS


def is_weak_char(ch: str, prev_ch: Optional[str] = None,
                 next_ch: Optional[str] = None) -> int:
    """
    判断一个汉字是否为虚字。
    返回: 0=实字, 1=弱字(WEAK), 2=轻字(LIGHT)
    """
    if ch not in ALL_WEAK:
        return 0
    if ch in LIGHT_CHARS:
        return 2  # 轻字
    return 1  # 弱字


def count_chars(text: str) -> int:
    """
    统计总字数。
    - 汉字/中文标点算 1 字
    - 英文单词（连续字母）整体算 1 字
    - 连续数字整体算 1 字
    - 空白和ASCII标点不计
    """
    text = text.strip()
    count = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if '一' <= ch <= '鿿' or '　' <= ch <= '〿' or '＀' <= ch <= '￯':
            count += 1
            i += 1
        elif ch.isalpha():
            while i < len(text) and text[i].isalpha():
                i += 1
            count += 1
        elif ch.isdigit():
            while i < len(text) and text[i].isdigit():
                i += 1
            count += 1
        else:
            i += 1
    return count


def analyze_weighted(text: str) -> tuple[int, int, list[tuple[str, int]]]:
    """
    加权分析一行文本。
    返回: (实字数, 总字数, [(字符, 权重类型), ...])
          权重类型: 0=实, 1=弱, 2=轻
    """
    text = text.strip()
    total = 0
    stressed = 0
    tokens: list[tuple[str, int]] = []

    i = 0
    while i < len(text):
        ch = text[i]
        # 汉字
        if '一' <= ch <= '鿿' or '　' <= ch <= '〿' or '＀' <= ch <= '￯':
            w = is_weak_char(ch)
            total += 1
            if w == 0:
                stressed += 1
            tokens.append((ch, w))
            i += 1
        # 英文字母序列
        elif ch.isalpha():
            buf = []
            while i < len(text) and text[i].isalpha():
                buf.append(text[i])
                i += 1
            word = ''.join(buf)
            total += 1
            stressed += 1  # 英文单词一律算实字
            tokens.append((word, 0))
        # 连续数字
        elif ch.isdigit():
            buf = []
            while i < len(text) and text[i].isdigit():
                buf.append(text[i])
                i += 1
            num = ''.join(buf)
            total += 1
            stressed += 1  # 数字一律算实字
            tokens.append((num, 0))
        else:
            # 空白和ASCII标点 → 跳过
            i += 1

    return stressed, total, tokens


def count_lines(text: str) -> list[tuple[int, str]]:
    """统计每行字数，返回 [(字数, 原文), ...]"""
    lines = text.strip().split('\n')
    results = []
    for line in lines:
        stripped = line.strip()
        if stripped:
            results.append((count_chars(stripped), stripped))
    return results


def analyze_lines(text: str) -> list[dict]:
    """加权分析每行，返回详细信息列表"""
    lines = text.strip().split('\n')
    results = []
    for line in lines:
        stripped = line.strip()
        if stripped:
            stressed, total, tokens = analyze_weighted(stripped)
            results.append({
                'stressed': stressed,
                'total': total,
                'text': stripped,
                'tokens': tokens,
            })
    return results


def format_token_mark(tokens: list[tuple[str, int]]) -> str:
    """生成虚字标记行: ·=实, -=弱, ~=轻"""
    marks = []
    for tok, w in tokens:
        if w == 0:
            marks.append('·')
        elif w == 1:
            marks.append('-')
        else:  # w == 2
            marks.append('~')
    return ''.join(marks)


def main():
    parser = argparse.ArgumentParser(
        description='中文字数统计工具 - 金坷垃歌词改编辅助',
    )
    parser.add_argument('text', nargs='?', default=None, help='要统计的文本')
    parser.add_argument('--file', '-f', default=None, help='从文件读取')
    parser.add_argument('--json', '-j', action='store_true', help='JSON格式输出')
    parser.add_argument('--weighted', '-w', action='store_true',
                        help='加权模式：显示[实字数/总字数]，区分演唱时虚字不占拍的问题')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='（与 --weighted 配合）在原文下方显示虚字标记行')

    args = parser.parse_args()

    if args.file:
        with open(args.file, 'r', encoding='utf-8') as f:
            text = f.read()
    elif args.text:
        text = args.text
    else:
        text = sys.stdin.read()

    if args.weighted:
        analyzed = analyze_lines(text)

        if args.json:
            output = [{
                'stressed': a['stressed'],
                'total': a['total'],
                'text': a['text'],
                'weak_positions': [
                    {'char': tok, 'weight': w}
                    for tok, w in a['tokens'] if w > 0
                ],
            } for a in analyzed]
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            if len(analyzed) == 1 and not args.file:
                a = analyzed[0]
                print(a['stressed'])
            else:
                max_s = max(a['stressed'] for a in analyzed)
                max_t = max(a['total'] for a in analyzed)
                s_width = len(str(max_s))
                t_width = len(str(max_t))
                for a in analyzed:
                    print(f"[{a['stressed']:>{s_width}}/{a['total']:<{t_width}}] {a['text']}")
                    if args.verbose:
                        mark = format_token_mark(a['tokens'])
                        indent = s_width + t_width + 4  # [  /  ] + spaces
                        print(' ' * indent + mark)
    else:
        results = count_lines(text)

        if args.json:
            output = [
                {'count': c, 'text': t}
                for c, t in results
            ]
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            if len(results) == 1 and not args.file:
                print(results[0][0])
            else:
                max_count = max(c for c, _ in results) if results else 0
                width = len(str(max_count))
                for count, line_text in results:
                    print(f"[{count:>{width}}] {line_text}")


if __name__ == '__main__':
    main()
