# -*- coding: utf-8 -*-
"""累积回归用例：种子确定性、计分边界、等长区块配对、D3(2SD)、C3/C4 信度、A8 诊断与脏数据容错。"""
import argparse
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
CFG = os.path.join(BASE, 'config.yaml')
fail = []


def check(name, cond, extra=''):
    print(('  [OK] ' if cond else '  [FAIL] ') + name + (('  ' + str(extra)) if not cond else ''))
    if not cond:
        fail.append(name)


def rows_block(block, pairing, rts, correct=True, mode='correct', size=20, timed=False,
               pid='T001', order='T', session='1', block_kind='combined', trial_types=None,
               stimuli=None):
    """构造区块试次；correct 可为 bool 或错误下标集合；timed 可为 True 或超时下标集合。"""
    out = []
    timed_idx = set(range(len(rts))) if timed is True else set(timed or ())
    err_idx = set() if correct is True else (set(range(len(rts))) if correct is False else set(correct))
    default_tts = ['concept_1', 'attribute_1', 'concept_2', 'attribute_2']
    for i, ms in enumerate(rts, 1):
        is_cor = (i - 1) not in err_idx
        tt = trial_types[i - 1] if trial_types else default_tts[(i - 1) % 4]
        stim = stimuli[i - 1] if stimuli else ('word_%s_%d' % (tt, (i - 1) % 2))
        out.append(dict(
            participant=pid, order=order, layout='std7', block=block,
            block_kind=block_kind, pairing=pairing, error_mode=mode, block_trials=size,
            trial_in_block=i, trial_type=tt, stimulus=stim, stim_side='left',
            correct_key='e', first_key='e' if is_cor else 'i',
            first_key_correct=1 if is_cor else 0,
            rt_first='%.4f' % (ms / 1000.0),
            rt_correct='' if (i - 1) in timed_idx else '%.4f' % (ms / 1000.0),
            n_errors=0 if is_cor else 1,
            timed_out=1 if (i - 1) in timed_idx else 0,
            timestamp='2026-11-22T10:00:00',
            session=session,
        ))
    return out


def score(rows, pid='T001', penalty=None, delete_below_400=False, error_rate_exclude=None):
    args = argparse.Namespace(
        error_rate_exclude=error_rate_exclude,
        delete_below_400=delete_below_400,
        penalty=penalty,
    )
    return S.score_participant(pid, rows, S.load_options(args))


print('1) 固定种子两次生成一致')
cfg = R.load_config(CFG)
b1 = R.build_blocks(cfg, 'T', random.Random(11))
b2 = R.build_blocks(cfg, 'T', random.Random(11))
same = all([t['word'] for t in x['trials']] == [t['word'] for t in y['trials']] for x, y in zip(b1, b2))
check('同种子结果一致', same)

print('2) 全对数据的计分边界')
rows = rows_block(3, 'compatible', [600] * 20) + rows_block(6, 'incompatible', [900] * 20)
r = score(rows)
check('同值数据不崩', isinstance(r, dict))
check('同值数据 D 可算且为有限正值', isinstance(r.get('D1'), float) and 0 < r['D1'] < 3, r.get('D1'))

print('3) 异常反应时（>10 秒）剔除与计数')
rows = (rows_block(3, 'compatible', [600] * 19 + [11000]) +
        rows_block(6, 'incompatible', [900] * 20))
r = score(rows)
check('D1 可算', str(r.get('D1')) not in ('', 'None'), r.get('D1'))
check('记录 n_dropped_gt_10s = 1', r.get('n_dropped_gt_10s') == 1, r.get('n_dropped_gt_10s'))

print('4) 快速试次占比超一成 -> 剔除被试（附录 B 第 5 步）')
rows = (rows_block(3, 'compatible', [200] * 5 + [700] * 15) +
        rows_block(6, 'incompatible', [900] * 20))
r = score(rows)
check('被标记剔除', str(r.get('exclude')) == 'YES', (r.get('exclude'), r.get('exclude_reason')))

