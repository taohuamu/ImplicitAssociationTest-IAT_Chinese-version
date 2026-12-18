#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
内隐联想测验（IAT）中文版 · 配置驱动实现（依据 Greenwald et al., 2022 最佳实践）

用法：
    python run.py --check-only              只校验配置、打印试次分配与最佳实践核查，不弹窗口
    python run.py --id T001                 两格平衡施测（T=任务A在前，F=任务B在前）
    python run.py --id TL001                四格完全平衡（TL/TR/FL/FR：B1 顺序 × B2 左右侧）
    python run.py --id T001 --session 2     第 2 轮重复施测（B9 / C4 重测信度）
    python run.py --id T001 --seed 42       固定试次随机顺序，便于复现

设计原则：
    1. 实验内容全部来自 config.yaml，代码里不出现任何具体词语
    2. 配置有问题就在启动时停下并说明原因，不带着错误跑完实验
    3. 检查模式不依赖 PsychoPy，可以在没装图形库的机器上做配置校验
"""

import argparse
import csv
import datetime as _dt
import json
import math
import os
import platform
import random
import re
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_LAYOUT = 'std7'

# 试次类型：1/2 为两个概念（目标类别），3/4 为两个属性类别
T_CONCEPT_1, T_CONCEPT_2, T_ATTR_1, T_ATTR_2 = 1, 2, 3, 4
TYPE_NAMES = {
    T_CONCEPT_1: 'concept_1',
    T_CONCEPT_2: 'concept_2',
    T_ATTR_1: 'attribute_1',
    T_ATTR_2: 'attribute_2',
}

SIDES = ('left', 'right')

# 区块序号的中文写法，供 {SECTION} 占位符使用
NUM_CN = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十']

# 中文字体候选（主字体：无衬线黑体类；区分字体：楷体/仿宋/宋体类，用于推荐 A9）
CJK_FONTS_WIN = [
    ('Microsoft YaHei', ('msyh.ttc', 'msyhbd.ttc')),
    ('SimHei', ('simhei.ttf',)),
]
CJK_ALT_FONTS_WIN = [
    ('KaiTi', ('simkai.ttf',)),
    ('FangSong', ('simfang.ttf',)),
    ('SimSun', ('simsun.ttc', 'simsun.ttf')),
]
CJK_FONTS_MAC = [
    ('PingFang SC', '/System/Library/Fonts/PingFang.ttc'),
    ('Hiragino Sans GB', '/System/Library/Fonts/Hiragino Sans GB.ttc'),
]
CJK_ALT_FONTS_MAC = [
    ('Kaiti SC', '/System/Library/Fonts/Supplemental/Kaiti.ttc'),
    ('Songti SC', '/System/Library/Fonts/Supplemental/Songti.ttc'),
]

# 默认视觉样式（Greenwald et al., 2022 推荐 A9：同轴标签与刺激词同色同字体）
DEFAULT_STYLE = {
    'label_layout': 'split',      # split = 目标居上、属性居下（四隅对称）；top = 经典顶部堆叠
    'show_key_hints': False,      # 是否在试次画面显示按键提示（默认关闭，仅呈现类别）
    'show_frames': False,         # 是否给类别标签加极简边框卡片（默认关闭，保持界面纯净）
    'concept_color': '#FFFFFF',
    'concept_font': 'auto',
    'attribute_color': '#FFE047', # 明亮柠檬黄（黑底对比度 15.8:1，醒目、无红绿效价与色盲混淆）
    'attribute_font': 'auto_alt',
    'connector_color': '#AAAAAA',
    'error_color': '#FF2222',
    'label_height': 0.09,
    'stim_height': 0.135,
    'error_height': 0.19,
}

VALID_LABEL_LAYOUTS = ('split', 'top')

# 常见否定前缀，用于在 --check-only 中给出 A5 提示（非阻断）
NEGATION_PREFIXES = ('不', '非', '无', '未', '没', '否')


# ---------------------------------------------------------------------------
# 区块布局
#   plan : [(试次类型, 该类型试次数), ...]
#   phase: first = 概念处于初始侧；second = 概念左右互换侧
#   score: 是否进入 D 分数计算
# ---------------------------------------------------------------------------
LAYOUTS = {
    # 标准七区块（Greenwald et al., 2022 附录 A，每类 5 词）：
    # 目标词在前（B5）、组块 5 为 30 试次，合计 20+20+20+40+30+20+40 = 190 试次
    'std7': [
        dict(no=1, kind='concept', phase='first', instr='b1', score=False,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10)]),
        dict(no=2, kind='attribute', phase='first', instr='b2', score=False,
             plan=[(T_ATTR_1, 10), (T_ATTR_2, 10)]),
        dict(no=3, kind='combined', phase='first', instr='b3', score=True,
             plan=[(T_CONCEPT_1, 5), (T_CONCEPT_2, 5), (T_ATTR_1, 5), (T_ATTR_2, 5)]),
        dict(no=4, kind='combined', phase='first', instr='b4', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
        dict(no=5, kind='concept', phase='second', instr='b5', score=False,
             plan=[(T_CONCEPT_1, 15), (T_CONCEPT_2, 15)]),
        dict(no=6, kind='combined', phase='second', instr='b6', score=True,
             plan=[(T_CONCEPT_1, 5), (T_CONCEPT_2, 5), (T_ATTR_1, 5), (T_ATTR_2, 5)]),
        dict(no=7, kind='combined', phase='second', instr='b7', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
    ],
    # 标准七区块（Greenwald et al., 2022 附录 A，每类 4 词）：
    # 16/16/24/40/24/24/40 = 184 试次（联合任务 24+40=64=4×4n，各样例在联合任务内严格等频）
    'std7_4item': [
        dict(no=1, kind='concept', phase='first', instr='b1', score=False,
             plan=[(T_CONCEPT_1, 8), (T_CONCEPT_2, 8)]),
        dict(no=2, kind='attribute', phase='first', instr='b2', score=False,
             plan=[(T_ATTR_1, 8), (T_ATTR_2, 8)]),
        dict(no=3, kind='combined', phase='first', instr='b3', score=True,
             plan=[(T_CONCEPT_1, 6), (T_CONCEPT_2, 6), (T_ATTR_1, 6), (T_ATTR_2, 6)]),
        dict(no=4, kind='combined', phase='first', instr='b4', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
        dict(no=5, kind='concept', phase='second', instr='b5', score=False,
             plan=[(T_CONCEPT_1, 12), (T_CONCEPT_2, 12)]),
        dict(no=6, kind='combined', phase='second', instr='b6', score=True,
             plan=[(T_CONCEPT_1, 6), (T_CONCEPT_2, 6), (T_ATTR_1, 6), (T_ATTR_2, 6)]),
        dict(no=7, kind='combined', phase='second', instr='b7', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
    ],
    # 标准七区块（Greenwald et al., 2022 附录 A，每类 6 词）：
    # 12/12/24/48/24/24/48 = 192 试次（每区块均为 2n 或 4n 整数倍）
    'std7_6item': [
        dict(no=1, kind='concept', phase='first', instr='b1', score=False,
             plan=[(T_CONCEPT_1, 6), (T_CONCEPT_2, 6)]),
        dict(no=2, kind='attribute', phase='first', instr='b2', score=False,
             plan=[(T_ATTR_1, 6), (T_ATTR_2, 6)]),
        dict(no=3, kind='combined', phase='first', instr='b3', score=True,
             plan=[(T_CONCEPT_1, 6), (T_CONCEPT_2, 6), (T_ATTR_1, 6), (T_ATTR_2, 6)]),
        dict(no=4, kind='combined', phase='first', instr='b4', score=True,
             plan=[(T_CONCEPT_1, 12), (T_CONCEPT_2, 12), (T_ATTR_1, 12), (T_ATTR_2, 12)]),
        dict(no=5, kind='concept', phase='second', instr='b5', score=False,
             plan=[(T_CONCEPT_1, 12), (T_CONCEPT_2, 12)]),
        dict(no=6, kind='combined', phase='second', instr='b6', score=True,
             plan=[(T_CONCEPT_1, 6), (T_CONCEPT_2, 6), (T_ATTR_1, 6), (T_ATTR_2, 6)]),
        dict(no=7, kind='combined', phase='second', instr='b7', score=True,
             plan=[(T_CONCEPT_1, 12), (T_CONCEPT_2, 12), (T_ATTR_1, 12), (T_ATTR_2, 12)]),
    ],
    'nosek7': [
        dict(no=1, kind='concept', phase='first', instr='b1', score=False,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10)]),
        dict(no=2, kind='attribute', phase='first', instr='b2', score=False,
             plan=[(T_ATTR_1, 10), (T_ATTR_2, 10)]),
        dict(no=3, kind='combined', phase='first', instr='b3', score=True,
             plan=[(T_CONCEPT_1, 5), (T_CONCEPT_2, 5), (T_ATTR_1, 5), (T_ATTR_2, 5)]),
        dict(no=4, kind='combined', phase='first', instr='b4', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
        dict(no=5, kind='concept', phase='second', instr='b5', score=False,
             plan=[(T_CONCEPT_1, 20), (T_CONCEPT_2, 20)]),
        dict(no=6, kind='combined', phase='second', instr='b6', score=True,
             plan=[(T_CONCEPT_1, 5), (T_CONCEPT_2, 5), (T_ATTR_1, 5), (T_ATTR_2, 5)]),
        dict(no=7, kind='combined', phase='second', instr='b7', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
    ],
    # 中科院心理所（蔡华俭研究组）公开的花-虫 IAT 区组设计：
    # 1 属性词 20 / 2 目标词 20 / 3 联合练习 20 / 4 联合正式 40
    # 5 相反目标词 20 / 6 相反联合练习 20 / 7 相反联合正式 40，合计 180 试次
    'cas7': [
        dict(no=1, kind='attribute', phase='first', instr='b2', score=False,
             plan=[(T_ATTR_1, 10), (T_ATTR_2, 10)]),
        dict(no=2, kind='concept', phase='first', instr='b1', score=False,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10)]),
        dict(no=3, kind='combined', phase='first', instr='b3', score=True,
             plan=[(T_CONCEPT_1, 5), (T_CONCEPT_2, 5), (T_ATTR_1, 5), (T_ATTR_2, 5)]),
        dict(no=4, kind='combined', phase='first', instr='b4', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
        dict(no=5, kind='concept', phase='second', instr='b5', score=False,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10)]),
        dict(no=6, kind='combined', phase='second', instr='b6', score=True,
             plan=[(T_CONCEPT_1, 5), (T_CONCEPT_2, 5), (T_ATTR_1, 5), (T_ATTR_2, 5)]),
        dict(no=7, kind='combined', phase='second', instr='b7', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
    ],
    'greenwald5': [
        dict(no=1, kind='attribute', phase='first', instr='b2', score=False,
             plan=[(T_ATTR_1, 10), (T_ATTR_2, 10)]),
        dict(no=2, kind='concept', phase='first', instr='b1', score=False,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10)]),
        dict(no=3, kind='combined', phase='first', instr='b3', score=True,
             plan=[(T_CONCEPT_1, 5), (T_CONCEPT_2, 5), (T_ATTR_1, 5), (T_ATTR_2, 5)]),
        dict(no=4, kind='concept', phase='second', instr='b5', score=False,
             plan=[(T_CONCEPT_1, 20), (T_CONCEPT_2, 20)]),
        dict(no=5, kind='combined', phase='second', instr='b7', score=True,
             plan=[(T_CONCEPT_1, 10), (T_CONCEPT_2, 10), (T_ATTR_1, 10), (T_ATTR_2, 10)]),
    ],
}

VALID_LAYOUTS = tuple(list(LAYOUTS.keys()) + ['pilot2'])


def get_layout_specs(cfg):
    """返回当前配置对应的区块规格列表；pilot2 按候选词数量动态计算试次数（推荐 A8）。"""
    exp = cfg.get('experiment') or {}
    layout = exp.get('layout', DEFAULT_LAYOUT)
    if layout == 'pilot2':
        raw_reps = exp.get('pilot_reps')
        reps = 2 if raw_reps is None else int(raw_reps)
        concepts = cfg.get('concepts') or []
        attributes = cfg.get('attributes') or []
        n_c1 = len((concepts[0].get('exemplars') or [])) * reps if len(concepts) >= 1 else 0
        n_c2 = len((concepts[1].get('exemplars') or [])) * reps if len(concepts) >= 2 else 0
        n_a1 = len((attributes[0].get('exemplars') or [])) * reps if len(attributes) >= 1 else 0
        n_a2 = len((attributes[1].get('exemplars') or [])) * reps if len(attributes) >= 2 else 0
        return [
            dict(no=1, kind='concept', phase='first', instr='b1', score=False,
                 plan=[(T_CONCEPT_1, n_c1), (T_CONCEPT_2, n_c2)]),
            dict(no=2, kind='attribute', phase='first', instr='b2', score=False,
                 plan=[(T_ATTR_1, n_a1), (T_ATTR_2, n_a2)]),
        ]
    return LAYOUTS[layout]


# ---------------------------------------------------------------------------
# 颜色与字体解析（兼容 PsychoPy 2021–2026 的 colorSpace='rgb'）
# ---------------------------------------------------------------------------
def parse_color(val):
    """把 #RGB / #RRGGBB / 颜色名 / [-1,1] 三元组统一转为 PsychoPy rgb 参数。"""
    if isinstance(val, (list, tuple)):
        if len(val) != 3 or any(isinstance(x, bool) for x in val):
            raise ValueError("颜色列表必须正好 3 个数值，当前为 %r" % (val,))
        try:
            nums = [float(x) for x in val]
        except (TypeError, ValueError):
            raise ValueError("颜色列表必须正好 3 个数值，当前为 %r" % (val,))
        if any(not math.isfinite(x) or x < -1.0 or x > 1.0 for x in nums):
            raise ValueError("PsychoPy rgb 三元组每个分量必须是 [-1, 1] 内的有限数值，当前为 %r" % (val,))
        return nums
    if isinstance(val, str):
        s = val.strip()
        if not s:
            raise ValueError("颜色不能为空字符串")
        if s.startswith('#'):
            hex_part = s[1:]
            if len(hex_part) == 3 and re.fullmatch(r'[0-9a-fA-F]{3}', hex_part):
                hex_part = ''.join(ch * 2 for ch in hex_part)
            if len(hex_part) != 6 or not re.fullmatch(r'[0-9a-fA-F]{6}', hex_part):
                raise ValueError("十六进制颜色格式错误：%r（应为 #RGB 或 #RRGGBB）" % val)
            r = int(hex_part[0:2], 16)
            g = int(hex_part[2:4], 16)
            b = int(hex_part[4:6], 16)
            return [round(r / 127.5 - 1.0, 4),
                    round(g / 127.5 - 1.0, 4),
                    round(b / 127.5 - 1.0, 4)]
        return s
    raise ValueError("不支持的颜色格式：%r" % (val,))


