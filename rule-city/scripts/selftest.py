"""관문을 시험하는 관문. 멀쩡한 도시를 일부러 한 군데씩 망가뜨리고, 맞는 관문이 잡는지 본다.

    python selftest.py            망가뜨리기 10가지
    python selftest.py --seeds 10 다른 시드로도 지어 모두 통과하는지(한 개에 몇 초)

통과만 하는 관문은 아무것도 지키지 못한다. 관문을 새로 만들면 여기에 '망가뜨리는 법'도 한 줄 넣는다.
"""
import argparse
import copy
import json
from pathlib import Path
import sys

from gate import Gate
from plan_city import plan

HERE = Path(__file__).resolve().parent


def part(house, slot):
    return next(p for p in house["parts"] if p["slot"] == slot)


def float_house(c):
    for p in c["houses"][0]["parts"]:
        p["z0"], p["z1"] = p["z0"] + 0.4, p["z1"] + 0.4


def lift_roof(c):
    part(c["houses"][1], "roof")["z0"] += 0.5


def pile_up(c):
    part(c["houses"][2], "roof")["at"] = list(part(c["houses"][3], "roof")["at"])


def cut_road(c):
    for p in next(r for r in c["roads"] if r["kind"] == "lane")["line"]:
        p[2] += 1.5


def block_door(c):
    h = c["houses"][4]
    next(p for p in c["props"] if p.get("house") == h["id"] and p["kind"] == "jars")["at"] = list(h["path"][2])


def line_up(c):
    for h in c["houses"]:
        h["yaw"] = 0


def clone(c):
    a, b = c["houses"][0], min(c["houses"][1:], key=lambda h: abs(h["mid"][0] - c["houses"][0]["mid"][0]) + abs(h["mid"][1] - c["houses"][0]["mid"][1]))
    b["kind"], b["bays"], b["choice"] = a["kind"], a["bays"], dict(a["choice"])


def no_jars(c):
    c["props"].remove(next(p for p in c["props"] if p["kind"] == "jars"))


def open_wall(c):
    run = c["wall"]["runs"][0]
    del run[len(run) // 2]


def uphill(c):
    c["stream"]["line"][20][2] += 0.6


BREAK = {
    "접지": ("집을 40cm 띄운다", float_house), "부품": ("지붕만 50cm 들어 올린다", lift_roof), "겹침": ("지붕을 옆집 위로 옮긴다", pile_up),
    "길": ("골목 하나를 1.5m 들어 올린다", cut_road), "문앞": ("장독대로 대문 길을 막는다", block_door), "바둑판": ("집 방향을 전부 맞춘다", line_up),
    "반복": ("옆집을 똑같이 베낀다", clone), "살림": ("장독대를 치운다", no_jars), "성벽": ("성벽 한 조각을 뺀다", open_wall), "물": ("물 높이를 중간에서 60cm 올린다", uphill),
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules", type=Path, default=HERE / "rules.json")
    ap.add_argument("--seeds", type=int, default=0)
    args = ap.parse_args()
    rules, fail = json.loads(args.rules.read_text("utf8")), 0
    good = plan(rules, rules["seed"])
    found = Gate(good, rules).run()
    print(f"{'통과' if not found else '실패'}  멀쩡한 도시(시드 {rules['seed']}): 걸린 곳 {len(found)}")
    fail += bool(found)
    for name, (how, act) in BREAK.items():
        bad = copy.deepcopy(good)
        act(bad)
        hit = [f for f in Gate(bad, rules).run() if f["gate"] == name]
        print(f"{'통과' if hit else '실패'}  {name}: {how} → {hit[0]['why'] if hit else '못 잡았다'}")
        fail += not hit
    for seed in range(1, args.seeds + 1):
        found = Gate(plan(rules, seed), rules).run()
        print(f"{'통과' if not found else '실패'}  시드 {seed}: {'걸린 곳 없음' if not found else found[0]['gate'] + ' ' + found[0]['why']}", flush=True)
        fail += bool(found)
    print("\n모두 통과" if not fail else f"\n실패 {fail}건")
    sys.exit(1 if fail else 0)
