# -*- coding: utf-8 -*-
"""
IAT 计分与心理测量诊断 —— 依据 Greenwald et al. (2022) 附录 B 与推荐实践 C1–C4、A8、B9。

附录 B（内置错误惩罚首选 / 计算错误惩罚备选）10 步对应到本文件：
  1. 指定任务 A（compatible，反应更快得正分）与任务 B（incompatible，得负分）
  2. 弃去单类别区块（区块 1、2、5）
  3. 按区块序号配对任务 A（A1, A2）与任务 B（B1, B2）
  4. 仅剔除反应时 > 10,000 ms（及超时）的试次；默认不做截断
  5. 剔除剩余试次中 > 10% 反应时 < 300 ms 的被试（C2：默认不按错误率剔除）
  6. 计算四区块均值与 SD：
       · 内置错误惩罚（correct 模式）：直接用全部剩余试次的改对后反应时（D1/D2）
       · 计算错误惩罚（advance 模式）：错误试次替换为「该区块正确均值 + 600ms 或 2×SD」（D3–D6）
  7. 计算两个均值差：B1 - A1 与 B2 - A2
  8. 分别用 A1&B1、A2&B2 全部剩余试次（含已替换错误试次）计算两个包容性标准差（inclusive SD）
  9. 计算 (B1 - A1)/SD1 与 (B2 - A2)/SD2
 10. 两个商取平均即为 D

附加输出（Greenwald et al., 2022）：
  · processed.csv            — 被试（及测次）级 D 分数、分半子分数与剔除标记
  · item_stats.csv           — 逐刺激词错误率、均值/中位数 RT 与 A8 试测达标标记
  · block_stats.csv          — 逐区块平均 RT、中位数 RT 与错误率（速度-准确率检查）
  · participant_averaged.csv — 多轮施测时的被试均值 D（推荐 B9，仅存在多测次时生成）
  · report.txt               — C1–C4 汇总报告（含三种 C3 分半信度、C4 重测信度、B1/B2/B11 分组核查）

用法：
    python score.py                          # 扫 data/ 目录
    python score.py 某文件.csv
    python score.py --delete-below-400       # D2 / D5 / D6 变体
    python score.py --penalty 2sd            # advance 模式下使用 D3 / D5（2×SD 惩罚）
    python score.py --error-rate-exclude 0.2 # 可选启用错误率剔除线
"""
import argparse
import csv
import glob
import math
import os
import statistics as st
import sys

import yaml

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 默认参数，严格对应 Greenwald et al. (2022) 附录 B 与推荐实践 C2
DEFAULTS = {
    'rt_max': 10000.0,           # 剔除慢于该值的试次（毫秒）
    'fast_rt': 300.0,            # 「快速试次」阈值（毫秒）
    'fast_pct_limit': 0.10,      # 快速试次比例超过此值则剔除被试
    'error_rate_exclude': None,  # None = 不按错误率剔除（推荐 C2）
    'high_error_flag': 0.30,     # 仅在 note 中标注高错误率提醒，不触发剔除
    'delete_below_400': False,   # 对应 D2 / D5 / D6 变体：删除 <400ms 的试次
    'error_penalty': 600.0,      # advance 模式惩罚：600（D4/D6）或 '2sd'（D3/D5）
}

# 保持与旧版本 CSV 兼容的必需列集合
REQUIRED_COLS = {
    'participant', 'order', 'layout', 'block', 'block_kind',
    'pairing', 'block_trials', 'trial_in_block', 'trial_type',
    'stimulus', 'correct_key', 'first_key', 'first_key_correct',
    'rt_correct', 'n_errors',
}

CAT_PARITY = {
    'concept_1': 0,
    'concept_2': 1,
    'attribute_1': 0,
    'attribute_2': 1,
}


def _f(x):
    """安全转 float，空值返回 None。"""
    if x is None:
        return None
    s = str(x).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _int_or(x, default=0):
    try:
        return int(str(x).strip())
    except (TypeError, ValueError):
        return default


def _rt_ms(x):
    """CSV 里存的是秒，转成毫秒。"""
    v = _f(x)
    return None if v is None else v * 1000.0


def _parse_penalty(val):
    """解析 error_penalty：支持 '2sd' 或非负有限数值（毫秒）。"""
    if isinstance(val, str) and val.strip().lower() == '2sd':
        return '2sd'
    if isinstance(val, bool) or val is None:
        raise ValueError("error_penalty 必须是有限数字或 '2sd'：%r" % (val,))
    num = float(val)
    if not math.isfinite(num) or num < 0:
        raise ValueError("error_penalty 必须是非负有限数字或 '2sd'：%r" % (val,))
    return num


def _isfinite(x):
    return isinstance(x, (int, float)) and math.isfinite(x)


def pearson_r(xs, ys):
    """计算两组配对数值的 Pearson 相关系数；不足 3 对或零方差返回 NaN。"""
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys)
             if _isfinite(x) and _isfinite(y)]
    n = len(pairs)
    if n < 3:
        return float('nan'), n
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    syy = sum((p[1] - my) ** 2 for p in pairs)
    if sxx <= 0 or syy <= 0:
        return float('nan'), n
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    return sxy / math.sqrt(sxx * syy), n


def spearman_brown(r):
    """Spearman-Brown 分半信度校正：2r / (1 + r)。"""
    if not _isfinite(r) or r <= -1.0:
        return float('nan')
    return (2.0 * r) / (1.0 + r)


def load_rows(paths):
    rows = []
    for p in paths:
        with open(p, encoding='utf-8-sig', newline='') as f:
            rows.extend(list(csv.DictReader(f)))
    return rows