def pick_cjk_font(preferred, fallback_base=None):
    """解析中文字体：auto 选无衬线主字体；auto_alt 选区分字形（楷体/仿宋/宋体）。"""
    pref_str = '' if preferred is None else str(preferred).strip()
    low = pref_str.lower()

    if low == 'auto_alt':
        if sys.platform.startswith('win'):
            root = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
            for name, files in CJK_ALT_FONTS_WIN:
                if any(os.path.exists(os.path.join(root, f)) for f in files):
                    return name
        elif sys.platform == 'darwin':
            for name, path in CJK_ALT_FONTS_MAC:
                if os.path.exists(path):
                    return name
        else:
            return 'Noto Serif CJK SC'
        return pick_cjk_font(fallback_base or 'auto')

    if pref_str and low != 'auto':
        return pref_str

    if fallback_base and str(fallback_base).strip().lower() not in ('', 'auto', 'auto_alt'):
        return str(fallback_base).strip()

    if sys.platform.startswith('win'):
        root = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
        for name, files in CJK_FONTS_WIN:
            if any(os.path.exists(os.path.join(root, f)) for f in files):
                return name
        return 'Microsoft YaHei'
    if sys.platform == 'darwin':
        for name, path in CJK_FONTS_MAC:
            if os.path.exists(path):
                return name
        return 'PingFang SC'
    return 'Noto Sans CJK SC'


def resolve_style(cfg):
    """合并 config.yaml 中的 style 段与默认值，返回可直接用于绘制和日志记录的字典。"""
    exp = cfg.get('experiment') or {}
    base_font_cfg = exp.get('font', 'auto')
    raw = dict(DEFAULT_STYLE)
    user_style = cfg.get('style') or {}
    for k in raw:
        if k in user_style and user_style[k] is not None:
            raw[k] = user_style[k]

    ui_font = pick_cjk_font(base_font_cfg)
    concept_font = pick_cjk_font(raw['concept_font'], fallback_base=base_font_cfg)
    attribute_font = pick_cjk_font(raw['attribute_font'], fallback_base=base_font_cfg)

    return {
        'label_layout': str(raw['label_layout']).strip().lower(),
        'show_key_hints': bool(raw['show_key_hints']),
        'show_frames': bool(raw['show_frames']),
        'ui_font': ui_font,
        'concept_font': concept_font,
        'attribute_font': attribute_font,
        'concept_color_raw': raw['concept_color'],
        'attribute_color_raw': raw['attribute_color'],
        'connector_color_raw': raw['connector_color'],
        'error_color_raw': raw['error_color'],
        'concept_rgb': parse_color(raw['concept_color']),
        'attribute_rgb': parse_color(raw['attribute_color']),
        'connector_rgb': parse_color(raw['connector_color']),
        'error_rgb': parse_color(raw['error_color']),
        'label_height': float(raw['label_height']),
        'stim_height': float(raw['stim_height']),
        'error_height': float(raw['error_height']),
    }


# ---------------------------------------------------------------------------
# 配置读取与校验
# ---------------------------------------------------------------------------
def load_config(path):
    try:
        import yaml
    except ImportError:
        sys.exit("缺少 PyYAML。请先运行：\n    python -m pip install pyyaml")
    if not os.path.exists(path):
        sys.exit("找不到配置文件：%s" % path)
    # utf-8-sig 兼容两种情况：记事本保存时可能加上 BOM，也可能不加
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            cfg = yaml.safe_load(f)
    except yaml.YAMLError as e:
        mark = getattr(e, 'problem_mark', None)
        loc = "（第 %d 行第 %d 列附近）" % (mark.line + 1, mark.column + 1) if mark else ""
        sys.exit("配置文件 YAML 语法错误%s：%s\n请检查缩进、冒号后的空格以及方括号/引号是否配对。"
                 % (loc, getattr(e, 'problem', str(e))))
    if not isinstance(cfg, dict):
        sys.exit("配置文件格式错误：顶层应当是一个映射（key: value）。")
    return cfg


def _flip(side):
    return 'left' if side == 'right' else 'right'


def _compat_attr_for_c1(cfg):
    """返回配置中与 concepts[0] 位于同一侧的属性类型（即任务 A / 相容配对）。"""
    if cfg['concepts'][0]['side'] == cfg['attributes'][0]['side']:
        return T_ATTR_1
    return T_ATTR_2


def pairing_description(cfg):
    """返回任务 A（正 D 方向）与任务 B（负 D 方向）的中文语义说明。"""
    c1, c2 = cfg['concepts'][0]['name'], cfg['concepts'][1]['name']
    if _compat_attr_for_c1(cfg) == T_ATTR_1:
        a_comp, a_inc = cfg['attributes'][0]['name'], cfg['attributes'][1]['name']
    else:
        a_comp, a_inc = cfg['attributes'][1]['name'], cfg['attributes'][0]['name']
    task_a = "%s+%s / %s+%s" % (c1, a_comp, c2, a_inc)
    task_b = "%s+%s / %s+%s" % (c1, a_inc, c2, a_comp)
    return task_a, task_b


def _to_finite_float(val):
    """转为有限浮点数；布尔值、NaN、Inf 或不可转换对象均抛出 ValueError。"""
    if isinstance(val, bool) or val is None:
        raise ValueError("不是数字")
    fv = float(val)
    if not math.isfinite(fv):
        raise ValueError("必须是有限数字")
    return fv


