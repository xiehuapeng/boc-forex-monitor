# boc-forex-monitor

一个基于中国银行外汇牌价页面的轻量监控脚本。

当前仓库主要包含：

- `scripts/boc_forex_check.py`

它会抓取中国银行外汇牌价页面：

- <https://www.boc.cn/sourcedb/whpj/>

然后提取并比较以下币种的目标字段：

- 英镑：`现汇卖出价`
- 日元：`现汇卖出价`
- 韩国元：`现汇卖出价`
- 港币：`现汇买入价`

---

## 功能说明

脚本会把当前抓取结果与上一次基准值做比较，并输出 JSON。

### 当前告警规则

- 英镑 **下跌超过 0.5** → 告警
- 英镑 **上涨超过 0.5** → 告警
- 港币 **上涨超过 0.5** → 告警

如果没有可比较的基准线，脚本会先建立基准线，不触发告警。

---

## 运行环境

需要：

- Python 3

脚本仅使用 Python 标准库，不依赖第三方包。

---

## 如何运行

在仓库根目录执行：

```bash
python3 scripts/boc_forex_check.py
```

---

## 输出说明

脚本会输出一行 JSON，常见状态包括：

### 1. `baseline-updated`
首次运行，或当前基准线不可用时，更新基准线。

示例：

```json
{
  "status": "baseline-updated",
  "summary": "..."
}
```

### 2. `ok`
本次抓取成功，但未触发告警。

示例：

```json
{
  "status": "ok",
  "summary": "...",
  "deltas": {
    "英镑": 0.12
  }
}
```

### 3. `trigger`
达到告警阈值。

示例：

```json
{
  "status": "trigger",
  "summary": "...",
  "triggerSummary": "...",
  "triggers": [
    {
      "code": "GBP_RISE_0_5"
    }
  ]
}
```

### 4. `error`
抓取失败或解析失败。

这类错误会输出到 stderr。

---

## 状态文件

脚本默认在当前工作目录下读写：

- `.openclaw-state/boc-forex-alerts.json`：当前基准线
- `.openclaw-state/boc-forex-alerts-trigger.json`：最近一次触发记录

这些文件通常不建议提交到 Git。

---

## 运行逻辑

1. 抓取 BOC 页面
2. 解析目标币种和对应牌价字段
3. 与上一轮基准值比较
4. 判断是否达到触发阈值
5. 无论是否触发，都滚动更新基准线
6. 输出 JSON 结果

---

## 注意事项

- 页面结构如果发生变化，解析逻辑可能需要调整
- 该脚本适合配合定时任务使用，例如每 5 分钟执行一次
- 仓库当前只保留核心脚本与说明文档，运行时产生的本地状态文件已通过 `.gitignore` 排除