def load_options(args):
    """优先级：命令行 > config.yaml（或 --config）的 scoring 段 > DEFAULTS。"""
    opt = dict(DEFAULTS)
    nullable_keys = {'error_rate_exclude', 'high_error_flag'}
    explicit_cfg = getattr(args, 'config', None)
    cfg_path = explicit_cfg or os.path.join(BASE_DIR, 'config.yaml')
    if explicit_cfg is not None and not os.path.exists(cfg_path):
        raise ValueError("找不到指定的配置文件：%s" % cfg_path)
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, encoding='utf-8-sig') as f:
                cfg = yaml.safe_load(f) or {}
            if not isinstance(cfg, dict):
                raise ValueError("配置文件顶层应为映射")
            sc = cfg.get('scoring') or {}
            if not isinstance(sc, dict):
                raise ValueError("scoring 段应为映射")
            for k in opt:
                if k in sc and (sc[k] is not None or k in nullable_keys):
                    opt[k] = sc[k]
        except Exception as e:
            if explicit_cfg is not None:
                raise ValueError("读取指定配置文件 %s 失败：%s" % (cfg_path, e))
            print('读取 %s 的 scoring 段失败，使用默认值：%s' % (os.path.basename(cfg_path), e))

    if getattr(args, 'error_rate_exclude', None) is not None:
        opt['error_rate_exclude'] = args.error_rate_exclude
    if getattr(args, 'delete_below_400', False):
        opt['delete_below_400'] = True
    if getattr(args, 'penalty', None) is not None:
        opt['error_penalty'] = args.penalty

    opt['error_penalty'] = _parse_penalty(opt['error_penalty'])
    for k, lo, hi in (('rt_max', 1.0, None), ('fast_rt', 0.0, None),
                      ('fast_pct_limit', 0.0, 1.0)):
        if isinstance(opt[k], bool) or opt[k] is None:
            raise ValueError("scoring.%s 必须是有限数字：%r" % (k, opt[k]))
        val = float(opt[k])
        if not math.isfinite(val) or val < lo or (hi is not None and val > hi):
            raise ValueError("scoring.%s 超出合理范围：%r" % (k, opt[k]))
        opt[k] = val
    for k in ('error_rate_exclude', 'high_error_flag'):
        if opt[k] is not None:
            if isinstance(opt[k], bool):
                raise ValueError("scoring.%s 必须是 [0, 1] 内的数字：%r" % (k, opt[k]))
            val = float(opt[k])
            if not math.isfinite(val) or val < 0.0 or val > 1.0:
                raise ValueError("scoring.%s 必须在 [0, 1] 之间：%r" % (k, opt[k]))
            opt[k] = val
    return opt


# ---------------------------------------------------------------------------
# 核心 D 值算法（Greenwald et al., 2022 附录 B）
# ---------------------------------------------------------------------------
def _block_correct_stats(ok_rows):
    """按区块计算首次按对试次的均值与样本标准差（供 advance 模式错误替换使用）。"""
    by_block = {}
    for r, rt in ok_rows:
        b = _int_or(r.get('block'), 0)
        by_block.setdefault(b, []).append((r, rt))

    mean_c, sd_c = {}, {}
    for b, items in by_block.items():
        cs = [rt for r, rt in items if str(r.get('first_key_correct')) == '1']
        if cs:
            mean_c[b] = st.mean(cs)
            sd_c[b] = st.stdev(cs) if len(cs) > 1 else 0.0
    return mean_c, sd_c


def _scoring_rt(r, rt, block_mean_c, block_sd_c, penalty):
    """附录 B 第 6 步：返回单个试次进入计分的反应时（毫秒）。"""
    if str(r.get('first_key_correct')) == '1':
        return rt
    mode = (r.get('error_mode') or 'correct').lower()
    if mode == 'advance':
        b = _int_or(r.get('block'), 0)
        base = block_mean_c.get(b)
        if base is None:
            base = rt
        if penalty == '2sd':
            return base + 2.0 * block_sd_c.get(b, 0.0)
        return base + float(penalty)
    # correct（内置错误惩罚）：rt_correct 本身即记录到改对那一刻，天然含纠错耗时
    return rt


def _variant_prefix(ok_rows, opt):
    """返回精确的 Greenwald (2003 / 2022 附录 B) 算法变体代号（D1–D6）。"""
    drop400 = bool(opt.get('delete_below_400'))
    penalty = opt.get('error_penalty', 600.0)
    modes = {(r.get('error_mode') or 'correct').lower() for r, _ in ok_rows}
    has_adv = 'advance' in modes
    has_cor = 'correct' in modes
    if not has_adv:
        base = 'D2' if drop400 else 'D1'
    elif penalty == '2sd':
        base = 'D5' if drop400 else 'D3'
    else:
        base = 'D6' if drop400 else 'D4'
    if has_adv and has_cor:
        return base + '+混合'
    return base