def validate(cfg):
    """返回错误列表；空列表表示配置可用。"""
    errs = []

    if not isinstance(cfg, dict):
        return ["配置文件顶层必须是一个映射（key: value）"]

    # 顶层段落结构校验，防止 YAML 缩进错误导致后续抛 AttributeError / TypeError
    dict_sections = ('experiment', 'window', 'keys', 'instructions',
                     'timing', 'style', 'scoring', 'error_handling')
    for sec in dict_sections:
        val = cfg.get(sec)
        if val is not None and not isinstance(val, dict):
            errs.append("%s 必须是一个映射（key: value），当前为 %s" % (sec, type(val).__name__))
    for sec in ('concepts', 'attributes'):
        val = cfg.get(sec)
        if val is not None and not isinstance(val, list):
            errs.append("%s 必须是一个列表（每项以 - 开头），当前为 %s" % (sec, type(val).__name__))
    if errs:
        return errs

    exp = cfg.get('experiment') or {}
    layout = exp.get('layout', DEFAULT_LAYOUT)
    if layout not in VALID_LAYOUTS:
        errs.append("experiment.layout 只能是 %s，当前为 %r"
                    % (' / '.join(VALID_LAYOUTS), layout))

    if 'pilot_reps' in exp and exp['pilot_reps'] is not None:
        raw_reps = exp['pilot_reps']
        try:
            fv = _to_finite_float(raw_reps)
            reps = int(fv)
            if reps < 1 or fv != reps:
                errs.append("experiment.pilot_reps 必须为正整数（>= 1），当前为 %r" % raw_reps)
        except (TypeError, ValueError):
            errs.append("experiment.pilot_reps 必须为正整数，当前为 %r" % raw_reps)

    win_cfg = cfg.get('window') or {}
    if 'background' in win_cfg and win_cfg['background'] is not None:
        try:
            parse_color(win_cfg['background'])
        except ValueError as e:
            errs.append("window.background 无效：%s" % e)
    if 'size' in win_cfg and win_cfg['size'] is not None:
        sz = win_cfg['size']
        if not isinstance(sz, (list, tuple)) or len(sz) != 2:
            errs.append("window.size 必须是包含 2 个正整数的列表（如 [1366, 768]），当前为 %r" % (sz,))
        else:
            try:
                fw, fh = _to_finite_float(sz[0]), _to_finite_float(sz[1])
                w_px, h_px = int(fw), int(fh)
                if w_px <= 0 or h_px <= 0 or fw != w_px or fh != h_px:
                    errs.append("window.size 宽高必须为正整数，当前为 %r" % (sz,))
            except (TypeError, ValueError):
                errs.append("window.size 必须是整数列表，当前为 %r" % (sz,))
    if 'screen' in win_cfg and win_cfg['screen'] is not None:
        sc = win_cfg['screen']
        try:
            fsc = _to_finite_float(sc)
            isc = int(fsc)
            if isc < 0 or fsc != isc:
                errs.append("window.screen 必须是非负整数，当前为 %r" % sc)
        except (TypeError, ValueError):
            errs.append("window.screen 必须是非负整数，当前为 %r" % sc)

    keys = cfg.get('keys') or {}
    kl, kr = keys.get('left'), keys.get('right')
    if kl is None or kr is None or str(kl).strip() == '' or str(kr).strip() == '':
        errs.append("keys.left 与 keys.right 都必须填写")
    elif str(kl).lower() == str(kr).lower():
        errs.append("keys.left 与 keys.right 不能是同一个键（当前都是 %r）" % kl)
    elif not re.fullmatch(r'[A-Za-z0-9]', str(kl)) or not re.fullmatch(r'[A-Za-z0-9]', str(kr)):
        errs.append("keys.left / keys.right 必须是单个英文字母或数字（如 e、i、f、j），当前为 %r / %r" % (kl, kr))

    concepts = cfg.get('concepts') or []
    attributes = cfg.get('attributes') or []
    if len(concepts) != 2:
        errs.append("concepts 必须正好是 2 个概念词，当前是 %d 个" % len(concepts))
    if len(attributes) != 2:
        errs.append("attributes 必须正好是 2 个属性词，当前是 %d 个" % len(attributes))
    if errs:
        return errs

    for group_name, group in (('concepts', concepts), ('attributes', attributes)):
        for i, item in enumerate(group):
            tag = "%s[%d]" % (group_name, i)
            if not isinstance(item, dict):
                errs.append("%s 格式错误，必须包含 name / side / exemplars" % tag)
                continue
            if not item.get('name'):
                errs.append("%s 缺少 name" % tag)
            if item.get('side') not in SIDES:
                errs.append("%s.side 必须是 left 或 right，当前为 %r" % (tag, item.get('side')))
            ex = item.get('exemplars')
            if not isinstance(ex, list) or not ex:
                errs.append("%s.exemplars 必须是非空词语列表（如 [词1, 词2, ...]）" % tag)
            elif len(set(map(str, ex))) != len(ex):
                errs.append("%s.exemplars 有重复词语" % tag)
            elif any(w is None or str(w).strip() == '' for w in ex):
                errs.append("%s.exemplars 里存在空字符串" % tag)

    if errs:
        return errs

    if concepts[0]['side'] == concepts[1]['side']:
        errs.append("两个概念词必须在不同侧（现在都在 %s 侧）" % concepts[0]['side'])
    if attributes[0]['side'] == attributes[1]['side']:
        errs.append("两个属性词必须在不同侧（现在都在 %s 侧）" % attributes[0]['side'])

    attr_sides = {a['side'] for a in attributes}
    for c in concepts:
        if c['side'] not in attr_sides:
            errs.append(
                "概念「%s」在 %s 侧，但没有属性也在这一侧，构不成相容配对。"
                "请检查 concepts 与 attributes 的 side 设置。"
                % (c['name'], '左' if c['side'] == 'left' else '右'))

    # 跨类别刺激词不能重复，否则存在归类歧义（A2）
    seen_words = {}
    for group_name, group in (('concepts', concepts), ('attributes', attributes)):
        for item in group:
            cat_name = item['name']
            for w in item.get('exemplars') or []:
                ws = str(w)
                if ws in seen_words and seen_words[ws] != cat_name:
                    errs.append("刺激词「%s」同时出现在「%s」和「%s」两个类别中，请去重"
                                % (ws, seen_words[ws], cat_name))
                else:
                    seen_words[ws] = cat_name

    specs = get_layout_specs(cfg)
    instr = cfg.get('instructions') or {}
    need = ['consent', 'thanks', 'instruction_common'] + [b['instr'] for b in specs]
    for key in need:
        if not instr.get(key):
            errs.append("instructions.%s 缺失或为空" % key)

    for key in need:
        tpl = instr.get(key)
        if not isinstance(tpl, str):
            continue
        if key in ('consent', 'thanks'):
            sample_vars = dict(L='左侧', R='右侧', KEY_L='E', KEY_R='I')
            allowed_hint = "{L} {R} {KEY_L} {KEY_R}"
        else:
            sample_vars = dict(L='左', R='右', KEY_L='E', KEY_R='I',
                               ERROR_RULE='按错了不用改。', COMMON='正文', SECTION='一')
            allowed_hint = "{L} {R} {KEY_L} {KEY_R} {ERROR_RULE} {COMMON} {SECTION}"
        try:
            tpl.format(**sample_vars)
        except (KeyError, IndexError, ValueError) as e:
            errs.append(
                "instructions.%s 里的花括号有问题（%s）。可用的占位符只有 %s；"
                "正文里要显示花括号请写成 {{ }}。" % (key, e, allowed_hint))

    timing = cfg.get('timing') or {}
    for key, minval in (('stim_delay', 0.0), ('rt_timeout', 0.0),
                        ('consent_min_time', 0.0), ('instruction_min_time', 0.0)):
        val = timing.get(key, 0)
        try:
            val = _to_finite_float(val)
        except (TypeError, ValueError):
            errs.append("timing.%s 必须是有限数字，当前为 %r" % (key, val))
            continue
        if val < minval:
            errs.append("timing.%s 不能小于 %g，当前为 %g" % (key, minval, val))

    # 视觉样式校验（A9）
    style = cfg.get('style') or {}
    if 'label_layout' in style and style['label_layout'] is not None:
        ll = str(style['label_layout']).strip().lower()
        if ll not in VALID_LABEL_LAYOUTS:
            errs.append("style.label_layout 只能是 %s，当前为 %r"
                        % (' / '.join(VALID_LABEL_LAYOUTS), style['label_layout']))
    for ck in ('concept_color', 'attribute_color', 'connector_color', 'error_color'):
        if ck in style and style[ck] is not None:
            try:
                parse_color(style[ck])
            except ValueError as e:
                errs.append("style.%s 无效：%s" % (ck, e))
    for hk in ('label_height', 'stim_height', 'error_height'):
        if hk in style and style[hk] is not None:
            try:
                hv = _to_finite_float(style[hk])
                if hv <= 0:
                    errs.append("style.%s 必须大于 0，当前为 %r" % (hk, style[hk]))
            except (TypeError, ValueError):
                errs.append("style.%s 必须是有限数字，当前为 %r" % (hk, style[hk]))

    # 计分参数校验（附录 B）
    scoring = cfg.get('scoring') or {}
    for sk, lo, hi, allow_none in (
        ('rt_max', 1.0, None, False),
        ('fast_rt', 0.0, None, False),
        ('fast_pct_limit', 0.0, 1.0, False),
        ('error_rate_exclude', 0.0, 1.0, True),
        ('high_error_flag', 0.0, 1.0, True),
    ):
        if sk not in scoring:
            continue
        sv = scoring[sk]
        if sv is None:
            if not allow_none:
                errs.append("scoring.%s 必须是有限数字，当前为 None" % sk)
            continue
        try:
            fv = _to_finite_float(sv)
        except (TypeError, ValueError):
            errs.append("scoring.%s 必须是有限数字，当前为 %r" % (sk, sv))
            continue
        if fv < lo or (hi is not None and fv > hi):
            rng_txt = "[%g, %g]" % (lo, hi) if hi is not None else ">= %g" % lo
            errs.append("scoring.%s 超出合理范围（应为 %s），当前为 %r" % (sk, rng_txt, sv))
    if 'error_penalty' in scoring and scoring['error_penalty'] is not None:
        ep = scoring['error_penalty']
        if isinstance(ep, str) and ep.strip().lower() == '2sd':
            pass
        else:
            try:
                if _to_finite_float(ep) < 0:
                    errs.append("scoring.error_penalty 不能为负数，当前为 %r" % ep)
            except (TypeError, ValueError):
                errs.append("scoring.error_penalty 必须是有限数字（如 600）或 \"2sd\"，当前为 %r" % ep)

    eh = cfg.get('error_handling') or {}
    valid_blocks = {b['no'] for b in specs}
    for k, v in eh.items():
        if str(k) == 'default':
            if str(v).lower() not in ('correct', 'advance'):
                errs.append("error_handling.default 只能是 correct 或 advance，当前为 %r" % v)
            continue
        try:
            num = int(k)
        except (TypeError, ValueError):
            errs.append("error_handling 的键必须是区块号或 default，当前为 %r" % k)
            continue
        if num not in valid_blocks:
            errs.append("error_handling 里的区块 %d 不存在（%s 布局只有区块 %s）"
                        % (num, layout, sorted(valid_blocks)))
        if str(v).lower() not in ('correct', 'advance'):
            errs.append("error_handling 区块 %d 只能是 correct 或 advance，当前为 %r"
                        % (num, v))

    # 类别名不能与刺激词重名，否则指导语与试次判断会混淆
    names = {c.get('name') for c in concepts} | {a.get('name') for a in attributes}
    if len(names) != 4:
        errs.append("概念词与属性词的名字必须两两不同（现在有重名）")
    words = {str(w) for grp in (concepts, attributes) for item in grp
             for w in (item.get('exemplars') or [])}
    both = names & words
    if both:
        errs.append("类别名与刺激词重名：%s。请换一个类别名，否则界面会混淆。"
                    % '、'.join(sorted(both)))

    return errs


# ---------------------------------------------------------------------------
# 被试编号（兼容两格 T/F 与四格完全平衡 TL/TR/FL/FR）
# ---------------------------------------------------------------------------
class BadCode(Exception):
    pass


