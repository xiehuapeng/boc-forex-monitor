#!/usr/bin/env python3
# Lightweight BOC forex fetch + compare script (Python version)
# - Fetches https://www.boc.cn/sourcedb/whpj/
# - Extracts GBP/JPY/KRW/HKD values per spec
#   GBP/JPY/KRW -> 现汇卖出价 (3rd numeric)
#   HKD         -> 现汇买入价 (1st numeric)
# - Baseline file: .openclaw-state/boc-forex-alerts.json
# - Trigger file:  .openclaw-state/boc-forex-alerts-trigger.json
# - Exit codes:
#   0 = no trigger (including baseline-only update)
#   10 = threshold triggered (details written to trigger file)
#   2 = fetch/parse error

import json
import os
import re
import sys
from datetime import datetime, timezone
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

STATE_DIR = os.path.abspath(os.path.join(os.getcwd(), '.openclaw-state'))
BASELINE_PATH = os.path.join(STATE_DIR, 'boc-forex-alerts.json')
TRIGGER_PATH = os.path.join(STATE_DIR, 'boc-forex-alerts-trigger.json')
URL = 'https://www.boc.cn/sourcedb/whpj/'


def ensure_dir(path: str) -> None:
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)


def strip_tags(html: str) -> str:
    # Remove script/style
    html = re.sub(r'<script[\s\S]*?</script>', ' ', html, flags=re.IGNORECASE)
    html = re.sub(r'<style[\s\S]*?</style>', ' ', html, flags=re.IGNORECASE)
    # Remove tags
    html = re.sub(r'<[^>]+>', ' ', html)
    # Normalize whitespace
    html = html.replace('\u00A0', ' ')
    html = re.sub(r'[\t\r\n]+', ' ', html)
    html = re.sub(r'\s{2,}', ' ', html)
    return html.strip()


def parse_table_rows(html: str):
    # naive split by </tr>, works for this fixed table
    parts = re.split(r'<\s*/\s*tr\s*>', html, flags=re.IGNORECASE)
    return [p.strip() for p in parts if p.strip()]


def extract_row_values(row_html: str):
    text = strip_tags(row_html)
    tokens = [t for t in text.split(' ') if t]
    if len(tokens) < 8:
        return None
    # find first numeric token
    first_num_idx = -1
    for i, t in enumerate(tokens):
        if re.match(r'^(\d+)(\.\d+)?$', t):
            first_num_idx = i
            break
    if first_num_idx < 0:
        return None
    name = ''.join(tokens[:first_num_idx])
    nums_tokens = tokens[first_num_idx:]
    nums = []
    for t in nums_tokens:
        if re.match(r'^(\d+)(\.\d+)?$', t):
            nums.append(float(t))
        else:
            break
    if len(nums) < 5:
        return None
    rest = ' '.join(nums_tokens[len(nums):])
    m_date = re.search(r'(\d{4}/\d{2}/\d{2})', rest)
    m_time = re.search(r'(\d{2}:\d{2}:\d{2})', rest)
    pub_date = m_date.group(1) if m_date else None
    pub_time = m_time.group(1) if m_time else None
    return {
        'name': name,
        'cols': {
            'xh_buy': nums[0],   # 现汇买入价
            'xc_buy': nums[1],   # 现钞买入价
            'xh_sell': nums[2],  # 现汇卖出价
            'xc_sell': nums[3],  # 现钞卖出价
            'boc_avg': nums[4],  # 中行折算价
        },
        'pubDate': pub_date,
        'pubTime': pub_time,
    }


def fetch_html() -> str:
    req = Request(URL, headers={'User-Agent': 'Mozilla/5.0 (OpenClaw forex monitor)'})
    with urlopen(req, timeout=20) as resp:
        if resp.status != 200:
            raise RuntimeError(f'HTTP {resp.status}')
        data = resp.read()
    # BOC uses GBK; but python should detect; fallback to utf-8
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        try:
            return data.decode('gbk')
        except UnicodeDecodeError:
            return data.decode('latin1', errors='ignore')


def pick_monitored_value(row):
    name = row['name']
    cols = row['cols']
    if '英镑' in name:
        return {'col': '现汇卖出价', 'value': cols['xh_sell']}
    if '日元' in name:
        return {'col': '现汇卖出价', 'value': cols['xh_sell']}
    if '韩国元' in name:
        return {'col': '现汇卖出价', 'value': cols['xh_sell']}
    if '港币' in name:
        return {'col': '现汇买入价', 'value': cols['xh_buy']}
    return None