def _compute_d_from_rows(ok_rows, opt, ref_mean_c=None, ref_sd_c=None):
    """按附录 B 第 3、6–10 步从已筛选联合试次计算 D、D_a、D_b。

    关键修正：按区块序号分别排序 compatible 与 incompatible 后一一配对（A1-B1, A2-B2），
    避免两段联合区块试次数相同时被覆盖。
    """
    if not ok_rows:
        return float('nan'), float('nan'), float('nan'), '-', '数据不足', {}

    penalty = opt.get('error_penalty', 600.0)
    if ref_mean_c is None or ref_sd_c is None:
        block_mean_c, block_sd_c = _block_correct_stats(ok_rows)
    else:
        block_mean_c, block_sd_c = ref_mean_c, ref_sd_c

    by_block = {}
    block_pairing = {}
    for r, rt in ok_rows:
        b = _int_or(r.get('block'), 0)
        by_block.setdefault(b, []).append((r, rt))
        block_pairing[b] = r.get('pairing', '')

    block_scoring = {}
    no_correct_adv_blocks = []
    for b, items in by_block.items():
        if (b not in block_mean_c
                and any((r.get('error_mode') or 'correct').lower() == 'advance' for r, _ in items)):
            no_correct_adv_blocks.append(b)
        block_scoring[b] = [_scoring_rt(r, rt, block_mean_c, block_sd_c, penalty)
                            for r, rt in items]

    comp_blocks = sorted(b for b, p in block_pairing.items() if p == 'compatible')
    inc_blocks = sorted(b for b, p in block_pairing.items() if p == 'incompatible')

    pair_ds = []
    for b_comp, b_inc in zip(comp_blocks, inc_blocks):
        # 附录 B 第 8 步：使用该对区块全部剩余试次（含内置/替换后的错误试次）计算包容性 SD
        sd_pool = block_scoring[b_comp] + block_scoring[b_inc]
        if len(sd_pool) < 2:
            continue
        sd = st.stdev(sd_pool)
        if sd <= 0:
            continue
        m_comp = st.mean(block_scoring[b_comp])
        m_inc = st.mean(block_scoring[b_inc])
        pair_ds.append(((b_comp, b_inc), (m_inc - m_comp) / sd))

    vpref = _variant_prefix(ok_rows, opt)
    notes = []
    if no_correct_adv_blocks:
        notes.append('区块 %s 在 advance 模式下无首次正确试次，错误替换退回原始反应时'
                     % ','.join(str(b) for b in sorted(no_correct_adv_blocks)))
    if len(comp_blocks) != len(inc_blocks):
        notes.append('联合区块数不对称（相容 %d 块 vs 不相容 %d 块）'
                     % (len(comp_blocks), len(inc_blocks)))

    if len(pair_ds) >= 2:
        d1 = sum(p[1] for p in pair_ds) / len(pair_ds)
        d_a = pair_ds[0][1]
        d_b = pair_ds[-1][1]
        variant = '%s(两段SD)' % vpref
    elif len(pair_ds) == 1:
        d1 = pair_ds[0][1]
        d_a = pair_ds[0][1]
        d_b = float('nan')
        variant = '%s(单段SD)' % vpref
        notes.append('只有一组可配对的联合区块，未按两段平均')
    else:
        sc_comp = [x for b in comp_blocks for x in block_scoring[b]]
        sc_inc = [x for b in inc_blocks for x in block_scoring[b]]
        all_sc = sc_comp + sc_inc
        if sc_comp and sc_inc and len(all_sc) > 1:
            sd = st.stdev(all_sc)
            d1 = (st.mean(sc_inc) - st.mean(sc_comp)) / sd if sd > 0 else float('nan')
            d_a = d_b = float('nan')
            variant = '%s(合并SD)' % vpref
            notes.append('无可配对区块，退回全体合并 SD')
        else:
            d1 = d_a = d_b = float('nan')
            variant = '-'
            notes.append('缺少配对区块，无法计算 D')

    return d1, d_a, d_b, variant, '；'.join(notes), block_scoring


def _split_half_method5(ok_rows, opt, block_mean_c, block_sd_c):
    """Greenwald et al. (2022) 推荐 C3 方案 5（最高精度）：
    在每个 (区块, 四类刺激) 内部按试次先后排序，并用 ABBA 交替法一分为二，
    确保两半在四个类别与前后时段上均严格均衡。
    """
    groups = {}
    for r, rt in ok_rows:
        b = _int_or(r.get('block'), 0)
        tt = r.get('trial_type', '')
        groups.setdefault((b, tt), []).append((r, rt))

    half1, half2 = [], []
    for (_, tt), items in sorted(groups.items()):
        items.sort(key=lambda pair: _int_or(pair[0].get('trial_in_block'), 0))
        flip = CAT_PARITY.get(tt, 0)
        for pos, item in enumerate(items):
            in_h1 = (pos % 4) in (0, 3)
            if flip:
                in_h1 = not in_h1
            if in_h1:
                half1.append(item)
            else:
                half2.append(item)

    d_h1, _, _, _, _, _ = _compute_d_from_rows(half1, opt, block_mean_c, block_sd_c)
    d_h2, _, _, _, _, _ = _compute_d_from_rows(half2, opt, block_mean_c, block_sd_c)
    return d_h1, d_h2


def _split_half_odd_even(ok_rows, opt, block_mean_c, block_sd_c):
    """Greenwald et al. (2022) 推荐 C3 方案 2（奇偶试次分半，作对照用）。"""
    odd = [(r, rt) for r, rt in ok_rows if _int_or(r.get('trial_in_block'), 0) % 2 == 1]
    even = [(r, rt) for r, rt in ok_rows if _int_or(r.get('trial_in_block'), 0) % 2 == 0]
    d_odd, _, _, _, _, _ = _compute_d_from_rows(odd, opt, block_mean_c, block_sd_c)
    d_even, _, _, _, _, _ = _compute_d_from_rows(even, opt, block_mean_c, block_sd_c)
    return d_odd, d_even