def parse_participant_id(code):
    """解析被试编号，返回 (order, attr_side, canonical_code)。

    支持两种平衡模式：
      1) 两格平衡（B1）：T+数字（任务A在前）、F+数字（任务B在前），属性词按 config.yaml 固定侧
      2) 四格完全平衡（B1×B2）：TL/TR/FL/FR+数字，其中 L/R 显式指定第 1 个属性词所在侧
    """
    raw = (code or '').strip()
    m = re.fullmatch(r'([TtFf])([LlRr])?\s*[-_]?\s*(\d+)', raw)
    if not m:
        raise BadCode(
            "被试编号格式不对：%r\n"
            "支持两种格式：\n"
            "  · 两格平衡（B1）：T001 / F001（T=任务A在前，F=任务B在前）\n"
            "  · 四格完全平衡（B1×B2）：TL001 / TR001 / FL001 / FR001\n"
            "    其中第 2 位 L/R 指定第 1 个属性类别初始放在左侧还是右侧。" % code)
    order = m.group(1).upper()
    attr_side = m.group(2).upper() if m.group(2) else None
    num = m.group(3)
    prefix = '%s%s' % (order, attr_side or '')
    return order, attr_side, '%s%s' % (prefix, num)


def parse_code(code):
    """向后兼容包装：返回 (order, canonical_code)。"""
    order, _, canonical = parse_participant_id(code)
    return order, canonical


# ---------------------------------------------------------------------------
# 试次构建（B1、B2、B3、B7、B8）
# ---------------------------------------------------------------------------
def _attr_sides(cfg, attr_side=None, flip_attr=False):
    """返回 {T_ATTR_1: side, T_ATTR_2: side}。"""
    if attr_side in ('L', 'left'):
        a1_side = 'left'
    elif attr_side in ('R', 'right'):
        a1_side = 'right'
    else:
        a1_side = cfg['attributes'][0]['side']
        if flip_attr:
            a1_side = _flip(a1_side)
    return {T_ATTR_1: a1_side, T_ATTR_2: _flip(a1_side)}


def _concept_sides(cfg, order, phase, a_sides):
    """返回 {T_CONCEPT_1: side, T_CONCEPT_2: side}。

    order == 'T' 时，phase='first' 令 concepts[0] 与其相容属性同侧（任务 A 在前）；
    order == 'F' 时，phase='first' 令 concepts[0] 与其相容属性异侧（任务 B 在前）。
    """
    compat_attr = _compat_attr_for_c1(cfg)
    c1_first = a_sides[compat_attr] if order == 'T' else _flip(a_sides[compat_attr])
    side_c1 = c1_first if phase == 'first' else _flip(c1_first)
    return {T_CONCEPT_1: side_c1, T_CONCEPT_2: _flip(side_c1)}


def _exemplars_of(cfg, ttype):
    if ttype == T_CONCEPT_1:
        return [str(w) for w in cfg['concepts'][0]['exemplars']]
    if ttype == T_CONCEPT_2:
        return [str(w) for w in cfg['concepts'][1]['exemplars']]
    if ttype == T_ATTR_1:
        return [str(w) for w in cfg['attributes'][0]['exemplars']]
    return [str(w) for w in cfg['attributes'][1]['exemplars']]


def _name_of(cfg, ttype):
    if ttype == T_CONCEPT_1:
        return cfg['concepts'][0]['name']
    if ttype == T_CONCEPT_2:
        return cfg['concepts'][1]['name']
    if ttype == T_ATTR_1:
        return cfg['attributes'][0]['name']
    return cfg['attributes'][1]['name']


def _make_pool(words, n, rng):
    """取 n 个刺激：每轮完整洗牌确保各词出现次数相差不超过 1（推荐 B7），
    并在轮次交界处避免同一词紧邻重复。"""
    pool = []
    while len(pool) < n:
        batch = list(words)
        rng.shuffle(batch)
        if pool and len(batch) > 1 and batch[0] == pool[-1]:
            swap_idx = rng.randrange(1, len(batch))
            batch[0], batch[swap_idx] = batch[swap_idx], batch[0]
        pool.extend(batch)
    return pool[:n]


def _make_paired_pools(words, counts, rng):
    """为同一联合任务下的连续区块（如区块 3+4 或 6+7）协同分配刺激词（推荐 B7 / 附录 A）：
    保证每个区块内各词频次差 <= 1，且当总试次数为词数整数倍时（如 std7_4item 的 6+10=16）
    整个联合任务内每个刺激词出现次数严格相等。"""
    if len(counts) <= 1:
        return [_make_pool(words, c, rng) for c in counts]
    w = len(words)
    total = sum(counts)
    if total % w == 0 and len(counts) == 2:
        full = _make_pool(words, total, rng)
        return [full[:counts[0]], full[counts[0]:]]

    # 通用情形：跨区块追踪累计频次，优先补齐前块出现较少的词
    cum = {word: 0 for word in words}
    out = []
    for n in counts:
        part = []
        while len(part) < n:
            min_c = min(cum.values())
            under = [word for word in words if cum[word] == min_c]
            over = [word for word in words if cum[word] > min_c]
            rng.shuffle(under)
            rng.shuffle(over)
            batch = under + over
            if part and len(batch) > 1 and batch[0] == part[-1]:
                # 仅在同层内交换以保持频次补齐优先级
                if len(under) > 1 and batch[0] in under:
                    j = rng.randrange(1, len(under))
                    batch[0], batch[j] = batch[j], batch[0]
            take = batch[:n - len(part)]
            for word in take:
                cum[word] += 1
            part.extend(take)
        out.append(part)
    return out


def _max_side_run(seq):
    run, prev, worst = 0, None, 0
    for t in seq:
        if t['side'] == prev:
            run += 1
        else:
            run = 1
            prev = t['side']
        if run > worst:
            worst = run
    return worst


def _has_adjacent_word(seq):
    for i in range(1, len(seq)):
        if seq[i]['word'] == seq[i - 1]['word']:
            return True
    return False


def _alternate_trials(trials, rng, max_run=4, tries=500):
    """联合区块的试次序列：
    1) 严格交替（推荐 B3）：奇数位目标词、偶数位属性词；
    2) 四试次小组独立随机化（Greenwald et al., 2022 推荐 B8）：
       当四类试次数相等（标准布局均满足）时，每连续 4 个试次为一组：
       第 1、3 位随机呈现两个目标类别各 1 词，第 2、4 位随机呈现两个属性类别各 1 词。
       数学上保证：最长同键连续恒 <= 4、永不失败、永不截断，且前后时段四类均衡。
    """
    c1 = [t for t in trials if t['type'] == T_CONCEPT_1]
    c2 = [t for t in trials if t['type'] == T_CONCEPT_2]
    a1 = [t for t in trials if t['type'] == T_ATTR_1]
    a2 = [t for t in trials if t['type'] == T_ATTR_2]

    # 精确四试次小组随机化（B3 + B8）
    if c1 and len(c1) == len(c2) == len(a1) == len(a2):
        seq = []
        for q in range(len(c1)):
            odd = [c1[q], c2[q]]
            if rng.random() < 0.5:
                odd.reverse()
            even = [a1[q], a2[q]]
            if rng.random() < 0.5:
                even.reverse()
            seq.extend((odd[0], even[0], odd[1], even[1]))
        return seq

    # 非对称自定义联合区块的兜底路径（绝不截断试次）
    targets = c1 + c2
    attrs = a1 + a2
    best_seq = None
    best_run = 10**9
    for _ in range(tries):
        tp, ap = list(targets), list(attrs)
        rng.shuffle(tp)
        rng.shuffle(ap)
        seq = []
        run_side, run_len = None, 0
        while tp or ap:
            pool = tp if len(seq) % 2 == 0 else ap
            if not pool:
                pool = ap if pool is tp else tp
            pick = 0
            for idx, item in enumerate(pool):
                if item['side'] == run_side and run_len >= max_run:
                    continue
                pick = idx
                break
            item = pool.pop(pick)
            run_len = run_len + 1 if item['side'] == run_side else 1
            run_side = item['side']
            seq.append(item)
        worst = _max_side_run(seq)
        if worst <= max_run:
            return seq
        if worst < best_run:
            best_run = worst
            best_seq = seq
    return best_seq if best_seq is not None else list(trials)


def _shuffle_single_block(trials, rng, max_run=4, tries=200):
    """单类别区块（区块 1/2/5 或 pilot2）洗牌：尽量控制同键连续 <= max_run 且无相邻重复词。"""
    if len(trials) <= 1:
        return list(trials)
    unique_words = {t['word'] for t in trials}
    check_adj = len(unique_words) >= 2
    best = None
    best_score = (10**9, 1)
    for _ in range(tries):
        cand = list(trials)
        rng.shuffle(cand)
        worst = _max_side_run(cand)
        adj = 1 if (check_adj and _has_adjacent_word(cand)) else 0
        if worst <= max_run and adj == 0:
            return cand
        key = (worst, adj)
        if key < best_score:
            best_score = key
            best = cand
    return best if best is not None else list(trials)


def build_blocks(cfg, order, rng, attr_side=None, flip_attr=False):
    """按布局生成每个区块及其完整试次列表。"""
    specs = get_layout_specs(cfg)
    a_sides = _attr_sides(cfg, attr_side=attr_side, flip_attr=flip_attr)
    compat_attr = _compat_attr_for_c1(cfg)

    # 同一联合任务的两个区块（如区块 3+4、6+7）协同抽词，确保跨区块严格等频（B7 / 附录 A）
    paired_pools = {}
    for phase in ('first', 'second'):
        comb_indices = [idx for idx, s in enumerate(specs)
                        if s['kind'] == 'combined' and s['phase'] == phase]
        if len(comb_indices) >= 2:
            for ttype in (T_CONCEPT_1, T_CONCEPT_2, T_ATTR_1, T_ATTR_2):
                counts = [dict(specs[idx]['plan']).get(ttype, 0) for idx in comb_indices]
                if any(counts):
                    pools = _make_paired_pools(_exemplars_of(cfg, ttype), counts, rng)
                    for idx, pool in zip(comb_indices, pools):
                        paired_pools[(idx, ttype)] = pool

    blocks = []
    for idx, spec in enumerate(specs):
        c_sides = _concept_sides(cfg, order, spec['phase'], a_sides)
        sides = {}
        sides.update(c_sides)
        sides.update(a_sides)

        trials = []
        for ttype, n in spec['plan']:
            words_seq = paired_pools.get((idx, ttype))
            if words_seq is None:
                words_seq = _make_pool(_exemplars_of(cfg, ttype), n, rng)
            for word in words_seq:
                trials.append(dict(type=ttype, word=word, side=sides[ttype]))
        if spec['kind'] == 'combined':
            trials = _alternate_trials(trials, rng)
        else:
            trials = _shuffle_single_block(trials, rng)

        # 配对属性严格按配置中同侧对齐语义定义，不受 concepts/attributes 列表先后顺序影响
        if spec['kind'] == 'combined':
            pairing = 'compatible' if c_sides[T_CONCEPT_1] == a_sides[compat_attr] else 'incompatible'
        else:
            pairing = ''

        blocks.append(dict(
            no=spec['no'], kind=spec['kind'], instr=spec['instr'],
            score=spec['score'], pairing=pairing,
            c_sides=c_sides, a_sides=a_sides, sides=sides,
            trials=trials, n_trials=len(trials),
        ))
    return blocks


