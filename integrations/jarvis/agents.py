#!/usr/bin/env python3
"""Mirror QuantDinger's agent desk and strategy lab into an Agentic OS vault, and pass HUD decisions back.

Usage: agents.py <vault> | --self-test

Reads PostgreSQL. A decision goes through QuantDinger's own command, which checks it again and can only start simulation.
"""
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

USER_ID = int(os.environ.get("MULTI_AGENT_USER_ID", "1"))
# In speaking order, which is also the order on the HUD.
TITLES = {"technical": "技术分析师", "news": "消息分析师", "bull": "多头", "bear": "空头",
          "bull_rebuttal": "多头反驳", "bear_rebuttal": "空头反驳", "risk": "风控", "manager": "组合经理"}
VERDICTS = {"new": "测试中", "broken": "代码无法运行", "tested": "初筛未过", "screened": "终审中", "final_failed": "终审未过",
            "waiting": "通过，等你决定", "paper": "模拟盘运行", "rejected": "你已否决", "launch_failed": "模拟启动失败"}
PERIODS = ("2021–2022", "2023–2024")

SQL = f"""
select json_build_object(
  'account', (select row_to_json(a) from qd_agent_desk_accounts a where user_id = {USER_ID}),
  'mark', (select row_to_json(m) from (select ts, price, equity from qd_agent_desk_marks where user_id = {USER_ID} order by ts desc, id desc limit 1) m),
  'rounds', (select coalesce(json_agg(r order by id desc), '[]') from (select * from qd_agent_desk_rounds where user_id = {USER_ID} order by id desc limit 6) r),
  'batches', (select coalesce(json_agg(b order by id desc), '[]') from (select * from qd_strategy_lab_batches where user_id = {USER_ID} order by id desc limit 3) b),
  'counts', (select coalesce(json_object_agg(stage, n), '{{}}') from (select stage, count(*) n from qd_strategy_lab_ideas where user_id = {USER_ID} group by 1) c),
  'ideas', (select coalesce(json_agg(i order by id), '[]') from qd_strategy_lab_ideas i where user_id = {USER_ID} and (stage in ('waiting', 'launch_failed')
            or batch_id in (select id from qd_strategy_lab_batches where user_id = {USER_ID} order by id desc limit 3))),
  'sources', (select coalesce(json_object_agg(kind, n), '{{}}') from (select case when idea->>'source' ilike 'arxiv%' then 'arxiv'
            when idea->>'source' ilike 'github%' then 'github' else 'own' end kind, count(*) n from qd_strategy_lab_ideas where user_id = {USER_ID} group by 1) k),
  'tested', (select count(eras) from qd_strategy_lab_ideas where user_id = {USER_ID}))
"""


def write(path, text):
    """Replace atomically, and only on change: the HUD and Obsidian may read at any moment."""
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".tmp")
    part.write_text(text, encoding="utf-8")
    os.replace(part, path)


def desk_view(data):
    account, mark, last = data["account"], data["mark"], (data["rounds"] or [{}])[0]
    said, active = last.get("said") or {}, last.get("active") or []
    equity = mark["equity"] if mark else account["cash"]
    return {"status": last.get("status", ""), "started": last.get("started_at") or 0, "finished": last.get("finished_at") or 0,
            "updated": account["worker_seen_at"], "rating": last.get("rating") or "", "price": last.get("price") or (mark or {}).get("price") or 0,
            "equity": round(equity, 2), "weight": round(account["btc"] * mark["price"] / equity, 4) if mark else 0, "halted": account["halted"],
            "agents": [{"role": role, "title": title, "state": "done" if role in said else "thinking" if role in active else "waiting",
                        **said.get(role, {})} for role, title in TITLES.items()]}