def score_participant(pid, rows, opt):
    rt_max = float(opt['rt_max'])
    fast_rt = float(opt['fast_rt'])
    fast_limit = float(opt['fast_pct_limit'])
    drop_fast_400 = bool(opt['delete_below_400'])
    high_err_flag = opt.get('high_error_flag', 0.30)

    first_row = rows[0] if rows else {}
    order = first_row.get('order', '')
    layout = first_row.get('layout', '')
    attr_side = first_row.get('attr_side', '')
    cb_cell = first_row.get('cb_cell', '') or (order + attr_side if order else '')
    session = str(first_row.get('session') or '1').strip() or '1'
    experimenter = first_row.get('experimenter', '')
    prior_iat = first_row.get('prior_iat', '')

    combined = [r for r in rows if r.get('pairing') in ('compatible', 'incompatible')]

    # A8 试测布局（pilot2）不含联合区块，优雅返回非剔除状态
    if layout == 'pilot2' and not combined:
        all_valid = [r for r in rows if str(r.get('timed_out') or '') != '1']
        n_all = len(rows)
        n_cor = sum(1 for r in all_valid if str(r.get('first_key_correct')) == '1')
        acc = (n_cor / len(all_valid)) if all_valid else float('nan')
        return {
            'participant': pid,
            'session': session,
            'order': order,
            'attr_side': attr_side,
            'cb_cell': cb_cell,
            'experimenter': experimenter,
            'prior_iat': prior_iat,
            'layout': layout,
            'n_test_trials': n_all,
            'n_dropped_gt_10s': 0,
            'n_timed_out': sum(1 for r in rows if str(r.get('timed_out') or '') == '1'),
            'accuracy': round(acc, 4) if _isfinite(acc) else '',
            'error_rate': round(1.0 - acc, 4) if _isfinite(acc) else '',
            'pct_fast': '',
            'mean_rt_compatible': '',
            'mean_rt_incompatible': '',
            'D1': '',
            'D1a': '',
            'D1b': '',
            'D_split1': '',
            'D_split2': '',
            'D_odd': '',
            'D_even': '',
            'D_variant': 'pilot2(仅A8试测)',
            'D_1998_log': '',
            'exclude': 'PILOT',
            'exclude_reason': '',
            'note': 'A8 单类别试测数据，不计算 D 值；请查看 item_stats.csv',
        }

    # ---- 附录 B 第 4–5 步：剔除超时与 > 10,000 ms；统计快速试次比例 ----
    n_total = len(combined)
    n_timed_out = 0
    n_dropped_gt_10s = 0
    ok_rows = []
    for r in combined:
        if str(r.get('timed_out') or '') == '1':
            n_timed_out += 1
            continue
        rt = _rt_ms(r.get('rt_correct'))
        if rt is None:
            continue
        if rt > rt_max:
            n_dropped_gt_10s += 1
            continue
        ok_rows.append((r, rt))

    n_correct = sum(1 for r in combined if str(r.get('first_key_correct')) == '1')
    acc = (n_correct / n_total) if n_total else float('nan')
    err_rate = (1.0 - acc) if _isfinite(acc) else float('nan')

    rts_for_fast = [rt for _, rt in ok_rows]
    n_fast = sum(1 for x in rts_for_fast if x < fast_rt)
    pct_fast = (n_fast / len(rts_for_fast)) if rts_for_fast else float('nan')

    # ---- 可选：删除 < 400 ms 试次（D2 / D5 / D6 变体） ----
    if drop_fast_400:
        ok_rows = [(r, rt) for r, rt in ok_rows if rt >= 400.0]

    # ---- 附录 B 第 6–10 步：主 D 值计算 ----
    block_mean_c, block_sd_c = _block_correct_stats(ok_rows)
    d1, d_a, d_b, variant, d_note, block_scoring = _compute_d_from_rows(
        ok_rows, opt, block_mean_c, block_sd_c)

    # ---- 推荐 C3：分半子分数（方案 5 类别×时间均衡；方案 2 奇偶试次） ----
    d_split1, d_split2 = _split_half_method5(ok_rows, opt, block_mean_c, block_sd_c)
    d_odd, d_even = _split_half_odd_even(ok_rows, opt, block_mean_c, block_sd_c)

    # 各配对总体平均反应时（使用进入计分的反应时）
    by_block_pair = {}
    for r, _ in ok_rows:
        by_block_pair[_int_or(r.get('block'), 0)] = r.get('pairing', '')
    comp_all = [x for b, vals in block_scoring.items() if by_block_pair.get(b) == 'compatible' for x in vals]
    inc_all = [x for b, vals in block_scoring.items() if by_block_pair.get(b) == 'incompatible' for x in vals]
    m_comp = st.mean(comp_all) if comp_all else float('nan')
    m_inc = st.mean(inc_all) if inc_all else float('nan')

    # ---- Greenwald (1998) 对数法，仅作历史参考 ----
    def clamp_log(vals):
        return [math.log(min(max(v, 300.0), 3000.0)) for v in vals]

    d1998 = float('nan')
    if comp_all and inc_all:
        d1998 = st.mean(clamp_log(inc_all)) - st.mean(clamp_log(comp_all))

    # ---- 剔除判断与提示（附录 B 第 5 步 + 推荐 C1 / C2） ----
    reasons = []
    notes = [d_note] if d_note else []

    if n_total == 0:
        reasons.append('没有联合区块数据')
    else:
        # 检查是否因中途按 Esc 导致实验未完成（联合区块数不对称或区块未跑满设定试次）
        blk_counts = {}
        blk_planned = {}
        blk_pairings = {}
        for r in combined:
            b = _int_or(r.get('block'), 0)
            blk_counts[b] = blk_counts.get(b, 0) + 1
            bp = _int_or(r.get('block_trials'), 0)
            if bp > 0:
                blk_planned[b] = bp
            blk_pairings[b] = r.get('pairing', '')
        n_comp_blks = sum(1 for p in blk_pairings.values() if p == 'compatible')
        n_inc_blks = sum(1 for p in blk_pairings.values() if p == 'incompatible')
        incomplete_blks = [
            '区块%d(%d/%d)' % (b, blk_counts[b], blk_planned[b])
            for b in sorted(blk_planned)
            if blk_counts[b] < blk_planned[b]
        ]
        if n_comp_blks != n_inc_blks:
            reasons.append('实验未完成（联合区块不对称：相容 %d 块 vs 不相容 %d 块）'
                           % (n_comp_blks, n_inc_blks))
        elif incomplete_blks:
            reasons.append('实验未完成（试次不完整：%s）' % '、'.join(incomplete_blks))

    if _isfinite(pct_fast) and pct_fast > fast_limit:
        reasons.append('快速试次 %.1f%% > %.0f%%' % (pct_fast * 100, fast_limit * 100))

    err_limit = opt.get('error_rate_exclude')
    if err_limit is not None and _isfinite(err_rate) and err_rate > float(err_limit):
        reasons.append('错误率 %.1f%% > %.0f%%' % (err_rate * 100, float(err_limit) * 100))
    elif (err_limit is None and high_err_flag is not None
          and _isfinite(err_rate) and err_rate > float(high_err_flag)):
        notes.append('错误率 %.1f%% > %.0f%%（按 C2 不自动剔除，建议稳健性检验）'
                     % (err_rate * 100, float(high_err_flag) * 100))

    if not _isfinite(d1):
        reasons.append('D 分数无法计算')

    return {
        'participant': pid,
        'session': session,
        'order': order,
        'attr_side': attr_side,
        'cb_cell': cb_cell,
        'experimenter': experimenter,
        'prior_iat': prior_iat,
        'layout': layout,
        'n_test_trials': n_total,
        'n_dropped_gt_10s': n_dropped_gt_10s,
        'n_timed_out': n_timed_out,
        'accuracy': round(acc, 4) if _isfinite(acc) else '',
        'error_rate': round(err_rate, 4) if _isfinite(err_rate) else '',
        'pct_fast': round(pct_fast, 4) if _isfinite(pct_fast) else '',
        'mean_rt_compatible': round(m_comp, 1) if _isfinite(m_comp) else '',
        'mean_rt_incompatible': round(m_inc, 1) if _isfinite(m_inc) else '',
        'D1': round(d1, 4) if _isfinite(d1) else '',
        'D1a': round(d_a, 4) if _isfinite(d_a) else '',
        'D1b': round(d_b, 4) if _isfinite(d_b) else '',
        'D_split1': round(d_split1, 4) if _isfinite(d_split1) else '',
        'D_split2': round(d_split2, 4) if _isfinite(d_split2) else '',
        'D_odd': round(d_odd, 4) if _isfinite(d_odd) else '',
        'D_even': round(d_even, 4) if _isfinite(d_even) else '',
        'D_variant': variant,
        'D_1998_log': round(d1998, 4) if _isfinite(d1998) else '',
        'exclude': 'YES' if reasons else 'NO',
        'exclude_reason': '；'.join(reasons),
        'note': '；'.join(notes),
    }