def block_labels(cfg, block):
    """返回左右两侧的标签，概念与属性分开给，绘制时分别放在上下两行。"""
    out = {'concept_left': [], 'concept_right': [], 'attr_left': [], 'attr_right': []}
    if block['kind'] in ('concept', 'combined'):
        for ttype in (T_CONCEPT_1, T_CONCEPT_2):
            k = 'concept_left' if block['c_sides'][ttype] == 'left' else 'concept_right'
            out[k].append(_name_of(cfg, ttype))
    if block['kind'] in ('attribute', 'combined'):
        for ttype in (T_ATTR_1, T_ATTR_2):
            k = 'attr_left' if block['a_sides'][ttype] == 'left' else 'attr_right'
            out[k].append(_name_of(cfg, ttype))
    return out


def block_label_text(lab):
    """把标签拼成指导语里用的字符串。"""
    left = lab['concept_left'] + lab['attr_left']
    right = lab['concept_right'] + lab['attr_right']
    return " 或 ".join(left), " 或 ".join(right)


# ---------------------------------------------------------------------------
# Greenwald et al. (2022) 最佳实践自检（仅提示，不阻断运行）
# ---------------------------------------------------------------------------
def check_best_practices(cfg, blocks):
    """返回 [(条目, 状态 OK/WARN/INFO, 说明), ...]。"""
    report = []
    concepts = cfg['concepts']
    attributes = cfg['attributes']
    layout = (cfg.get('experiment') or {}).get('layout', DEFAULT_LAYOUT)

    # B6: 每类至少 3 个样例，常见 4~6 个
    low3 = []
    low4 = []
    for item in concepts + attributes:
        n = len(item['exemplars'])
        if n < 3:
            low3.append("%s(%d)" % (item['name'], n))
        elif n < 4:
            low4.append("%s(%d)" % (item['name'], n))
    if low3:
        report.append(('B6', 'WARN', "以下类别刺激词少于 3 个（推荐至少 3 个，常见 4~6 个）：%s" % '、'.join(low3)))
    elif low4:
        report.append(('B6', 'INFO', "以下类别有 3 个刺激词（满足最低要求，4~6 个更稳健）：%s" % '、'.join(low4)))
    else:
        counts = [len(item['exemplars']) for item in concepts + attributes]
        report.append(('B6', 'OK', "四类刺激词数量分别为 %s（均 >= 4）" % '/'.join(map(str, counts))))

    # B5: 区块 1 目标词、区块 2 属性词
    if len(blocks) >= 2:
        if blocks[0]['kind'] == 'concept' and blocks[1]['kind'] == 'attribute':
            report.append(('B5', 'OK', "区块 1 为目标词练习，区块 2 为属性词练习"))
        else:
            report.append(('B5', 'WARN', "当前布局（%s）未采用「先目标词、后属性词」顺序，B5 推荐目标词在前" % layout))

    # B4: 简短试次间隔（推荐 250 ms）
    iti = float((cfg.get('timing') or {}).get('stim_delay', 0.25))
    if iti > 0.7:
        report.append(('B4', 'WARN', "试次间隔（ITI）=%.0f ms 偏长，B4 推荐简短间隔（如 250 ms）" % (iti * 1000)))
    else:
        report.append(('B4', 'OK', "试次间隔（ITI）=%.0f ms（B4 推荐简短间隔，常用 250 ms）" % (iti * 1000)))

    # B3 & B8: 联合区块严格交替 + 四试次小组随机化 + 同键连续 <= 4
    comb_blocks = [b for b in blocks if b['kind'] == 'combined']
    if comb_blocks:
        alt_ok = True
        quartet_ok = True
        worst_run = 0
        for b in comb_blocks:
            types = [t['type'] for t in b['trials']]
            if not (all(t in (T_CONCEPT_1, T_CONCEPT_2) for t in types[0::2])
                    and all(t in (T_ATTR_1, T_ATTR_2) for t in types[1::2])):
                alt_ok = False
            if len(types) % 4 == 0:
                for q in range(0, len(types), 4):
                    chunk = types[q:q + 4]
                    if ({chunk[0], chunk[2]} != {T_CONCEPT_1, T_CONCEPT_2}
                            or {chunk[1], chunk[3]} != {T_ATTR_1, T_ATTR_2}):
                        quartet_ok = False
            worst_run = max(worst_run, _max_side_run(b['trials']))
        if alt_ok and quartet_ok and worst_run <= 4:
            report.append(('B3/B8', 'OK', "联合区块严格交替、四试次小组独立随机化，最长同键连续=%d（<=4）" % worst_run))
        else:
            report.append(('B3/B8', 'WARN', "联合区块交替=%s、四试次均衡=%s、最长同键连续=%d" % (alt_ok, quartet_ok, worst_run)))

    # B7: 逐区块 & 跨联合任务（配对 A / 配对 B）样例等频检查（含 0 次出现样例）
    block_bal_ok = True
    for b in blocks:
        present_types = {t['type'] for t in b['trials']}
        by_type_cnt = {tt: {w: 0 for w in _exemplars_of(cfg, tt)} for tt in present_types}
        for t in b['trials']:
            by_type_cnt[t['type']][t['word']] = by_type_cnt[t['type']].get(t['word'], 0) + 1
        for d in by_type_cnt.values():
            if d and max(d.values()) - min(d.values()) > 1:
                block_bal_ok = False
    task_exact_ok = True
    if comb_blocks:
        for pair_name in ('compatible', 'incompatible'):
            pair_blocks = [b for b in comb_blocks if b['pairing'] == pair_name]
            if not pair_blocks:
                continue
            by_type_cnt = {tt: {w: 0 for w in _exemplars_of(cfg, tt)}
                           for tt in (T_CONCEPT_1, T_CONCEPT_2, T_ATTR_1, T_ATTR_2)}
            for b in pair_blocks:
                for t in b['trials']:
                    by_type_cnt[t['type']][t['word']] = by_type_cnt[t['type']].get(t['word'], 0) + 1
            for d in by_type_cnt.values():
                if d and max(d.values()) != min(d.values()):
                    task_exact_ok = False
    if block_bal_ok and not comb_blocks:
        report.append(('B7', 'OK', "所有区块内各词频次差 <= 1"))
    elif block_bal_ok and task_exact_ok:
        report.append(('B7', 'OK', "所有区块内各词频次差 <= 1，且联合任务内各词呈现次数完全相等"))
    elif block_bal_ok:
        report.append(('B7', 'INFO', "所有区块内各词频次差 <= 1（若需联合任务内严格等频，4词/类可选 std7_4item，6词/类可选 std7_6item）"))
    else:
        report.append(('B7', 'WARN', "存在区块内刺激词呈现次数差超过 1"))

    # A3: 对比类别的平均词长检查
    len_warns = []
    for label, pair in (('目标词', concepts), ('属性词', attributes)):
        m0 = sum(len(str(w)) for w in pair[0]['exemplars']) / len(pair[0]['exemplars'])
        m1 = sum(len(str(w)) for w in pair[1]['exemplars']) / len(pair[1]['exemplars'])
        if abs(m0 - m1) >= 0.5:
            len_warns.append("%s（%s 均值 %.1f 字 vs %s 均值 %.1f 字）"
                             % (label, pair[0]['name'], m0, pair[1]['name'], m1))
    if len_warns:
        report.append(('A3', 'WARN', "对比类别平均词长存在差异：%s，请确认未引入词长混淆" % '；'.join(len_warns)))
    else:
        report.append(('A3', 'OK', "对比类别平均词长均衡"))

    # A5: 检查属性刺激词中是否疑似包含否定词
    neg_hits = []
    for item in attributes:
        for w in item['exemplars']:
            ws = str(w)
            if ws.startswith(NEGATION_PREFIXES):
                neg_hits.append("%s:%s" % (item['name'], ws))
    if neg_hits:
        report.append(('A5', 'WARN', "以下属性样例以否定字开头（A5 建议避免用否定词作样例）：%s" % '、'.join(neg_hits)))
    else:
        report.append(('A5', 'OK', "属性样例未见明显否定前缀"))

    # A9: 目标轴与属性轴视觉区分检查
    st = resolve_style(cfg)
    diff_color = (st['concept_rgb'] != st['attribute_rgb'])
    diff_font = (st['concept_font'] != st['attribute_font'])
    layout_desc = '目标居上/属性居下(split)' if st['label_layout'] == 'split' else '经典顶部堆叠(top)'
    if diff_color or diff_font:
        report.append(('A9', 'OK', "目标轴（%s / %s）与属性轴（%s / %s）颜色与字形双区分，布局=%s，标签与刺激词同轴一致"
                       % (st['concept_color_raw'], st['concept_font'],
                          st['attribute_color_raw'], st['attribute_font'], layout_desc)))
    else:
        report.append(('A9', 'WARN', "目标轴与属性轴的颜色和字体完全相同，A9 推荐用颜色/字形加以区分"))

    return report


# ---------------------------------------------------------------------------
# 检查模式（不依赖 PsychoPy）
# ---------------------------------------------------------------------------
def run_check(cfg, order, attr_side=None, flip_attr=False):
    keys = cfg['keys']
    blocks = build_blocks(cfg, order, random.Random(0), attr_side=attr_side, flip_attr=flip_attr)
    a_sides = blocks[0]['a_sides']
    c_init = blocks[0]['c_sides']
    attr_side_code = 'L' if a_sides[T_ATTR_1] == 'left' else 'R'
    concept_side_code = 'L' if c_init[T_CONCEPT_1] == 'left' else 'R'
    cb_cell = '%s%s' % (order, attr_side_code)
    task_a, task_b = pairing_description(cfg)

    print("=" * 78)
    print("IAT 配置自检 · 布局 %s · 平衡单元 %s（顺序=%s，属性1=%s，概念1初侧=%s）"
          % ((cfg.get('experiment') or {}).get('layout', DEFAULT_LAYOUT),
             cb_cell,
             '任务A在前' if order == 'T' else '任务B在前',
             '左' if attr_side_code == 'L' else '右',
             '左' if concept_side_code == 'L' else '右'))
    print("=" * 78)
    print("按键：左 = %s    右 = %s" % (keys['left'], keys['right']))
    print("概念：%s" % "，".join("%s(%d词, 配置侧=%s)" % (c['name'], len(c['exemplars']), c['side'])
                              for c in cfg['concepts']))
    print("属性：%s" % "，".join("%s(%d词, 配置侧=%s)" % (a['name'], len(a['exemplars']), a['side'])
                              for a in cfg['attributes']))
    print("计分方向（附录 B 第 1 步）：")
    print("  任务 A（compatible，反应更快 -> D > 0）：%s" % task_a)
    print("  任务 B（incompatible，反应更快 -> D < 0）：%s" % task_b)
    print()

    header = "%-3s %-10s %-6s %-12s %-28s %s" % ("块", "类型", "试次", "配对", "左侧 / 右侧", "参与计分")
    print(header)
    print("-" * 78)
    total = 0
    for b in blocks:
        lstr, rstr = block_label_text(block_labels(cfg, b))
        print("%-3d %-10s %-6d %-12s %-28s %s" % (
            b['no'], b['kind'], b['n_trials'], b['pairing'] or '-',
            "%s  |  %s" % (lstr, rstr), "是" if b['score'] else "否"))
        total += b['n_trials']
    print("-" * 78)
    print("合计 %d 试次，预计用时约 %.1f 分钟" % (total, total * 1.5 / 60))
    print()

    print("Greenwald et al. (2022) 最佳实践自检：")
    for code, level, msg in check_best_practices(cfg, blocks):
        print("  [%s] %-6s %s" % (level, code, msg))

    print()
    print("答错处理：")
    eh_raw = cfg.get('error_handling') or {}
    eh_default = str(eh_raw.get('default', 'correct')).lower()
    eh_map = {}
    for k, v in eh_raw.items():
        if str(k) == 'default':
            continue
        try:
            eh_map[int(k)] = str(v).lower()
        except (TypeError, ValueError):
            pass
    for b in blocks:
        mode = eh_map.get(b['no'], eh_default)
        desc = '内置错误惩罚（红 X，必须按对继续）' if mode == 'correct' else '计算错误惩罚（不显示反馈，直接下一试次）'
        print("  区块 %d：%s —— %s" % (b['no'], mode, desc))

    print()
    print("自检通过。正式施测示例：python run.py --id T001  （四格平衡可用 TL001/TR001/FL001/FR001）")
    return 0