print('5) 高错误率（35%）默认不剔除仅提醒（推荐 C2）')
rows = (rows_block(3, 'compatible', [700] * 20, correct={0, 1, 2, 3, 4, 5, 6}) +
        rows_block(6, 'incompatible', [900] * 20, correct={0, 1, 2, 3, 4, 5, 6}))
r = score(rows)
check('35% 错误率默认不剔除', r.get('exclude') == 'NO', (r.get('exclude'), r.get('exclude_reason')))
check('note 中给出高错误率提示', '错误率' in (r.get('note') or ''), r.get('note'))

print('6) 超时试次不进计分')
rows = (rows_block(3, 'compatible', [700] * 20, timed={15, 16, 17, 18, 19}) +
        rows_block(6, 'incompatible', [900] * 20))
r = score(rows)
check('D1 可算且记录 n_timed_out = 5', isinstance(r.get('D1'), float) and r.get('n_timed_out') == 5,
      (r.get('D1'), r.get('n_timed_out')))

print('7) 修复关键 Bug：两个联合区块试次数相同时不被覆盖（附录 B 第 3 步）')
rows_eq = (
    rows_block(3, 'compatible', [600, 650] * 10, size=20) +
    rows_block(4, 'compatible', [500, 550] * 10, size=20) +
    rows_block(6, 'incompatible', [900, 950] * 10, size=20) +
    rows_block(7, 'incompatible', [1000, 1050] * 10, size=20)
)
r_eq = score(rows_eq)
check('同长度四块按序号配对为两段 SD', r_eq.get('D_variant') == 'D1(两段SD)', r_eq.get('D_variant'))
check('D1a 与 D1b 均有限且不同',
      isinstance(r_eq.get('D1a'), float) and isinstance(r_eq.get('D1b'), float) and r_eq['D1a'] != r_eq['D1b'],
      (r_eq.get('D1a'), r_eq.get('D1b')))

print('8) advance 模式 D3（2×SD 惩罚）与 D4（600ms 惩罚）精确验证')
# Block 3 正确试次 [600, 800, 600, 800] -> mean=700, stdev=sqrt(40000/3)=115.4700538
# 1 个错误试次：D3 替换为 700 + 2*115.47005 = 930.9401；D4 替换为 700 + 600 = 1300
rows_adv = (
    rows_block(3, 'compatible', [600, 800, 600, 800, 500], correct={4}, mode='advance', size=5) +
    rows_block(6, 'incompatible', [1000, 1100, 1000, 1100, 1050], correct=True, mode='advance', size=5)
)
r_d3 = score(rows_adv, penalty='2sd')
r_d4 = score(rows_adv, penalty='600')
check('D3 变体标注正确', str(r_d3.get('D_variant')).startswith('D3'), r_d3.get('D_variant'))
check('D4 变体标注正确', str(r_d4.get('D_variant')).startswith('D4'), r_d4.get('D_variant'))
check('D3 与 D4 结果有预期差异（600ms > 2SD 时 D4 更小）',
      isinstance(r_d3['D1'], float) and isinstance(r_d4['D1'], float) and r_d3['D1'] > r_d4['D1'],
      (r_d3['D1'], r_d4['D1']))

print('9) C3 内部一致性（方案 1 / 2 / 5）与 B9/C4 多测次重测信度')
rng = random.Random(123)
sim_results = []
for idx, true_eff in enumerate([-0.6, -0.2, 0.1, 0.4, 0.8, 1.2], 1):
    pid = 'T%03d' % idx
    for sess in ('1', '2'):
        gap = 180.0 * true_eff
        r_all = (
            rows_block(3, 'compatible', [max(420, 700 - gap / 2 + rng.gauss(0, 60)) for _ in range(20)],
                       pid=pid, session=sess, size=20) +
            rows_block(4, 'compatible', [max(420, 700 - gap / 2 + rng.gauss(0, 60)) for _ in range(40)],
                       pid=pid, session=sess, size=40) +
            rows_block(6, 'incompatible', [max(420, 700 + gap / 2 + rng.gauss(0, 60)) for _ in range(20)],
                       pid=pid, session=sess, size=20) +
            rows_block(7, 'incompatible', [max(420, 700 + gap / 2 + rng.gauss(0, 60)) for _ in range(40)],
                       pid=pid, session=sess, size=40)
        )
        sim_results.append(score(r_all, pid=pid))