# ---------------------------------------------------------------------------
# A8 逐词诊断 & 逐区块统计 & B9/C4 多测次分析
# ---------------------------------------------------------------------------
def compute_item_stats(runs_rows, rt_max=10000.0):
    """计算逐刺激词错误率与反应时统计（Greenwald et al., 2022 推荐 A8）。

    分别汇总：
      - b1_b2_single : 区块 1 与 2 的单类别分类试次（A8 试测判据：错误率 < 10%，平均 RT 600–800 ms）
      - combined     : 联合区块（3、4、6、7）试次，用于正式实验逐词排查
    """
    buckets = {}
    for rows in runs_rows:
        for r in rows:
            b = _int_or(r.get('block'), 0)
            kind = r.get('block_kind', '')
            pairing = r.get('pairing', '')
            if b in (1, 2) and kind in ('concept', 'attribute'):
                scope = 'b1_b2_single'
            elif pairing in ('compatible', 'incompatible'):
                scope = 'combined'
            else:
                continue
            key = (scope, r.get('trial_type', ''), r.get('stimulus', ''))
            rec = buckets.setdefault(key, dict(
                n_total=0, n_timed_out=0, n_gt_10s=0, n_err=0, n_non_to=0, rts=[]))
            rec['n_total'] += 1
            if str(r.get('timed_out') or '') == '1':
                rec['n_timed_out'] += 1
                continue
            rec['n_non_to'] += 1
            if str(r.get('first_key_correct')) != '1':
                rec['n_err'] += 1
            rt = _rt_ms(r.get('rt_correct'))
            if rt is None:
                continue
            if rt > rt_max:
                rec['n_gt_10s'] += 1
                continue
            rec['rts'].append(rt)

    out = []
    for (scope, ttype, stim), rec in buckets.items():
        err_rate = (rec['n_err'] / rec['n_non_to']) if rec['n_non_to'] else float('nan')
        rts = rec['rts']
        m_rt = st.mean(rts) if rts else float('nan')
        med_rt = st.median(rts) if rts else float('nan')
        sd_rt = st.stdev(rts) if len(rts) > 1 else (0.0 if len(rts) == 1 else float('nan'))

        flags = []
        if scope == 'b1_b2_single':
            if _isfinite(err_rate) and err_rate >= 0.10:
                flags.append('ERR>=10%')
            if _isfinite(m_rt) and m_rt > 800.0:
                flags.append('SLOW>800ms')
            status = ';'.join(flags) if flags else 'OK'
        else:
            status = 'HIGH_ERR>=10%' if (_isfinite(err_rate) and err_rate >= 0.10) else 'OK'

        out.append({
            'scope': scope,
            'trial_type': ttype,
            'stimulus': stim,
            'n_trials': rec['n_total'],
            'n_timed_out': rec['n_timed_out'],
            'n_gt_10s': rec['n_gt_10s'],
            'error_rate': round(err_rate, 4) if _isfinite(err_rate) else '',
            'mean_rt_ms': round(m_rt, 1) if _isfinite(m_rt) else '',
            'median_rt_ms': round(med_rt, 1) if _isfinite(med_rt) else '',
            'sd_rt_ms': round(sd_rt, 1) if _isfinite(sd_rt) else '',
            'a8_status': status,
        })

    out.sort(key=lambda x: (
        0 if x['scope'] == 'b1_b2_single' else 1,
        x['trial_type'],
        -(x['error_rate'] if isinstance(x['error_rate'], float) else -1.0),
        -(x['mean_rt_ms'] if isinstance(x['mean_rt_ms'], float) else -1.0),
    ))
    return out