# ---------------------------------------------------------------------------
# 正式施测（需要 PsychoPy）
# ---------------------------------------------------------------------------
def _measure_frame_rate(win):
    """安全测量显示器实际刷新率（Hz），用于 C1 设备报告；失败返回 None。"""
    try:
        hz = win.getActualFrameRate(nIdentical=5, nMaxFrames=40, nWarmUpFrames=5, threshold=2.0)
        return round(float(hz), 2) if hz else None
    except Exception:
        return None


def _save_snapshot(path, payload):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def _win_high_res_timer(enable):
    """Windows 下申请/释放 1ms 系统定时器精度，确保 Python 3.10–3.12 均保持 ~1ms 按键轮询。"""
    if not sys.platform.startswith('win'):
        return False
    try:
        import ctypes
        fn = ctypes.windll.winmm.timeBeginPeriod if enable else ctypes.windll.winmm.timeEndPeriod
        return fn(1) == 0
    except Exception:
        return False


def run_experiment(cfg, code, order, seed, attr_side=None, flip_attr=False,
                   experimenter='', session=1, prior_iat=''):
    try:
        # 注意：这里不导入 gui。实验本身不需要图形工具包，
        # 少了 Qt/wx 也不该让施测起不来（gui 只在询问编号时用，且那边有回退）。
        import psychopy
        from psychopy import core, event, logging as _pp_logging, visual
    except ImportError:
        sys.exit("没有找到 PsychoPy。\n"
                 "请用 PsychoPy 官方独立版运行本脚本，或执行：\n"
                 "    python -m pip install psychopy")

    exp = cfg.get('experiment') or {}
    layout = exp.get('layout', DEFAULT_LAYOUT)
    win_cfg = cfg.get('window') or {}
    keys = cfg['keys']
    kl, kr = str(keys['left']).lower(), str(keys['right']).lower()
    timing = cfg.get('timing') or {}
    stim_delay = float(timing.get('stim_delay', 0.25))
    rt_timeout = float(timing.get('rt_timeout', 0) or 0)
    consent_min = float(timing.get('consent_min_time', 3.0) or 0)
    instr_min = float(timing.get('instruction_min_time', 1.5) or 0)
    style = resolve_style(cfg)
    instr = cfg['instructions']

    rng = random.Random(seed)
    blocks = build_blocks(cfg, order, rng, attr_side=attr_side, flip_attr=flip_attr)
    a_sides = blocks[0]['a_sides']
    c_init = blocks[0]['c_sides']
    attr_side_code = 'L' if a_sides[T_ATTR_1] == 'left' else 'R'
    concept_init_code = 'L' if c_init[T_CONCEPT_1] == 'left' else 'R'
    cb_cell = '%s%s' % (order, attr_side_code)
    task_a, task_b = pairing_description(cfg)
    total_trials = sum(b['n_trials'] for b in blocks)

    win = visual.Window(
        size=tuple(win_cfg.get('size', [1366, 768])),
        fullscr=bool(win_cfg.get('fullscreen', True)),
        color=parse_color(win_cfg.get('background', 'black')),
        colorSpace='rgb', units='norm', allowGUI=False,
        screen=int(win_cfg.get('screen', 0)))
    win.mouseVisible = False
    win_closed = False
    measured_hz = _measure_frame_rate(win)
    actual_win_size = [int(win.size[0]), int(win.size[1])]
    # 1.5 帧提前量：ITI 循环退出后还需经历一次呈现刺激的 win.flip()（1 帧），
    # 提前 1.5 帧跳出可使刺激上屏时刻居中落在标称 stim_delay（250 ms）±0.5 帧内
    if measured_hz and 30.0 <= measured_hz <= 360.0:
        iti_trigger = max(0.0, stim_delay - 1.5 / measured_hz)
    else:
        iti_trigger = stim_delay

    # 将 win.flip() 返回时钟（logging.defaultClock）与按键时间戳时钟（core.monotonicClock）对齐
    try:
        _flip_to_mono = (_pp_logging.defaultClock.getLastResetTime()
                         - core.monotonicClock.getLastResetTime())
    except Exception:
        _flip_to_mono = 0.0

    _high_res_timer_on = _win_high_res_timer(True)

    def text(msg, height=0.05, color='white', pos=(0, 0), wrap=1.6, font_name=None, bold=False):
        return visual.TextStim(
            win, text=msg, font=font_name or style['ui_font'], pos=pos,
            height=height, color=color, wrapWidth=wrap, units='norm',
            colorSpace='rgb', bold=bold)

    def wait_keys(accepted, min_time=0.0):
        """等待 accepted 里的任意键，返回 (key, elapsed_sec)。min_time 秒内丢弃按键。"""
        event.clearEvents()
        key_clock = core.Clock()
        while True:
            pressed = event.getKeys(keyList=list(accepted) + ['escape'])
            if 'escape' in pressed:
                raise SystemExit("被试中止（Esc）")
            elapsed = key_clock.getTime()
            if pressed and elapsed >= min_time:
                return pressed[0], elapsed
            win.flip()

    def wait_any_key(min_time=0.0):
        """等待任意键（致谢页用）。"""
        event.clearEvents()
        key_clock = core.Clock()
        while True:
            pressed = event.getKeys()
            if pressed and key_clock.getTime() >= min_time:
                return pressed[0]
            win.flip()

    data_dir = os.path.join(BASE_DIR, 'data')
    stamp = _dt.datetime.now()
    sess_tag = '_S%d' % session if int(session) != 1 else ''
    stem = os.path.join(data_dir, "%s%s_%s" % (code, sess_tag, stamp.strftime('%Y%m%d_%H%M%S')))

    fields = [
        'participant', 'order', 'layout', 'block', 'block_kind', 'pairing',
        'error_mode', 'block_trials', 'trial_in_block', 'trial_type', 'stimulus',
        'stim_side', 'correct_key', 'first_key', 'first_key_correct',
        'rt_first', 'rt_correct', 'n_errors', 'timed_out', 'timestamp',
        'attr_side', 'concept_init_side', 'cb_cell', 'session',
        'experimenter', 'prior_iat', 'block_pause_sec',
    ]

    snapshot = dict(
        participant=code,
        session=int(session),
        experimenter=experimenter,
        prior_iat=prior_iat,
        order=order,
        attr_side=attr_side_code,
        concept_init_side=concept_init_code,
        cb_cell=cb_cell,
        task_a_pairing=task_a,
        task_b_pairing=task_b,
        started=stamp.isoformat(),
        finished=None,
        duration_sec=None,
        completed=False,
        aborted_reason='',
        completed_trials=0,
        total_trials=total_trials,
        block_pauses_sec={},
        seed=seed,
        apparatus=dict(
            os=platform.platform(),
            python_version=platform.python_version(),
            psychopy_version=getattr(psychopy, '__version__', 'unknown'),
            window_size_px=actual_win_size,
            fullscreen=bool(win_cfg.get('fullscreen', True)),
            measured_refresh_hz=measured_hz,
            rt_clock='psychopy.core.monotonicClock (win.flip onset + ~1kHz event poll)',
            resolved_style=dict(
                label_layout=style['label_layout'],
                show_key_hints=style['show_key_hints'],
                show_frames=style['show_frames'],
                ui_font=style['ui_font'],
                concept_font=style['concept_font'],
                concept_color=style['concept_color_raw'],
                attribute_font=style['attribute_font'],
                attribute_color=style['attribute_color_raw'],
                connector_color=style['connector_color_raw'],
                error_color=style['error_color_raw'],
                label_height_norm=style['label_height'],
                stim_height_norm=style['stim_height'],
                stim_height_approx_px=round(style['stim_height'] * actual_win_size[1] / 2.0, 1),
                label_height_approx_px=round(style['label_height'] * actual_win_size[1] / 2.0, 1),
            ),
        ),
        config=cfg,
    )
    try:
        os.makedirs(data_dir, exist_ok=True)
        _save_snapshot(stem + '.json', snapshot)
        fh = open(stem + '.csv', 'w', encoding='utf-8-sig', newline='')
    except Exception:
        if _high_res_timer_on:
            _win_high_res_timer(False)
            _high_res_timer_on = False
        if not win_closed:
            try:
                win.close()
                win_closed = True
            except Exception:
                pass
        raise
    writer = csv.DictWriter(fh, fieldnames=fields)
    writer.writeheader()
    fh.flush()

    eh_raw = cfg.get('error_handling') or {}
    err_default = str(eh_raw.get('default', 'correct')).lower()
    err_modes = {}
    for k, v in eh_raw.items():
        if str(k) == 'default':
            continue
        try:
            err_modes[int(k)] = str(v).lower()
        except (TypeError, ValueError):
            pass

    completed_trials = 0
    aborted_reason = ''
    exp_clock = core.Clock()

    try:
        # ---------------- 知情同意 ----------------
        try:
            consent_body = instr['consent'].format(
                L='左侧', R='右侧', KEY_L=kl.upper(), KEY_R=kr.upper())
        except (KeyError, IndexError, ValueError) as e:
            raise SystemExit(
                "知情同意书 instructions.consent 里的占位符有误（%s）。\n"
                "可用的占位符只有 {KEY_L} {KEY_R}；正文里要显示花括号请写成 {{ }}。" % e)

        consent_stim = text(consent_body, height=0.052)
        consent_stim.setAutoDraw(True)
        win.flip()
        wait_keys(('space',), min_time=consent_min)
        consent_stim.setAutoDraw(False)

        # 预构建目标轴与属性轴两套中央刺激对象（推荐 A9，且试次中不切换字体纹理）
        # 楷体/仿宋默认笔画偏细，若属性字体与目标字体不同则开启 bold 均衡视觉字重
        attr_bold = (style['attribute_font'] != style['concept_font'])
        stim_concept = text("", height=style['stim_height'],
                            color=style['concept_rgb'], font_name=style['concept_font'])
        stim_attr = text("", height=style['stim_height'],
                         color=style['attribute_rgb'], font_name=style['attribute_font'],
                         bold=attr_bold)
        err_y = -0.34 if style['label_layout'] == 'split' else -0.42
        mark = text("X", height=style['error_height'],
                    color=style['error_rgb'], pos=(0, err_y), bold=True)

        # 预热全部目标词与属性词字形纹理（绘制到未翻转的后台缓冲再清屏），
        # 避免施测途中首次栅格化生僻字/楷体字形造成 ~100 ms 的 ITI 抖动
        for _w in sorted({w for b in blocks for t in b['trials']
                          if t['type'] in (T_CONCEPT_1, T_CONCEPT_2) for w in (t['word'],)}):
            stim_concept.text = _w
            stim_concept.draw()
        for _w in sorted({w for b in blocks for t in b['trials']
                          if t['type'] in (T_ATTR_1, T_ATTR_2) for w in (t['word'],)}):
            stim_attr.text = _w
            stim_attr.draw()
        mark.draw()
        stim_concept.text = ""
        stim_attr.text = ""
        win.clearBuffer()

        CARD_FILL = parse_color('#131720')
        CONCEPT_BORDER = parse_color('#424A59')
        ATTR_BORDER = parse_color('#6B5D24')
        KEY_HINT_COLOR = parse_color('#9AA4B2')

        def make_card(pos, width, height, border_rgb):
            return visual.Rect(
                win, width=width, height=height, pos=pos,
                fillColor=CARD_FILL, lineColor=border_rgb, lineWidth=1.5,
                units='norm', colorSpace='rgb')

        def build_side_labels(lab, block):
            """构建区块两侧的类别标签（可选边框与按键提示）。

            split 模式：目标轴居上方左右两角，属性轴居下方左右两角（四隅对称，不堆叠，
                        且单类别区块与联合区块的空间位置完全一致）。
            top   模式：经典顶部左右堆叠布局（目标 或 属性）。
            """
            items = []
            combined = (block['kind'] == 'combined')
            show_c = block['kind'] in ('concept', 'combined')
            show_a = block['kind'] in ('attribute', 'combined')
            lx, rx = -0.66, 0.66
            key_l_txt = "按 %s 键" % kl.upper()
            key_r_txt = "按 %s 键" % kr.upper()

            if style['label_layout'] == 'split':
                if show_c:
                    if style['show_frames']:
                        items.append(make_card((lx, 0.76), 0.44, 0.25, CONCEPT_BORDER))
                        items.append(make_card((rx, 0.76), 0.44, 0.25, CONCEPT_BORDER))
                    if style['show_key_hints']:
                        ky_t = 0.84 if style['show_frames'] else 0.87
                        items.append(text(key_l_txt, height=0.038, color=KEY_HINT_COLOR, pos=(lx, ky_t)))
                        items.append(text(key_r_txt, height=0.038, color=KEY_HINT_COLOR, pos=(rx, ky_t)))
                    cy = (0.735 if style['show_frames'] else 0.75) if style['show_key_hints'] else 0.78
                    items += [
                        text(n, height=style['label_height'], color=style['concept_rgb'],
                             pos=(lx, cy), font_name=style['concept_font'])
                        for n in lab['concept_left']
                    ]
                    items += [
                        text(n, height=style['label_height'], color=style['concept_rgb'],
                             pos=(rx, cy), font_name=style['concept_font'])
                        for n in lab['concept_right']
                    ]
                if show_a:
                    if style['show_frames']:
                        items.append(make_card((lx, -0.76), 0.44, 0.25, ATTR_BORDER))
                        items.append(make_card((rx, -0.76), 0.44, 0.25, ATTR_BORDER))
                    if style['show_key_hints']:
                        ky_b = -0.84 if style['show_frames'] else -0.87
                        items.append(text(key_l_txt, height=0.038, color=KEY_HINT_COLOR, pos=(lx, ky_b)))
                        items.append(text(key_r_txt, height=0.038, color=KEY_HINT_COLOR, pos=(rx, ky_b)))
                    ay = (-0.735 if style['show_frames'] else -0.75) if style['show_key_hints'] else -0.78
                    items += [
                        text(n, height=style['label_height'], color=style['attribute_rgb'],
                             pos=(lx, ay), font_name=style['attribute_font'], bold=attr_bold)
                        for n in lab['attr_left']
                    ]
                    items += [
                        text(n, height=style['label_height'], color=style['attribute_rgb'],
                             pos=(rx, ay), font_name=style['attribute_font'], bold=attr_bold)
                        for n in lab['attr_right']
                    ]
                return items

            # 经典 top 堆叠模式
            cl_y = 0.79
            at_y = 0.53 if combined else 0.79
            if style['show_frames']:
                if combined:
                    items.append(make_card((lx, 0.70), 0.46, 0.48, CONCEPT_BORDER))
                    items.append(make_card((rx, 0.70), 0.46, 0.48, CONCEPT_BORDER))
                else:
                    bdr = CONCEPT_BORDER if show_c else ATTR_BORDER
                    items.append(make_card((lx, 0.81), 0.46, 0.24, bdr))
                    items.append(make_card((rx, 0.81), 0.46, 0.24, bdr))
            if style['show_key_hints']:
                ky = 0.89 if combined else 0.895
                items.append(text(key_l_txt, height=0.038, color=KEY_HINT_COLOR, pos=(lx, ky)))
                items.append(text(key_r_txt, height=0.038, color=KEY_HINT_COLOR, pos=(rx, ky)))
            if show_c:
                items += [
                    text(n, height=style['label_height'], color=style['concept_rgb'],
                         pos=(lx, cl_y), font_name=style['concept_font'])
                    for n in lab['concept_left']
                ]
                items += [
                    text(n, height=style['label_height'], color=style['concept_rgb'],
                         pos=(rx, cl_y), font_name=style['concept_font'])
                    for n in lab['concept_right']
                ]
            if show_a:
                items += [
                    text(n, height=style['label_height'], color=style['attribute_rgb'],
                         pos=(lx, at_y), font_name=style['attribute_font'], bold=attr_bold)
                    for n in lab['attr_left']
                ]
                items += [
                    text(n, height=style['label_height'], color=style['attribute_rgb'],
                         pos=(rx, at_y), font_name=style['attribute_font'], bold=attr_bold)
                    for n in lab['attr_right']
                ]
            if combined:
                items.append(text("或", height=0.058, color=style['connector_rgb'], pos=(lx, 0.66)))
                items.append(text("或", height=0.058, color=style['connector_rgb'], pos=(rx, 0.66)))
            return items

        total_blocks = len(blocks)
        for block in blocks:
            lab = block_labels(cfg, block)
            ltxt, rtxt = block_label_text(lab)
            err_mode = err_modes.get(block['no'], err_default)
            error_rule = ('如果按错，屏幕下方会出现红叉，按对才能继续。'
                          if err_mode == 'correct'
                          else '如果按错，无需改正，直接进入下一个词。')
            no = block['no']
            fmt = dict(L=ltxt, R=rtxt, KEY_L=kl.upper(), KEY_R=kr.upper(),
                       ERROR_RULE=error_rule,
                       SECTION=NUM_CN[no - 1] if 1 <= no <= len(NUM_CN) else str(no))
            try:
                fmt['COMMON'] = str(instr.get('instruction_common') or '').format(**fmt)
                body = instr[block['instr']].format(**fmt)
            except (KeyError, IndexError, ValueError) as e:
                raise SystemExit(
                    "指导语 instructions.%s 里的占位符有误（%s）。\n"
                    "可用的占位符只有 {L} {R} {KEY_L} {KEY_R} {ERROR_RULE} {COMMON} {SECTION}；"
                    "正文里如果要用花括号，请写成双花括号 {{ }}。"
                    % (block['instr'], e))

            # 先构建本区块的类别卡片，并在说明页即同步显示，让被试提前看清配色与位置
            side_labels = build_side_labels(lab, block)
            for s in side_labels:
                s.setAutoDraw(True)

            progress_stim = text("第 %d / %d 部分" % (no, total_blocks),
                                 height=0.04, color=KEY_HINT_COLOR, pos=(0, 0.88))
            instr_y = 0.0 if style['label_layout'] == 'split' else -0.14
            instr_stim = text(body, height=0.046, pos=(0, instr_y), wrap=1.35)
            progress_stim.setAutoDraw(True)
            instr_stim.setAutoDraw(True)
            win.flip()
            _, pause_sec = wait_keys((kl, kr), min_time=instr_min)
            progress_stim.setAutoDraw(False)
            instr_stim.setAutoDraw(False)
            pause_sec_r = round(pause_sec, 3)
            snapshot['block_pauses_sec'][str(no)] = pause_sec_r

            # 整个区块内类别标签持续常亮，消除试次间闪烁（推荐 B4）
            stim_concept.setAutoDraw(False)
            stim_attr.setAutoDraw(False)
            mark.setAutoDraw(False)
            t_clear = win.flip()
            iti_start = (t_clear + _flip_to_mono) if t_clear is not None else core.getTime()
            event.clearEvents('keyboard')

            # ---------------- 逐试次 ----------------
            for i, trial in enumerate(block['trials'], start=1):
                is_concept = trial['type'] in (T_CONCEPT_1, T_CONCEPT_2)
                stim = stim_concept if is_concept else stim_attr
                stim.text = trial['word']
                correct_key = kl if trial['side'] == 'left' else kr

                # 1) 等待 ITI 到期（VSync 锁相等待，期间持续响应 Esc 并丢弃刺激前按键）
                while True:
                    if 'escape' in event.getKeys(keyList=['escape']):
                        raise SystemExit("被试中止（Esc）")
                    if (core.getTime() - iti_start) >= iti_trigger:
                        break
                    win.flip()

                # 2) 在垂直同步边界呈现刺激，并记录显卡真实翻转时刻（与按键同属 monotonicClock）
                event.clearEvents('keyboard')
                stim.setAutoDraw(True)
                t_abs = win.flip()
                onset_t = (t_abs + _flip_to_mono) if t_abs is not None else core.getTime()
                # 立即排空在最终翻帧等待 VSync 期间（刺激真正上屏前）进入队列的提前按键，
                # 避免被下一帧误记为 ~0.1 ms 的虚假反应时；仍即时响应 Esc。
                if 'escape' in event.getKeys(keyList=['escape']):
                    raise SystemExit("被试中止（Esc）")
                event.clearEvents('keyboard')

                first_key = None
                rt_first = None
                rt_correct = None
                n_err = 0
                mark_on = False
                mark_drawn = False
                timed_out = 0
                done = False

                # 3) 高频（~1 kHz）轮询按键并取事件时间戳；不做无意义的逐帧 win.flip()，
                #    彻底消除 60 Hz 显示器上高达 16.7 ms 的翻帧量化误差，仅在需要亮红 X 时翻转一次
                while not done:
                    for item in event.getKeys(keyList=[kl, kr, 'escape'],
                                              timeStamped=True):
                        if isinstance(item, str):
                            k, kt = item, core.getTime()
                        else:
                            k = item[0]
                            kt = item[-1]
                            if not isinstance(kt, (int, float)):
                                kt = core.getTime()
                        if k == 'escape':
                            raise SystemExit("被试中止（Esc）")
                        rt = kt - onset_t
                        if rt < 0.0:
                            continue  # 刺激出现之前的按键不予采信
                        if first_key is None:
                            first_key = k
                            rt_first = rt
                        if k == correct_key:
                            rt_correct = rt
                            done = True
                            break  # 本次轮询后续按键不再计入错误
                        n_err += 1
                        if err_mode == 'advance':
                            rt_correct = rt
                            done = True
                            break
                        mark_on = True
                    if done:
                        break

                    if mark_on and not mark_drawn:
                        mark.setAutoDraw(True)
                        win.flip()
                        mark_drawn = True
                        continue

                    if rt_timeout > 0 and (core.getTime() - onset_t) > rt_timeout:
                        timed_out = 1
                        done = True
                        break

                    time.sleep(0.0005)

                # 立即清除中央刺激与红 X（类别标签保持常亮），从清除帧起算下一试次 ITI
                stim.setAutoDraw(False)
                mark.setAutoDraw(False)
                t_clear = win.flip()
                iti_start = (t_clear + _flip_to_mono) if t_clear is not None else core.getTime()
                event.clearEvents('keyboard')

                # 在 ITI 期间即时落盘，不给下一次刺激呈现增加额外延迟
                writer.writerow(dict(
                    participant=code, order=order, layout=layout,
                    block=block['no'], block_kind=block['kind'], pairing=block['pairing'],
                    error_mode=err_mode, block_trials=block['n_trials'], trial_in_block=i,
                    trial_type=TYPE_NAMES[trial['type']], stimulus=trial['word'],
                    stim_side=trial['side'], correct_key=correct_key,
                    first_key=first_key or '',
                    first_key_correct=int(first_key == correct_key) if first_key else 0,
                    rt_first='%.4f' % rt_first if rt_first is not None else '',
                    rt_correct='%.4f' % rt_correct if rt_correct is not None else '',
                    n_errors=n_err,
                    timed_out=timed_out,
                    timestamp=_dt.datetime.now().isoformat(timespec='seconds'),
                    attr_side=attr_side_code,
                    concept_init_side=concept_init_code,
                    cb_cell=cb_cell,
                    session=int(session),
                    experimenter=experimenter,
                    prior_iat=prior_iat,
                    block_pause_sec='%.3f' % pause_sec_r,
                ))
                fh.flush()
                completed_trials += 1

            # 区块全部试次结束后再统一清除顶部标签
            for s in side_labels:
                s.setAutoDraw(False)
            win.flip()

        snapshot['completed'] = True
    except SystemExit as e:
        aborted_reason = str(e)
        print("被试中止（Esc）。已完成的试次已保存：%s.csv" % stem)
        raise
    except Exception as e:
        aborted_reason = "%s: %s" % (type(e).__name__, e)
        raise
    finally:
        if not fh.closed:
            fh.close()
        snapshot['finished'] = _dt.datetime.now().isoformat()
        snapshot['duration_sec'] = round(exp_clock.getTime(), 2)
        snapshot['completed_trials'] = completed_trials
        snapshot['aborted_reason'] = aborted_reason
        try:
            _save_snapshot(stem + '.json', snapshot)
        except Exception:
            pass
        # 任何异常或 Esc 中止时确保释放全屏窗口与高精度定时器，防止卡死桌面
        if not snapshot['completed']:
            if _high_res_timer_on:
                _win_high_res_timer(False)
                _high_res_timer_on = False
            if not win_closed:
                try:
                    win.close()
                    win_closed = True
                except Exception:
                    pass

    # ---------------- 致谢 ----------------
    try:
        try:
            thanks_body = instr['thanks'].format(
                L='左侧', R='右侧', KEY_L=kl.upper(), KEY_R=kr.upper())
        except (KeyError, IndexError, ValueError):
            thanks_body = instr['thanks']
        thanks_stim = text(thanks_body, height=0.06)
        thanks_stim.setAutoDraw(True)
        win.flip()
        wait_any_key(min_time=2.0)
        thanks_stim.setAutoDraw(False)
        win.flip()
    finally:
        if _high_res_timer_on:
            _win_high_res_timer(False)
            _high_res_timer_on = False
        if not win_closed:
            win.close()
            win_closed = True

    print("数据已保存：%s.csv" % stem)
    return 0