def describe(row):
    """One idea as Markdown."""
    idea, final = row["idea"], row["final"]
    line = lambda label, r: (f"| {label} | {r['return']:+.1f}% | {r['hold_return']:+.1f}% | {r['sharpe']:.2f} | {r['hold_sharpe']:.2f} "
                             f"| {r['drawdown']:.1f}% | {r['trades']} | {r['win_rate']:.0f}% |")
    tests = [line(label, r) for label, r in zip(PERIODS, row["eras"] or [])] + ([line("终审", final)] if final else [])
    table = ("\n\n| 时段 | 收益 | 持有 BTC | 夏普 | 持有夏普 | 最大回撤 | 交易 | 胜率 |\n|---|---|---|---|---|---|---|---|\n" + "\n".join(tests)) if tests else ""
    return (f"## #{row['id']} {idea['name']}\n\n**{VERDICTS[row['stage']]}**" + (f"：{row['reason']}" if row["reason"] else "")
            + f"\n\n{idea['hypothesis']}\n\n周期 {idea['timeframe']}，止损 {idea['stop_loss_pct']:.0%}，来源：{idea['source']}" + table
            + f"\n\n```python\nP = { {p['name']: p['value'] for p in idea['params']} }\n\n{idea['code'].strip()}\n```")


def funnel(data):
    count = lambda *stages: sum(data["counts"].get(stage, 0) for stage in stages)
    passed = ("waiting", "paper", "rejected", "launch_failed")
    return {"ideas": sum(data["counts"].values()), "tested": data["tested"], "screened": count("screened", "final_failed", *passed),
            "passed": count(*passed), "paper": count("paper")}


def lab_view(data):
    last = (data["batches"] or [{}])[0]
    latest = [row for row in data["ideas"] if row["batch_id"] == last.get("id")]
    testing = next((row for row in latest if row["stage"] in ("new", "screened")), None)
    waiting = [row for row in data["ideas"] if row["stage"] in ("waiting", "launch_failed") and row["final"]][-5:]
    return {"status": "testing" if testing else {"proposing": "proposing", "error": "error"}.get(last.get("status"), "idle"),
            "now": testing["idea"]["name"] if testing else "", "alive": data["account"]["worker_seen_at"], "updated": data["account"]["worker_seen_at"],
            "funnel": funnel(data), "sources": data["sources"], "failed": sum(data["counts"].get(stage, 0) for stage in ("broken", "tested", "final_failed")),
            "waiting": [{"id": r["id"], "name": r["idea"]["name"], "stage": r["stage"], "reason": r["reason"] or "", "sharpe": r["final"]["sharpe"],
                         "return": r["final"]["return"], "hold": r["final"]["hold_return"], "drawdown": r["final"]["drawdown"], "report": describe(r)} for r in waiting],
            "latest": [{"id": r["id"], "name": r["idea"]["name"], "verdict": VERDICTS[r["stage"]]} for r in latest],
            "report": "\n\n".join(describe(r) for r in latest)}


def notes(data):
    """Vault notes of finished rounds and batches as {path: text}. They are written once, so edits in Obsidian stay."""
    out = {}
    for r in data["rounds"]:
        if r["status"] == "done" and r["said"]:
            when = datetime.fromtimestamp(r["finished_at"])
            out[f"多Agent/{when:%Y-%m-%d %H%M}.md"] = (
                f"---\ntype: multi-agent\nrating: {r['rating']}\nprice: {r['price']}\n---\n\n# 多 Agent 决策 {when:%Y-%m-%d %H:%M}\n\n"
                f"> 模拟盘。{r['rating']} | BTC {r['price']:,.1f} | {r['side'] or 'no trade'} | weight {r['weight']:.0%} (risk cap {r['risk_cap'] or 0:.0%})\n\n"
                + "\n\n".join(f"## {TITLES[k]}\n\n{r['said'][k]['report']}" for k in ("manager", *(t for t in TITLES if t != "manager")) if k in r["said"]) + "\n")
    for batch in data["batches"]:
        ideas = [row for row in data["ideas"] if row["batch_id"] == batch["id"]]
        if batch["status"] == "done" and ideas:
            when = datetime.fromtimestamp(batch["started_at"])
            out[f"策略实验室/{when:%Y-%m-%d %H%M}.md"] = (
                f"---\ntype: strategy-lab\nideas: {len(ideas)}\nwaiting: {sum(r['stage'] == 'waiting' for r in ideas)}\n---\n\n"
                f"# 策略实验室 {when:%Y-%m-%d %H:%M}\n\n" + "\n\n".join(describe(r) for r in ideas) + "\n")
    return out