def compute_block_stats(runs_rows, rt_max=10000.0):
    """计算逐区块错误率与反应时（用于检验速度-准确率权衡与 C1 报告）。"""
    buckets = {}
    for run_idx, rows in enumerate(runs_rows):
        for r in rows:
            b = _int_or(r.get('block'), 0)
            key = (b, r.get('block_kind', ''), r.get('pairing', ''))
            rec = buckets.setdefault(key, dict(runs=set(), n_non_to=0, n_err=0, rts=[]))
            rec['runs'].add(run_idx)
            if str(r.get('timed_out') or '') == '1':
                continue
            rec['n_non_to'] += 1
            if str(r.get('first_key_correct')) != '1':
                rec['n_err'] += 1
            rt = _rt_ms(r.get('rt_correct'))
            if rt is not None and rt <= rt_max:
                rec['rts'].append(rt)

    out = []
    for (b, kind, pairing), rec in sorted(buckets.items()):
        err_rate = (rec['n_err'] / rec['n_non_to']) if rec['n_non_to'] else float('nan')
        rts = rec['rts']
        m_rt = st.mean(rts) if rts else float('nan')
        med_rt = st.median(rts) if rts else float('nan')
        sd_rt = st.stdev(rts) if len(rts) > 1 else (0.0 if len(rts) == 1 else float('nan'))
        out.append({
            'block': b,
            'block_kind': kind,
            'pairing': pairing or '-',
            'n_runs': len(rec['runs']),
            'n_trials': rec['n_non_to'],
            'error_rate': round(err_rate, 4) if _isfinite(err_rate) else '',
            'mean_rt_ms': round(m_rt, 1) if _isfinite(m_rt) else '',
            'median_rt_ms': round(med_rt, 1) if _isfinite(med_rt) else '',
            'sd_rt_ms': round(sd_rt, 1) if _isfinite(sd_rt) else '',
        })
    return out


def compute_multisession_stats(results):
    """处理多测次数据：返回被试均值列表（B9）与重测信度 (r, N)（C4）。"""
    by_pid = {}
    for r in results:
        if r['exclude'] != 'NO' or not _isfinite(r.get('D1')):
            continue
        by_pid.setdefault(r['participant'], []).append(r)

    averaged = []
    s1_vals, s2_vals = [], []
    has_multi = any(len(v) >= 2 for v in by_pid.values())
    if not has_multi:
        return [], (float('nan'), 0)

    for pid, recs in sorted(by_pid.items()):
        recs.sort(key=lambda x: _int_or(x.get('session'), 1))
        ds = [float(x['D1']) for x in recs]
        sessions = ','.join(str(x.get('session', '1')) for x in recs)
        averaged.append({
            'participant': pid,
            'n_valid_sessions': len(ds),
            'sessions': sessions,
            'D1_mean': round(st.mean(ds), 4),
            'D1_sd': round(st.stdev(ds), 4) if len(ds) > 1 else '',
            'D1_min': round(min(ds), 4),
            'D1_max': round(max(ds), 4),
        })
        if len(ds) >= 2:
            s1_vals.append(ds[0])
            s2_vals.append(ds[1])

    r_tr, n_tr = pearson_r(s1_vals, s2_vals)
    return averaged, (r_tr, n_tr)


def compute_reliability_summary(results):
    """计算 Greenwald et al. (2022) 推荐 C3 的三种内部一致性估计。

    若样本包含重复测次，按每位被试的首次有效测次计算，确保样本观测相互独立。
    """
    valid_all = [r for r in results if r['exclude'] == 'NO' and _isfinite(r.get('D1'))]
    by_pid = {}
    for r in valid_all:
        pid = r['participant']
        prev = by_pid.get(pid)
        if prev is None or _int_or(r.get('session'), 1) < _int_or(prev.get('session'), 1):
            by_pid[pid] = r
    valid = list(by_pid.values())
    deduped = len(valid) != len(valid_all)

    def _pair_rel(k1, k2):
        r_val, n = pearson_r([x.get(k1) for x in valid], [x.get(k2) for x in valid])
        return dict(r=r_val, sb=spearman_brown(r_val), n=n)

    return {
        'method5_balanced': _pair_rel('D_split1', 'D_split2'),
        'method1_blocks': _pair_rel('D1a', 'D1b'),
        'method2_odd_even': _pair_rel('D_odd', 'D_even'),
        'first_session_only': deduped,
    }


def _group_breakdown(valid_results, field):
    groups = {}
    for r in valid_results:
        k = str(r.get(field) or '').strip()
        if not k:
            continue
        groups.setdefault(k, []).append(float(r['D1']))
    return groups


