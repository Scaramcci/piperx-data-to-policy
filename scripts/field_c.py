"""Offline-only scorecard and artifact checks for the single C policy, 2026-12-17."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

MODEL = "fc2c98c864e139482ebd759e7685fe52b66043e35755d4eda0089cff3614336c"
BASE = "0eb11ca9587678c1d2ef8cf32807c29f8ce53a2bfdfc1aa4a4c96f16fca59b0f"
ROOT = Path(__file__).resolve().parents[1]
COLORS = {"红":"red", "黄":"yellow", "蓝":"blue"}
LAYOUTS = ("红黄蓝","黄蓝红","蓝红黄","蓝黄红","红蓝黄","黄红蓝")
ORDERS = ("红黄蓝","蓝红黄","黄蓝红") * 2
LIMIT = 120
CHOICES = (0,3,9,18)
OUTCOMES = ("成功","选错","未抓起","滑落","放置失败","超时","接管","中止","系统异常","未判定")
FIELDS = ("序号","左中右","目标","标准指令","结果","证据目录","备注")


def check_bundle(path):
    """Verify only files. No torch imports, GPU allocations or device access."""
    def read(p):
        return json.loads(p.read_text())
    run = path/"checkpoints/C_20261215"
    frozen = path/"outputs/P5-02/20261215"
    report = read(path/"outputs/P5-03/20261215/verified_C.json")
    plan = read(run/"plan.json")
    mark = read(run/"step_006000/checksums.json")
    if not (report["passed"] and report["group"] == plan["group"] == "C"
            and mark == read(run/"latest.json") and mark["folder"] == "step_006000"
            and mark["step"] == report["step"] == read(run/"finished.json")["step"] == 6000
            and report["expert"] == mark["expert"] == MODEL and report["base"] == plan["base"] == BASE
            and report["cache"] == plan["cache"] and plan["cache"]["episodes"] == 180):
        raise ValueError("C 组检查点或验证报告不匹配")
    expected = {path/"base/model.safetensors":BASE,
                run/"step_006000/expert.safetensors":MODEL,
                path/"paligemma_tokenizer.model":plan["cache"]["tokenizer"],
                run/"stats.json":plan["cache"]["stats"],
                frozen/"train_milk_pi05.py":plan["script"],
                frozen/"pi05_data.py":plan["cache"]["mapping"]}
    for file, digest in expected.items():
        h = hashlib.sha256()
        with file.open("rb") as f:
            for block in iter(lambda: f.read(8*1024*1024), b""):
                h.update(block)
        if h.hexdigest() != digest:
            raise ValueError(f"文件校验失败 {file.name}")
        print("SHA256 OK", file.relative_to(path))
    print("C 组 6000 步备份文件校验完成。尚需在目标设备验证推理和控制。")


def cards(n):
    if n not in CHOICES:
        raise ValueError("只能选 0、3、9 或 18 次")
    for i in range(n):
        color = ORDERS[i//3][i%3]
        prompt = f"Pick up the {COLORS[color]} milk carton and place it in the tray."
        yield [str(i+1), LAYOUTS[i//3], color, prompt]


def new_session(path, n, used):
    if used < 0 or n not in CHOICES or used+n > LIMIT:
        raise ValueError("检查已用次数和本次计划，全晚最多 120 次")
    path.mkdir(parents=True,exist_ok=False)
    (path/"session.json").write_text(json.dumps(dict(expert=MODEL,planned=n,other_attempts=used,
                                                     allow_motion=False),indent=2)+"\n")
    with (path/"score.csv").open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(FIELDS)
        for row in cards(n):
            writer.writerow([*row,"","",""])


def summary(path):
    meta=json.loads((path/"session.json").read_text())
    n,used=meta["planned"],meta["other_attempts"]
    if meta["expert"]!=MODEL or meta["allow_motion"] is not False or not 0<=used<=LIMIT-n:
        raise ValueError("核对模型版本或实机总次数")
    with (path/"score.csv").open(encoding="utf-8-sig",newline="") as f:
        header,*rows=csv.reader(f)
    if tuple(header)!=FIELDS or len(rows)!=n:
        raise ValueError("记录表结构或行数不匹配")
    results=Counter()
    counts={c:Counter() for c in COLORS}
    missing=False
    for row,card in zip(rows,cards(n)):
        if len(row)!=len(FIELDS) or row[:4]!=card:
            raise ValueError(f"第 {card[0]} 行与现场卡不匹配")
        outcome,evidence,note=(s.strip() for s in row[4:])
        if not outcome:
            if evidence or note:
                raise ValueError("有记录但结果为空，请先填未判定")
            missing=True
            continue
        if missing or outcome not in OUTCOMES:
            raise ValueError(f"第 {card[0]} 行跳号或结果无效")
        if outcome=="成功" and not evidence:
            raise ValueError("确认成功需记录对应证据目录")
        results[outcome]+=1
        counts[row[2]][outcome]+=1
    started=sum(results.values())
    ok=results["成功"]
    parts=[f"实机共用 {used+started}/{LIMIT} 次，其中检查和调试 {used} 次。",
           f"自主验证计划 {n} 次，启动 {started} 次，未执行 {n-started} 次。"]
    if started:
        parts.append(f"确认自主成功 {ok}/{started}，接管 {results['接管']} 次，未判定 {results['未判定']} 次。")
        parts.extend(f"{c}色 {r['成功']}/{sum(r.values())}" if r else f"{c}色未测" for c,r in counts.items())
        parts.append("，".join(f"{k} {v}" for k,v in results.items()))
        if started<3:
            parts.append("只作个案记录。")
    else:
        parts.append("实机自主抓放未测。")
    return "\n".join(parts)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="action",required=True)
    check=commands.add_parser("check")
    check.add_argument("path",type=Path,nargs="?",default=ROOT/"checkpoints/field_C_20261217")
    new=commands.add_parser("new")
    new.add_argument("path",type=Path)
    new.add_argument("--planned",type=int,choices=CHOICES,default=9)
    new.add_argument("--used",type=int,required=True)
    show=commands.add_parser("summary")
    show.add_argument("path",type=Path)
    args=parser.parse_args()
    if args.action=="check":
        check_bundle(args.path)
    else:
        if args.action=="new":
            new_session(args.path,args.planned,args.used)
        print(summary(args.path))