def pass_decisions(metrics):
    """Buttons on the HUD leave one small file per decision."""
    for path in sorted(metrics.glob("strategy-lab-decision-*.json")):
        try:
            choice = json.loads(path.read_text(encoding="utf-8"))
            idea, decision = int(choice["id"]), {"approve": "approve", "reject": "reject"}[choice["decision"]]
        except (ValueError, KeyError, TypeError) as error:
            print(f"ignored {path.name}: {error}", flush=True)
            path.unlink()
            continue
        done = subprocess.run(["docker", "exec", "quantdinger-backend", "python", "-m", "app.commands.multi_agent", decision, str(idea)],
                              capture_output=True, text=True, timeout=120)
        print(f"#{idea} {decision}: {(done.stdout or done.stderr).strip().splitlines()[-1:]}", flush=True)
        path.unlink()


def main(vault):
    root = Path(vault)
    metrics = root / "system" / "metrics"
    pass_decisions(metrics)
    psql = 'psql -X -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    data = json.loads(subprocess.run(["docker", "exec", "-i", "quantdinger-db", "sh", "-c", psql], input=SQL, capture_output=True, text=True,
                                     timeout=60, check=True).stdout)
    if not data["account"]:
        return  # the desk is not enabled
    write(metrics / "multi-agent.json", json.dumps(desk_view(data), ensure_ascii=False))
    write(metrics / "strategy-lab.json", json.dumps(lab_view(data), ensure_ascii=False))
    for name, text in notes(data).items():
        if not (root / "QuantDinger" / name).exists():
            write(root / "QuantDinger" / name, text)


def self_test():
    result = {"return": 50.0, "hold_return": 40.0, "sharpe": 1.2, "hold_sharpe": 0.7, "drawdown": -20.0, "trades": 15, "win_rate": 50}
    idea = {"name": "n", "hypothesis": "h", "source": "own", "timeframe": "4h", "stop_loss_pct": 0.1, "params": [{"name": "k", "value": 2}], "code": "x"}
    row = {"id": 3, "batch_id": 9, "idea": idea, "stage": "waiting", "reason": None, "eras": [result, result], "final": result}
    said = {role: {"headline": "h", "report": role} for role in TITLES}
    data = {"account": {"cash": 500.0, "btc": 5.0, "halted": False, "worker_seen_at": 7}, "mark": {"ts": 1, "price": 100.0, "equity": 1000.0},
            "rounds": [{"status": "running", "said": {"technical": said["technical"]}, "active": ["news"]},
                       {"status": "done", "said": said, "active": [], "finished_at": 1797508800, "rating": "Buy", "price": 100.0, "side": None, "weight": 0.5, "risk_cap": 0.5}],
            "batches": [{"id": 9, "status": "done", "started_at": 1797508800}], "ideas": [row], "counts": {"waiting": 1, "tested": 2, "new": 1}, "tested": 3, "sources": {"own": 4}}
    view = desk_view(data)
    assert view["weight"] == 0.5 and [a["state"] for a in view["agents"]][:3] == ["done", "thinking", "waiting"]
    lab = lab_view(data)
    assert lab["status"] == "idle" and lab["waiting"][0]["sharpe"] == 1.2 and lab["failed"] == 2 and lab["funnel"] == {"ideas": 4, "tested": 3, "screened": 1, "passed": 1, "paper": 0}
    written = notes(data)
    assert len(written) == 2 and all("\n# " in text for text in written.values())
    print("agents.py self-test OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    elif len(sys.argv) == 2:
        main(sys.argv[1])
    else:
        sys.exit(__doc__)
