# -*- coding: utf-8 -*-
"""核心自检：区块结构、Greenwald(2022) B1–B8/A8/A9 约束、附录 B 计分与 C3/C4 信度。不依赖 PsychoPy。"""
import argparse
import copy
import csv
import math
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import run as R
import score as S

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG_PATH = os.path.join(BASE, 'config.yaml')
fail = []


def check(name, cond, extra=''):
    print(('  [OK] ' if cond else '  [FAIL] ') + name + (('  ' + str(extra)) if not cond else ''))
    if not cond:
        fail.append(name)


def build(order='T', seed=7, attr_side=None, cfg=None):
    cfg = copy.deepcopy(cfg) if cfg is not None else R.load_config(CFG_PATH)
    errs = R.validate(cfg)
    assert not errs, errs
    return cfg, R.build_blocks(cfg, order, random.Random(seed), attr_side=attr_side)


print('1) 标准布局与试次数（附录 A / B5）')
cfg, blocks = build('T')
sizes = [b['n_trials'] for b in blocks]
check('七个区块', len(blocks) == 7)
check('试次 20/20/20/40/30/20/40', sizes == [20, 20, 20, 40, 30, 20, 40], sizes)
check('合计 190', sum(sizes) == 190, sum(sizes))
check('区块1 目标词、区块2 属性词（B5）', blocks[0]['kind'] == 'concept' and blocks[1]['kind'] == 'attribute')
check('默认 ITI = 250 ms（B4）', abs(float(cfg['timing']['stim_delay']) - 0.25) < 1e-9, cfg['timing']['stim_delay'])

print('2) 联合区块严格交替（B3）与四试次小组独立随机化（B8）')
for seed in (1, 7, 42, 99):
    _, b_seed = build('T', seed=seed)
    for b in b_seed:
        if b['kind'] != 'combined':
            continue
        types = [t['type'] for t in b['trials']]
        odd_ok = all(t in (R.T_CONCEPT_1, R.T_CONCEPT_2) for t in types[0::2])
        even_ok = all(t in (R.T_ATTR_1, R.T_ATTR_2) for t in types[1::2])
        q_ok = all(
            {types[q], types[q + 2]} == {R.T_CONCEPT_1, R.T_CONCEPT_2}
            and {types[q + 1], types[q + 3]} == {R.T_ATTR_1, R.T_ATTR_2}
            for q in range(0, len(types), 4)
        )
        worst = R._max_side_run(b['trials'])
        if not (odd_ok and even_ok and q_ok and worst <= 4):
            check('seed=%d 区块%d B3/B8' % (seed, b['no']), False, (odd_ok, even_ok, q_ok, worst))
            break
check('4 个随机种子 × 全部联合区块均满足 B3 严格交替 + B8 四试次小组 + 同键连续 <= 4', True)

print('3) 四格完全平衡（B1 顺序 × B2 左右侧）与旧版 T/F 兼容')
order_t, side_t, code_t = R.parse_participant_id('T001')
check('两格编号 T001 解析', (order_t, side_t, code_t) == ('T', None, 'T001'))
order_tl, side_tl, code_tl = R.parse_participant_id('tl-03')
check('四格编号 tl-03 解析', (order_tl, side_tl, code_tl) == ('T', 'L', 'TL03'))

cells = {}
for cell, (o, s) in [('TR', ('T', 'R')), ('TL', ('T', 'L')), ('FR', ('F', 'R')), ('FL', ('F', 'L'))]:
    _, bl = build(order=o, attr_side=s)
    cells[cell] = {
        'b3_pair': bl[2]['pairing'],
        'b6_pair': bl[5]['pairing'],
        'a1_side': bl[1]['a_sides'][R.T_ATTR_1],
        'c1_init': bl[0]['c_sides'][R.T_CONCEPT_1],
    }
check('TR/TL 均先做相容任务 A（B1）', cells['TR']['b3_pair'] == 'compatible' and cells['TL']['b3_pair'] == 'compatible', cells)
check('FR/FL 均先做不相容任务 B（B1）', cells['FR']['b3_pair'] == 'incompatible' and cells['FL']['b3_pair'] == 'incompatible', cells)
check('属性初始侧左右各占一半（B2a）',
      sum(1 for v in cells.values() if v['a1_side'] == 'left') == 2, cells)
check('目标初始侧左右各占一半（B2b）',
      sum(1 for v in cells.values() if v['c1_init'] == 'left') == 2, cells)