def format_report(results, opt, rel, multisess_avg, retest_info, item_stats):
    """生成可直接对照 Greenwald et al. (2022) C1–C4 撰写的文本摘要报告。"""
    lines = []
    lines.append('=' * 78)
    lines.append('IAT 计分与心理测量诊断报告（依据 Greenwald et al., 2022）')
    lines.append('=' * 78)
    pen_desc = '2×区块正确SD' if opt['error_penalty'] == '2sd' else ('%.0f ms' % float(opt['error_penalty']))
    lines.append('算法：Greenwald et al. (2022) 附录 B / Greenwald et al. (2003) 改进 D 算法')
    lines.append('参数：剔除 RT > %.0f ms；快速试次(<%.0f ms) > %.0f%% 剔除被试；%s；%s；advance 惩罚=%s'
                 % (opt['rt_max'], opt['fast_rt'], opt['fast_pct_limit'] * 100,
                    '删除 <400 ms 试次' if opt['delete_below_400'] else '保留 <400 ms 试次',
                    ('错误率 > %.0f%% 剔除' % (opt['error_rate_exclude'] * 100))
                    if opt['error_rate_exclude'] is not None else '不按错误率剔除（C2）',
                    pen_desc))
    lines.append('')

    n_all = len(results)
    pilot_rows = [r for r in results if r['exclude'] == 'PILOT']
    valid_rows = [r for r in results if r['exclude'] == 'NO' and _isfinite(r.get('D1'))]
    excl_rows = [r for r in results if r['exclude'] == 'YES']

    lines.append('[样本与剔除（C1 / C2）]')
    lines.append('  总测次数：%d    有效计分：%d    剔除：%d%s'
                 % (n_all, len(valid_rows), len(excl_rows),
                    ('    A8试测：%d' % len(pilot_rows)) if pilot_rows else ''))
    if excl_rows:
        for r in excl_rows:
            lines.append('    - 剔除 %s (S%s)：%s' % (r['participant'], r['session'], r['exclude_reason']))

    if valid_rows:
        ds = [float(r['D1']) for r in valid_rows]
        m_d = st.mean(ds)
        sd_d = st.stdev(ds) if len(ds) > 1 else 0.0
        med_d = st.median(ds)
        n_unique_valid = len({r['participant'] for r in valid_rows})
        sample_tag = ('有效测次 N = %d（来自 %d 名独立被试）' % (len(ds), n_unique_valid)
                      if n_unique_valid != len(ds) else '有效样本 N = %d' % len(ds))
        lines.append('')
        lines.append('[D 分数分布（%s）]' % sample_tag)
        lines.append('  均值 = %.4f，标准差 = %.4f，中位数 = %.4f，范围 = [%.4f, %.4f]'
                     % (m_d, sd_d, med_d, min(ds), max(ds)))

        # B1 / B2 / B11 / B12 分组核查
        for title, field in (('B1 联合任务顺序（T vs F）', 'order'),
                             ('B2 属性词侧别（L vs R）', 'attr_side'),
                             ('B1×B2 四格单元（cb_cell）', 'cb_cell'),
                             ('B11 主试分布（experimenter）', 'experimenter'),
                             ('B12 既往 IAT 经验（prior_iat）', 'prior_iat')):
            grp = _group_breakdown(valid_rows, field)
            if len(grp) >= 2:
                parts = []
                for k, vals in sorted(grp.items()):
                    sd_g = st.stdev(vals) if len(vals) > 1 else 0.0
                    parts.append('%s: n=%d, M=%.3f, SD=%.3f' % (k, len(vals), st.mean(vals), sd_g))
                lines.append('  %s -> %s' % (title, ' | '.join(parts)))

        # C3 内部一致性信度
        lines.append('')
        c3_note = '（多测次样本取每人首次有效测次以保证独立性）' if rel.get('first_session_only') else ''
        lines.append('[内部一致性信度（Greenwald et al., 2022 推荐 C3）%s]' % c3_note)
        for label, key in (
            ('方案 5（四类别×时间均衡 ABBA 分半，推荐最高精度）', 'method5_balanced'),
            ('方案 1（D1a 区块3&6 vs D1b 区块4&7，最简便）     ', 'method1_blocks'),
            ('方案 2（奇偶试次分半，作对照；注：交替下对应目标/属性）', 'method2_odd_even'),
        ):
            info = rel[key]
            if _isfinite(info['r']):
                lines.append('  %s：r = %.3f，Spearman-Brown = %.3f（N = %d）'
                             % (label, info['r'], info['sb'], info['n']))
            else:
                lines.append('  %s：样本量不足（需 N >= 3，当前配对 N = %d）' % (label, info['n']))

    # B9 / C4 多测次与重测信度
    if multisess_avg:
        r_tr, n_tr = retest_info
        avg_ds = [float(x['D1_mean']) for x in multisess_avg]
        lines.append('')
        lines.append('[重复施测与重测信度（推荐 B9 / C4）]')
        lines.append('  已生成被试均值文件 participant_averaged.csv（共 %d 人；均值 = %.4f，SD = %.4f）'
                     % (len(multisess_avg), st.mean(avg_ds),
                        st.stdev(avg_ds) if len(avg_ds) > 1 else 0.0))
        if _isfinite(r_tr):
            lines.append('  第 1 次 vs 第 2 次重测相关 r = %.3f（配对 N = %d）' % (r_tr, n_tr))
        else:
            lines.append('  配对重测人数不足（需 >= 3 人，当前 N = %d）' % n_tr)

    # A8 刺激词预警
    a8_flagged = [x for x in item_stats if x['scope'] == 'b1_b2_single' and x['a8_status'] != 'OK']
    if item_stats:
        lines.append('')
        lines.append('[A8 刺激词核查（区块 1 & 2 单类别分类，标准：错误率 < 10%，平均 RT <= 800 ms）]')
        if a8_flagged:
            for x in a8_flagged:
                lines.append('  [!] %s「%s」：错误率=%.1f%%，均值RT=%s ms，中位数=%s ms（%s）'
                             % (x['trial_type'], x['stimulus'],
                                (x['error_rate'] * 100) if isinstance(x['error_rate'], float) else 0.0,
                                x['mean_rt_ms'], x['median_rt_ms'], x['a8_status']))
        else:
            b12_n = sum(1 for x in item_stats if x['scope'] == 'b1_b2_single')
            if b12_n:
                lines.append('  [OK] 全部 %d 个刺激词在区块 1 & 2 中均满足错误率 < 10%% 且均值 RT <= 800 ms' % b12_n)
            else:
                lines.append('  （数据中未包含区块 1 & 2 单类别试次）')

    lines.append('=' * 78)
    return '\n'.join(lines)