# ---------------------------------------------------------------------------
# 被试与施测信息录入
# ---------------------------------------------------------------------------
def ask_participant_info():
    """询问被试编号、测次、主试姓名及既往 IAT 经验（B9 / B11 / B12）。

    返回 (order, attr_side, code, session, experimenter, prior_iat)；
    用户取消返回 (None, None, None, 1, '', '')。
    """
    prior_choices = ['未记录', '否', '是', '不确定']
    try:
        from psychopy import gui
        for _ in range(3):
            dlg = gui.Dlg(title='IAT 被试与施测信息')
            dlg.addField('被试编号（两格 T001/F001；四格 TL001/TR001/FL001/FR001）:', '')
            dlg.addField('测次（首次填 1，重复施测填 2、3…）:', '1')
            dlg.addField('主试姓名（可留空，用于平衡主试效应 B11）:', '')
            dlg.addField('此前是否做过 IAT（用于 B12 控制）:', choices=prior_choices)
            res = dlg.show()
            if not dlg.OK or res is None:
                return None, None, None, 1, '', ''
            vals = list(res.values()) if isinstance(res, dict) else list(res)
            try:
                order, attr_side, code = parse_participant_id(vals[0])
                sess_raw = str(vals[1]).strip() or '1'
                sess = int(sess_raw)
                if sess < 1:
                    raise ValueError("测次必须为 >= 1 的整数")
                experimenter = str(vals[2]).strip()
                prior_val = str(vals[3]).strip()
                prior_iat = '' if prior_val == '未记录' else prior_val
                return order, attr_side, code, sess, experimenter, prior_iat
            except (BadCode, ValueError) as e:
                try:
                    errdlg = gui.Dlg(title='输入格式错误')
                    errdlg.addText(str(e).replace('\n', ' '))
                    errdlg.show()
                except Exception:
                    print(e)
        print("输入连续 3 次不正确。")
        return None, None, None, 1, '', ''
    except Exception as e:
        print("图形输入框不可用（%s），改用命令行输入。\n" % e)

    for _ in range(3):
        try:
            raw = input('被试编号（两格 T001/F001 或四格 TL001/TR001/FL001/FR001）：')
        except (EOFError, KeyboardInterrupt):
            return None, None, None, 1, '', ''
        try:
            order, attr_side, code = parse_participant_id(raw)
        except BadCode as e:
            print(e)
            continue
        try:
            sess_in = input('测次（直接回车默认为 1）：').strip()
            try:
                sess = int(sess_in) if sess_in else 1
            except ValueError:
                print('测次格式不对，已重置为 1。')
                sess = 1
            if sess < 1:
                print('测次必须 >= 1，已重置为 1。')
                sess = 1
            experimenter = input('主试姓名（可留空直接回车）：').strip()
            prior_iat = input('此前是否做过 IAT（否/是/不确定，可留空）：').strip()
        except (EOFError, KeyboardInterrupt):
            return None, None, None, 1, '', ''
        return order, attr_side, code, sess, experimenter, prior_iat
    print("编号连续 3 次不正确。")
    return None, None, None, 1, '', ''