def load_baseline():
    try:
        with open(BASELINE_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        return None


def save_baseline(data):
    ensure_dir(STATE_DIR)
    with open(BASELINE_PATH, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def save_trigger(payload):
    ensure_dir(STATE_DIR)
    with open(TRIGGER_PATH, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def to_fixed_trim(n: float, digits: int = 4) -> float:
    fmt = f'{{:.{digits}f}}'.format(n)
    return float(fmt)


def build_summary(picked):
    # 尝试用英镑或港币的时间作为页面时间
    pub_date = None
    pub_time = None
    for key in ['英镑', '港币', '日元', '韩国元']:
        if key in picked:
            pub_date = picked[key].get('pubDate')
            pub_time = picked[key].get('pubTime')
            if pub_date or pub_time:
                break
    parts = []
    if '英镑' in picked:
        parts.append(f"英镑（现汇卖出）：{picked['英镑']['value']}")
    if '日元' in picked:
        parts.append(f"日元（现汇卖出）：{picked['日元']['value']}")
    if '韩国元' in picked:
        parts.append(f"韩国元（现汇卖出）：{picked['韩国元']['value']}")
    if '港币' in picked:
        parts.append(f"港币（现汇买入）：{picked['港币']['value']}")
    main = '；'.join(parts)
    if pub_date or pub_time:
        ts = ' '.join([x for x in [pub_date, pub_time] if x])
        return f'「BOC 当前汇率」{main}；页面时间 {ts}；来源 {URL}'
    return f'「BOC 当前汇率」{main}；来源 {URL}'


def build_trigger_summaries(triggers):
    lines = []
    for t in triggers:
        pub_date = t.get('pubDate')
        pub_time = t.get('pubTime')
        ts = ' '.join([x for x in [pub_date, pub_time] if x]) if (pub_date or pub_time) else ''
        line = f"「中国银行外汇牌价 5 分钟监控提醒」{t['currency']}（{t['column']}）：上次 {t['previous']} → 本次 {t['current']}，变化 {t['change']}"
        if ts:
            line += f"；页面时间 {ts}"
        line += f"。来源：{URL}"
        lines.append(line)
    return '\n'.join(lines)


def main():
    try:
        html = fetch_html()
        rows_html = parse_table_rows(html)
        rows = []
        for r in rows_html:
            v = extract_row_values(r)
            if v:
                rows.append(v)

        targets = ['英镑', '日元', '韩国元', '港币']
        picked = {}
        for t in targets:
            row = next((x for x in rows if t in x['name']), None)
            if not row:
                continue
            sel = pick_monitored_value(row)
            if not sel:
                continue
            picked[t] = {
                'name': row['name'],
                'column': sel['col'],
                'value': sel['value'],
                'pubDate': row['pubDate'],
                'pubTime': row['pubTime'],
            }

        if len(picked) < 2:
            raise RuntimeError('ParseError: not enough currency rows parsed')

        baseline = load_baseline()
        now_iso = datetime.now(timezone.utc).isoformat()

        establish_baseline = baseline is None
        if baseline is not None:
            for k, v in picked.items():
                b = baseline.get(k)
                if not b or b.get('column') != v['column']:
                    establish_baseline = True
                    break

        summary = build_summary(picked)

        if establish_baseline:
            save_baseline({**picked, '_meta': {'timestamp': now_iso}})
            out = {
                'status': 'baseline-updated',
                'timestamp': now_iso,
                'url': URL,
                'picked': picked,
                'summary': summary,
            }
            print(json.dumps(out, ensure_ascii=False))
            return 0

        # compare
        deltas = {}
        for k, v in picked.items():
            if k not in baseline:
                continue
            prev_v = baseline[k]['value']
            deltas[k] = to_fixed_trim(v['value'] - prev_v, 6)

        triggers = []
        # 英镑跌/涨 0.5
        if '英镑' in picked and '英镑' in baseline:
            prev_v = baseline['英镑']['value']
            cur_v = picked['英镑']['value']
            drop = to_fixed_trim(prev_v - cur_v, 6)
            rise = to_fixed_trim(cur_v - prev_v, 6)
            if drop > 0.5:
                triggers.append({
                    'code': 'GBP_DROP_0_5',
                    'currency': '英镑',
                    'column': picked['英镑']['column'],
                    'previous': prev_v,
                    'current': cur_v,
                    'change': -drop,
                    'pubDate': picked['英镑']['pubDate'],
                    'pubTime': picked['英镑']['pubTime'],
                })
            if rise > 0.5:
                triggers.append({
                    'code': 'GBP_RISE_0_5',
                    'currency': '英镑',
                    'column': picked['英镑']['column'],
                    'previous': prev_v,
                    'current': cur_v,
                    'change': rise,
                    'pubDate': picked['英镑']['pubDate'],
                    'pubTime': picked['英镑']['pubTime'],
                })
        # 港币涨 0.5
        if '港币' in picked and '港币' in baseline:
            prev_v = baseline['港币']['value']
            cur_v = picked['港币']['value']
            rise = to_fixed_trim(cur_v - prev_v, 6)
            if rise > 0.5:
                triggers.append({
                    'code': 'HKD_RISE_0_5',
                    'currency': '港币',
                    'column': picked['港币']['column'],
                    'previous': prev_v,
                    'current': cur_v,
                    'change': rise,
                    'pubDate': picked['港币']['pubDate'],
                    'pubTime': picked['港币']['pubTime'],
                })

        # rolling baseline
        save_baseline({**picked, '_meta': {'timestamp': now_iso}})

        if not triggers:
            out = {
                'status': 'ok',
                'timestamp': now_iso,
                'url': URL,
                'picked': picked,
                'deltas': deltas,
                'summary': summary,
            }
            print(json.dumps(out, ensure_ascii=False))
            return 0

        trigger_summary = build_trigger_summaries(triggers)
        payload = {
            'status': 'trigger',
            'timestamp': now_iso,
            'url': URL,
            'picked': picked,
            'deltas': deltas,
            'triggers': triggers,
            'summary': summary,
            'triggerSummary': trigger_summary,
            'note': 'This file indicates BOC forex threshold was triggered. Another job may read this and send a short Feishu message.',
        }
        save_trigger(payload)
        print(json.dumps(payload, ensure_ascii=False))
        return 10

    except (HTTPError, URLError) as e:
        msg = f'HTTPError: {e}'
    except Exception as e:  # noqa: BLE001
        msg = f'{e.__class__.__name__}: {e}'

    # error path
    err_out = {'status': 'error', 'error': msg}
    print(json.dumps(err_out, ensure_ascii=False), file=sys.stderr)
    return 2


if __name__ == '__main__':
    code = main()
    sys.exit(code)