rel = S.compute_reliability_summary(sim_results)
check('C3 方案 5 分半信度 > 0.7 且多测次按独立被试 N=6 计算',
      rel['method5_balanced']['sb'] > 0.7 and rel['method5_balanced']['n'] == 6 and rel['first_session_only'],
      rel['method5_balanced'])
check('C3 方案 1 分半信度 > 0.7 且 N=6', rel['method1_blocks']['sb'] > 0.7 and rel['method1_blocks']['n'] == 6,
      rel['method1_blocks'])
check('C3 方案 2 奇偶分半可计算且 N=6',
      math.isfinite(rel['method2_odd_even']['sb']) and rel['method2_odd_even']['n'] == 6,
      rel['method2_odd_even'])

avg_list, (r_tr, n_tr) = S.compute_multisession_stats(sim_results)
check('B9 生成 6 名被试的多测次均值', len(avg_list) == 6 and all(x['n_valid_sessions'] == 2 for x in avg_list))
check('C4 重测信度 r > 0.7（N=6）', n_tr == 6 and r_tr > 0.7, (r_tr, n_tr))

print('10) A8 逐词诊断标记（错误率 >= 10% 或均值 RT > 800ms）')
pilot_rows = (
    rows_block(1, '', [650] * 10, block_kind='concept', trial_types=['concept_1'] * 10,
               stimuli=['好词'] * 10, correct=True) +
    rows_block(1, '', [920] * 10, block_kind='concept', trial_types=['concept_1'] * 10,
               stimuli=['慢词'] * 10, correct=True) +
    rows_block(1, '', [700] * 10, block_kind='concept', trial_types=['concept_1'] * 10,
               stimuli=['易错词'] * 10, correct={0, 1})
)
istats = {x['stimulus']: x for x in S.compute_item_stats([pilot_rows])}
check('好词 A8 状态 = OK', istats['好词']['a8_status'] == 'OK', istats['好词'])
check('慢词标记 SLOW>800ms', 'SLOW>800ms' in istats['慢词']['a8_status'], istats['慢词'])
check('易错词标记 ERR>=10%', 'ERR>=10%' in istats['易错词']['a8_status'], istats['易错词'])

print('11) 缺列文件跳过而非中断')
with tempfile.TemporaryDirectory() as td:
    p = os.path.join(td, 'bad.csv')
    with open(p, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['participant', 'block'])
        w.writeheader()
        w.writerow(dict(participant='X', block='3'))
    try:
        rows = S.load_rows([p])
        ok = True
    except Exception:
        rows, ok = [], False
    check('读取不抛异常', ok)
    try:
        r = score(rows)
        ok2 = True
    except Exception:
        r, ok2 = None, False
    check('计分不抛异常', ok2)

print('12) 空 CSV 目录安全退出 & score.py --config 支持 high_error_flag: null')
with tempfile.TemporaryDirectory() as td:
    empty_p = os.path.join(td, 'T1_empty.csv')
    with open(empty_p, 'w', encoding='utf-8-sig', newline='') as f:
        csv.DictWriter(f, fieldnames=['participant', 'block']).writeheader()
    cfg_null = os.path.join(td, 'cfg_null.yaml')
    with open(cfg_null, 'w', encoding='utf-8') as f:
        f.write('scoring:\n  high_error_flag: null\n  error_penalty: 2sd\n')
    opt_null = S.load_options(argparse.Namespace(
        config=cfg_null, error_rate_exclude=None, delete_below_400=False, penalty=None))
    check('high_error_flag: null 不被默认值覆盖', opt_null['high_error_flag'] is None, opt_null)
    check('error_penalty: 2sd 经 --config 正确解析', opt_null['error_penalty'] == '2sd', opt_null)
    import subprocess
    cp = subprocess.run([sys.executable, os.path.join(BASE, 'score.py'), '--data', td],
                        capture_output=True, text=True, encoding='utf-8', errors='replace')
    check('全空 CSV 目录返回非零退出码且不生成空 processed.csv',
          cp.returncode == 1 and not os.path.exists(os.path.join(td, 'processed.csv')),
          (cp.returncode, cp.stdout))