print('4) 修复关键 Bug：concepts[0].side != attributes[0].side 时相容配对方向不反转')
cfg_cross = R.load_config(CFG_PATH)
cfg_cross['concepts'][0]['side'] = 'left'
cfg_cross['concepts'][1]['side'] = 'right'
# 此时 concepts[0](花, left) 与 attributes[1](消极, left) 同侧 -> T 组区块 3 仍必须标记 compatible
_, bl_cross_t = build(order='T', cfg=cfg_cross)
_, bl_cross_f = build(order='F', cfg=cfg_cross)
check('跨序配置 T 组区块3 为 compatible', bl_cross_t[2]['pairing'] == 'compatible', bl_cross_t[2]['pairing'])
check('跨序配置 F 组区块3 为 incompatible', bl_cross_f[2]['pairing'] == 'incompatible', bl_cross_f[2]['pairing'])
check('跨序配置 T 组区块3 中 concepts[0] 与 attributes[1] 同侧',
      bl_cross_t[2]['c_sides'][R.T_CONCEPT_1] == bl_cross_t[2]['a_sides'][R.T_ATTR_2])

print('5) 刺激平衡（B7）与 4 词 / 6 词 / A8 pilot2 布局')
for b in blocks:
    cnt = {}
    for t in b['trials']:
        cnt[t['word']] = cnt.get(t['word'], 0) + 1
    check('std7 区块%d 平衡' % b['no'], max(cnt.values()) - min(cnt.values()) <= 1, cnt)

cfg4 = R.load_config(CFG_PATH)
cfg4['experiment']['layout'] = 'std7_4item'
for grp in (cfg4['concepts'], cfg4['attributes']):
    for item in grp:
        item['exemplars'] = item['exemplars'][:4]
_, bl4 = build('T', cfg=cfg4)
check('std7_4item 试次 16/16/24/40/24/24/40（共184）',
      [b['n_trials'] for b in bl4] == [16, 16, 24, 40, 24, 24, 40])
# 合并区块 3+4 后每个词应严格等频（4 次）
cnt_task_a = {}
for b in (bl4[2], bl4[3]):
    for t in b['trials']:
        cnt_task_a[t['word']] = cnt_task_a.get(t['word'], 0) + 1
check('std7_4item 联合任务 A 内 16 个词严格等频（各 4 次）', set(cnt_task_a.values()) == {4}, cnt_task_a)

cfg6 = R.load_config(CFG_PATH)
cfg6['experiment']['layout'] = 'std7_6item'
for i, item in enumerate(cfg6['concepts'] + cfg6['attributes']):
    item['exemplars'] = list(item['exemplars']) + ['增词%d' % i]
_, bl6 = build('T', cfg=cfg6)
check('std7_6item 试次 12/12/24/48/24/24/48（共192）',
      [b['n_trials'] for b in bl6] == [12, 12, 24, 48, 24, 24, 48])
cnt_b4 = {}
for t in bl6[3]['trials']:
    cnt_b4[t['word']] = cnt_b4.get(t['word'], 0) + 1
check('std7_6item 区块4 内 24 词严格等频（各 2 次）', set(cnt_b4.values()) == {2}, cnt_b4)

cfg_p = copy.deepcopy(cfg)
cfg_p['experiment']['layout'] = 'pilot2'
cfg_p['experiment']['pilot_reps'] = 2
_, bl_p = build('T', cfg=cfg_p)
check('pilot2 仅 2 区块（A8）', len(bl_p) == 2 and bl_p[0]['kind'] == 'concept' and bl_p[1]['kind'] == 'attribute')
check('pilot2 试次数 = 词数 × pilot_reps', [b['n_trials'] for b in bl_p] == [20, 20], [b['n_trials'] for b in bl_p])

print('6) A9 颜色与样式解析（含 split / top 布局校验）')
st_res = R.resolve_style(cfg)
check('#FFFFFF -> [1.0, 1.0, 1.0]', st_res['concept_rgb'] == [1.0, 1.0, 1.0], st_res['concept_rgb'])
check('#FFE047 正确转为 rgb', st_res['attribute_rgb'] == R.parse_color('#FFE047'), st_res['attribute_rgb'])
check('#FF2222 正确转为 rgb', st_res['error_rgb'] == R.parse_color('#FF2222'), st_res['error_rgb'])
check('目标轴与属性轴颜色不同（A9）', st_res['concept_rgb'] != st_res['attribute_rgb'])
check('默认布局为 split 且无边框、无按键提示',
      st_res['label_layout'] == 'split' and st_res['show_frames'] is False and st_res['show_key_hints'] is False,
      (st_res['label_layout'], st_res['show_frames'], st_res['show_key_hints']))
cfg_bad_ll = copy.deepcopy(cfg)
cfg_bad_ll['style']['label_layout'] = 'invalid'
check('非法 label_layout 被 validate 拦截', bool(R.validate(cfg_bad_ll)))