def main():
    # 中文 Windows 的控制台默认是 GBK，遇到 GBK 无法表示的字符会直接抛
    # UnicodeEncodeError 把程序打断。这里退化为替换字符，绝不因输出而崩溃。
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')
        except Exception:
            pass

    ap = argparse.ArgumentParser(description='IAT 中文版（Greenwald et al., 2022 最佳实践）')
    ap.add_argument('--config', default=os.path.join(BASE_DIR, 'config.yaml'))
    ap.add_argument('--id', dest='code', help='被试编号：两格 T001/F001，或四格 TL001/TR001/FL001/FR001')
    ap.add_argument('--flip-attr', action='store_true',
                    help='翻转属性词左右侧（用于两格编号下临时实现 B2 平衡）')
    ap.add_argument('--session', type=int, default=1, help='测次编号（默认 1，B9/C4 重复施测用）')
    ap.add_argument('--experimenter', default='', help='主试姓名（用于 B11 记录）')
    ap.add_argument('--prior-iat', default='', help='此前是否做过 IAT（否/是/不确定，用于 B12）')
    ap.add_argument('--check-only', action='store_true', help='只校验配置与最佳实践核查，不弹窗口')
    ap.add_argument('--seed', type=int, default=None, help='随机种子（复现试次顺序）')
    args = ap.parse_args()

    if args.session < 1:
        print("--session 必须为 >= 1 的整数。")
        return 1

    cfg = load_config(args.config)
    errs = validate(cfg)
    if errs:
        print("配置有 %d 处问题，已停止：\n" % len(errs))
        for i, e in enumerate(errs, 1):
            print("  %d) %s" % (i, e))
        print()
        return 1

    if args.check_only:
        code = args.code or 'T001'
        try:
            order, attr_side, _ = parse_participant_id(code)
        except BadCode as e:
            print(e)
            return 1
        if attr_side is not None and args.flip_attr:
            print("编号 %s 已显式指定属性侧（%s），请勿同时使用 --flip-attr。" % (code, attr_side))
            return 1
        return run_check(cfg, order, attr_side=attr_side, flip_attr=args.flip_attr)

    code = args.code
    experimenter = args.experimenter
    session = args.session
    prior_iat = args.prior_iat
    if not code:
        order, attr_side, code, session, experimenter, prior_iat = ask_participant_info()
        if code is None:
            sys.exit("已取消。")
    else:
        try:
            order, attr_side, code = parse_participant_id(code)
        except BadCode as e:
            print(e)
            return 1

    if attr_side is not None and args.flip_attr:
        print("编号 %s 已显式指定属性侧（%s），请勿同时使用 --flip-attr。" % (code, attr_side))
        return 1

    return run_experiment(
        cfg, code, order, args.seed,
        attr_side=attr_side, flip_attr=args.flip_attr,
        experimenter=experimenter, session=session, prior_iat=prior_iat)


if __name__ == '__main__':
    sys.exit(main())