print('13) score.py 容错：不存在的 --config 显式报错 & GBK 编码 CSV 安全跳过不崩溃')
with tempfile.TemporaryDirectory() as td:
    cp_no_cfg = subprocess.run(
        [sys.executable, os.path.join(BASE, 'score.py'),
         '--config', os.path.join(td, 'missing.yaml'), '--data', td],
        capture_output=True, text=True, encoding='utf-8', errors='replace')
    check('指定不存在的 --config 返回非零退出码并提示找不到配置文件',
          cp_no_cfg.returncode != 0 and '找不到' in (cp_no_cfg.stderr + cp_no_cfg.stdout),
          (cp_no_cfg.returncode, cp_no_cfg.stderr))

    gbk_p = os.path.join(td, 'excel_gbk.csv')
    with open(gbk_p, 'wb') as f:
        f.write('被试,数值\n张三,1\n'.encode('gbk'))
    cp_gbk = subprocess.run(
        [sys.executable, os.path.join(BASE, 'score.py'), '--data', td],
        capture_output=True, text=True, encoding='utf-8', errors='replace')
    check('目录中混入 GBK 编码 CSV 时优雅跳过不抛 Traceback',
          cp_gbk.returncode == 1 and 'Traceback' not in (cp_gbk.stderr + cp_gbk.stdout)
          and '跳过' in cp_gbk.stdout,
          (cp_gbk.returncode, cp_gbk.stdout, cp_gbk.stderr))

    nan_cfg = os.path.join(td, 'nan_cfg.yaml')
    with open(nan_cfg, 'w', encoding='utf-8') as f:
        f.write('scoring:\n  rt_max: .nan\n')
    try:
        S.load_options(argparse.Namespace(
            config=nan_cfg, error_rate_exclude=None, delete_below_400=False, penalty=None))
        nan_rejected = False
    except ValueError:
        nan_rejected = True
    check('score.py 拦截配置文件中的 NaN 参数', nan_rejected)

print('14) Esc 中途中止的未完成数据自动标记剔除（C1）')
rows_abort_b6 = (
    rows_block(3, 'compatible', [650] * 20, size=20) +
    rows_block(4, 'compatible', [650] * 40, size=40) +
    rows_block(6, 'incompatible', [900] * 10, size=20)
)
r_ab6 = score(rows_abort_b6)
check('区块 6 中途退出被标记 exclude=YES',
      r_ab6['exclude'] == 'YES' and '未完成' in r_ab6['exclude_reason'],
      (r_ab6['exclude'], r_ab6['exclude_reason']))

rows_abort_b7 = (
    rows_block(3, 'compatible', [650] * 20, size=20) +
    rows_block(4, 'compatible', [650] * 40, size=40) +
    rows_block(6, 'incompatible', [900] * 20, size=20) +
    rows_block(7, 'incompatible', [900] * 12, size=40)
)
r_ab7 = score(rows_abort_b7)
check('区块 7 未跑满（12/40）被标记 exclude=YES',
      r_ab7['exclude'] == 'YES' and '12/40' in r_ab7['exclude_reason'],
      (r_ab7['exclude'], r_ab7['exclude_reason']))

print()
if fail:
    print('未通过 %d 项：%s' % (len(fail), fail))
    sys.exit(1)
print('全部通过')