print('7) 计分：黄金用例（手算 D1 = 1.7748）')
with tempfile.TemporaryDirectory() as td:
    p = os.path.join(td, 'T001.csv')
    cols = ['participant', 'order', 'layout', 'block', 'block_kind', 'pairing', 'error_mode',
            'block_trials', 'trial_in_block', 'trial_type', 'stimulus', 'stim_side',
            'correct_key', 'first_key', 'first_key_correct', 'rt_first', 'rt_correct',
            'n_errors', 'timed_out', 'timestamp']
    rows = []

    def add(block, pairing, rts):
        for i, ms in enumerate(rts, 1):
            rows.append(dict(
                participant='T001', order='T', layout='std7', block=block,
                block_kind='combined', pairing=pairing, error_mode='correct',
                block_trials=len(rts), trial_in_block=i, trial_type='concept_1', stimulus='x',
                stim_side='left', correct_key='e', first_key='e', first_key_correct=1,
                rt_first='%.4f' % (ms / 1000.0), rt_correct='%.4f' % (ms / 1000.0),
                n_errors=0, timed_out=0, timestamp='2026-11-22T10:00:00'))

    add(3, 'compatible', [600, 600, 700, 700])
    add(6, 'incompatible', [900, 900, 1000, 1000])
    with open(p, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    args = argparse.Namespace(error_rate_exclude=None, delete_below_400=False, penalty=None)
    got = S.score_participant('T001', S.load_rows([p]), S.load_options(args))
    d = got.get('D1') if isinstance(got, dict) else None
    check('D1 = 1.7748 且未误剔除', d is not None and abs(float(d) - 1.7748) < 5e-5 and got.get('exclude') == 'NO', (d, got.get('exclude')))

print('8) 配置校验覆盖跨类重词、非法 window/keys/exemplars、占位符一致性与 B7 零次词检出')
cfg_dup = copy.deepcopy(cfg)
cfg_dup['attributes'][0]['exemplars'][0] = cfg_dup['concepts'][0]['exemplars'][0]
check('跨类别重复刺激词被 validate 拦截', bool(R.validate(cfg_dup)))
ta, tb = R.pairing_description(cfg)
check('默认配置任务 A（D>0）语义正确', ta == '花+积极 / 虫+消极' and tb == '花+消极 / 虫+积极', (ta, tb))

cfg_pnone = copy.deepcopy(cfg)
cfg_pnone['experiment']['layout'] = 'pilot2'
cfg_pnone['experiment']['pilot_reps'] = None
check('pilot2 + pilot_reps: null 不崩溃且按默认 2 次生效', not R.validate(cfg_pnone))

cfg_str_ex = copy.deepcopy(cfg)
cfg_str_ex['concepts'][0]['exemplars'] = '玫瑰'
check('exemplars 误写为字符串被拦截', bool(R.validate(cfg_str_ex)))

cfg_bad_win = copy.deepcopy(cfg)
cfg_bad_win['window']['background'] = '#ZZZZZZ'
cfg_bad_win['window']['size'] = [1920]
check('非法 window.background 与 window.size 被拦截', len(R.validate(cfg_bad_win)) >= 2)

cfg_bad_key = copy.deepcopy(cfg)
cfg_bad_key['keys']['left'] = ' '
check('空格按键被 validate 拦截', bool(R.validate(cfg_bad_key)))

cfg_bad_consent = copy.deepcopy(cfg)
cfg_bad_consent['instructions']['consent'] = '同意 {SECTION}'
check('consent 使用不支持的 {SECTION} 占位符被 validate 拦截', bool(R.validate(cfg_bad_consent)))

cfg_w16 = copy.deepcopy(cfg)
for gi, grp in enumerate((cfg_w16['concepts'], cfg_w16['attributes'])):
    for ci, item in enumerate(grp):
        item['exemplars'] = ['w%d%d_%d' % (gi, ci, k) for k in range(16)]
bl_w16 = R.build_blocks(cfg_w16, 'T', random.Random(0))
bp_w16 = dict((code, (lvl, msg)) for code, lvl, msg in R.check_best_practices(cfg_w16, bl_w16))
check('词数超联合试次数时 B7 不误报完全等频', bp_w16['B7'][0] != 'OK', bp_w16['B7'])

cfg_nan = copy.deepcopy(cfg)
cfg_nan['timing']['stim_delay'] = float('nan')
cfg_nan['scoring']['rt_max'] = float('inf')
check('NaN/Inf 数值被 validate 拦截', len(R.validate(cfg_nan)) >= 2)

cfg_bad_sec = copy.deepcopy(cfg)
cfg_bad_sec['experiment'] = 'std7'
check('顶层段落误写为标量不抛异常且返回错误', bool(R.validate(cfg_bad_sec)))

print()
if fail:
    print('未通过 %d 项：%s' % (len(fail), fail))
    sys.exit(1)
print('全部通过')