def _write_csv(path, fieldnames, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')
        except Exception:
            pass

    ap = argparse.ArgumentParser(description='IAT 计分与诊断（Greenwald et al., 2022 附录 B / C1–C4）')
    ap.add_argument('files', nargs='*', help='要计分的 csv 文件；留空则扫描 --data 目录')
    ap.add_argument('--config', default=None,
                    help='读取 scoring 参数的配置文件路径（默认读取程序同目录 config.yaml）')
    ap.add_argument('--data', default=os.path.join(BASE_DIR, 'data'))
    ap.add_argument('--out', default=None)
    ap.add_argument('--error-rate-exclude', type=float, default=None,
                    help='错误率超过该比例则剔除被试（默认不启用，符合 C2）')
    ap.add_argument('--delete-below-400', action='store_true',
                    help='删除快于 400ms 的试次（D2 / D5 / D6 变体）')
    ap.add_argument('--penalty', default=None,
                    help='advance 模式错误惩罚：填毫秒数（如 600，D4/D6）或 2sd（D3/D5）')
    ap.add_argument('--no-extra-reports', action='store_true',
                    help='只输出 processed.csv，不生成 item_stats/block_stats/report.txt')
    args = ap.parse_args()

    try:
        opt = load_options(args)
    except ValueError as e:
        sys.exit('参数错误：%s' % e)

    out = args.out or os.path.join(args.data, 'processed.csv')
    out_dir = os.path.dirname(os.path.abspath(out))
    out_abs = os.path.abspath(out)

    skip_prefixes = ('processed', 'item_stats', 'block_stats', 'participant_averaged')
    if args.files:
        paths = [p for p in args.files if os.path.abspath(p) != out_abs]
    else:
        paths = [p for p in sorted(glob.glob(os.path.join(args.data, '*.csv')))
                 if os.path.abspath(p) != out_abs
                 and not os.path.basename(p).startswith(skip_prefixes)]

    if not paths:
        if args.files:
            sys.exit('没有找到可计分的输入文件（指定文件与输出路径相同或列表为空）。')
        sys.exit('没有找到数据文件（%s 下没有 csv）。' % args.data)

    # 按 (participant, session) 分组：不同测次保留以支持 B9 / C4；同测次多文件取试次较多者
    by_key = {}
    for p in paths:
        if not os.path.exists(p):
            print('跳过 %s：文件不存在' % p)
            continue
        try:
            rows = load_rows([p])
        except (UnicodeDecodeError, csv.Error, OSError) as e:
            print('跳过 %s：无法按 UTF-8 读取（%s；如曾用 Excel/WPS 另存可能已转为 GBK）'
                  % (os.path.basename(p), type(e).__name__))
            continue
        if not rows:
            continue
        missing = REQUIRED_COLS - set(rows[0].keys())
        if missing:
            print('跳过 %s：不是 IAT 数据文件（缺少列 %s）'
                  % (os.path.basename(p), '、'.join(sorted(missing))))
            continue
        pid = str(rows[0].get('participant') or os.path.basename(p).split('_')[0]).strip()
        sess = str(rows[0].get('session') or '1').strip() or '1'
        key = (pid, sess)
        prev = by_key.get(key)
        if prev is None:
            by_key[key] = rows
        else:
            keep, drop = (rows, prev) if len(rows) > len(prev) else (prev, rows)
            print('警告：被试 %s（测次 %s）有多个数据文件，只使用试次较多的那份（%d 行，忽略 %d 行）'
                  % (pid, sess, len(keep), len(drop)))
            by_key[key] = keep

    if not by_key:
        src_desc = '指定文件' if args.files else ('%s 下的 csv' % args.data)
        print('没有可计分的有效 IAT 数据行（%s 可能均不存在、为空文件或非 IAT 格式）。' % src_desc)
        return 1

    sorted_items = sorted(by_key.items(), key=lambda kv: (kv[0][0], _int_or(kv[0][1], 1)))
    results = [score_participant(pid, rows, opt) for (pid, _), rows in sorted_items]

    fields = [
        'participant', 'session', 'order', 'attr_side', 'cb_cell', 'experimenter',
        'prior_iat', 'layout', 'n_test_trials', 'n_dropped_gt_10s', 'n_timed_out',
        'accuracy', 'error_rate', 'pct_fast', 'mean_rt_compatible',
        'mean_rt_incompatible', 'D1', 'D1a', 'D1b', 'D_split1', 'D_split2',
        'D_odd', 'D_even', 'D_variant', 'D_1998_log', 'exclude',
        'exclude_reason', 'note',
    ]
    _write_csv(out, fields, results)

    # 逐词与逐区块统计仅使用未被剔除（或 A8 试测）的测次，避免乱按数据污染词表诊断
    kept_runs = [rows for ((_, _), rows), res in zip(sorted_items, results)
                 if res['exclude'] in ('NO', 'PILOT')]
    if not kept_runs:
        kept_runs = [rows for (_, _), rows in sorted_items]

    item_stats = compute_item_stats(kept_runs, rt_max=float(opt['rt_max']))
    block_stats = compute_block_stats(kept_runs, rt_max=float(opt['rt_max']))
    rel = compute_reliability_summary(results)
    multisess_avg, retest_info = compute_multisession_stats(results)
    report_txt = format_report(results, opt, rel, multisess_avg, retest_info, item_stats)

    if not args.no_extra_reports:
        if item_stats:
            _write_csv(
                os.path.join(out_dir, 'item_stats.csv'),
                ['scope', 'trial_type', 'stimulus', 'n_trials', 'n_timed_out',
                 'n_gt_10s', 'error_rate', 'mean_rt_ms', 'median_rt_ms',
                 'sd_rt_ms', 'a8_status'],
                item_stats)
        if block_stats:
            _write_csv(
                os.path.join(out_dir, 'block_stats.csv'),
                ['block', 'block_kind', 'pairing', 'n_runs', 'n_trials',
                 'error_rate', 'mean_rt_ms', 'median_rt_ms', 'sd_rt_ms'],
                block_stats)
        if multisess_avg:
            _write_csv(
                os.path.join(out_dir, 'participant_averaged.csv'),
                ['participant', 'n_valid_sessions', 'sessions',
                 'D1_mean', 'D1_sd', 'D1_min', 'D1_max'],
                multisess_avg)
        with open(os.path.join(out_dir, 'report.txt'), 'w', encoding='utf-8') as f:
            f.write(report_txt + '\n')

    # 控制台简表 + 诊断报告
    print('%-10s %-3s %-4s %6s %7s %7s %8s %8s %s'
          % ('被试', '次', '单元', '试次', '正确率', '快速%', 'D值', 'D1998', '状态'))
    print('-' * 78)
    for r in results:
        print('%-10s %-3s %-4s %6s %7s %7s %8s %8s %s'
              % (r['participant'], r['session'], r['cb_cell'] or r['order'],
                 r['n_test_trials'], r['accuracy'], r['pct_fast'],
                 r['D1'], r['D_1998_log'], r['exclude_reason'] or r['exclude']))
    print()
    print(report_txt)
    print('结果已写入：%s' % out)
    if not args.no_extra_reports:
        print('附加诊断：%s（item_stats.csv / block_stats.csv / report.txt）' % out_dir)
    return 0


if __name__ == '__main__':
    sys.exit(main())
