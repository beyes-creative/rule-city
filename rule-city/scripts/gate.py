"""하드 게이트: city.json 을 재서 규칙을 어긴 곳을 찾는다. 하나라도 걸리면 종료 코드 1.

    python gate.py city.json [--rules rules.json] [--report report.json] [--only 접지,길]

짓는 쪽이 적어 둔 '의도한 값'은 믿지 않는다. 저장된 땅·길·부품의 좌표만 다시 잰다.
걸린 곳은 좌표까지 report.json 에 남으니 view.py 로 열면 빨간 핀으로 보인다.
"""
import argparse
import hashlib
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import sys

from geo import Buckets, Ground, bounds, crosses, inside, nearest, overlap, rect, seg_poly

HERE = Path(__file__).resolve().parent
KO = {"plinth": "기단", "step": "디딤돌", "jars": "장독대", "woodpile": "장작더미", "straw": "짚가리", "chimney": "굴뚝", "coop": "닭장", "mortar": "절구", "garden": "텃밭", "well": "우물", "tree": "나무"}


class Gate:
    def __init__(self, city, rules):
        self.c, self.G = city, rules["gate"]
        self.ground = Ground(**city["ground"])
        self.found = []
        self.segs = Buckets()
        for r in city["roads"]:
            for i, (a, b) in enumerate(zip(r["line"], r["line"][1:])):
                self.segs.add(*bounds([a, b], r["width"] / 2 + 1), (a, b, r, i))

    def bad(self, gate, where, why, at):
        self.found.append(dict(gate=gate, where=where, why=why, at=[round(v, 2) for v in at]))

    def under(self, poly):
        """부품 둘레 여덟 점의 땅 높이."""
        ring = list(poly) + [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(poly, poly[1:] + poly[:1])]
        return [self.ground(*p) for p in ring]

    def eaves(self, h):
        return [rect(*p["at"], *p["size"], h["yaw"]) for p in h["parts"] if p["slot"] == "roof"]

    # ---------------------------------------------------------------- 1
    def 접지(self):
        """뜬 것과 묻힌 것. 기단·담·성벽·살림·나무 밑을 전부 잰다."""
        G = self.G
        for h in self.c["houses"]:
            for p in h["parts"]:
                if p["slot"] not in ("plinth", "step"):
                    continue
                z = self.under(rect(*p["at"], *p["size"], h["yaw"]))
                if p["z0"] - min(z) > G["float_max"]:
                    self.bad("접지", h["id"], f"{KO.get(p['slot'])} 밑이 {100 * (p['z0'] - min(z)):.0f}cm 떴다", [*p["at"], p["z0"]])
                if p["slot"] == "plinth" and p["z1"] - max(z) < G["bury_min"]:
                    self.bad("접지", h["id"], f"기단 윗면이 흙보다 {100 * (p['z1'] - max(z)):.0f}cm 만 높다", [*p["at"], p["z1"]])
            for x0, y0, x1, y1, z0, _ in h["fence"]:
                low = min(self.ground(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t) for t in (0, 0.5, 1))
                if z0 - low > G["float_max"]:
                    self.bad("접지", h["id"], f"담 밑이 {100 * (z0 - low):.0f}cm 떴다", [(x0 + x1) / 2, (y0 + y1) / 2, z0])
        for p in self.c["props"]:
            size = p.get("size", [0.3, 0.3] if p["kind"] == "tree" else [1.4, 1.4])
            z = self.under(rect(*p["at"], *size, p.get("yaw", 0)))
            if p["z0"] - min(z) > G["float_max"]:
                self.bad("접지", KO.get(p["kind"], p["kind"]), f"{100 * (p['z0'] - min(z)):.0f}cm 떴다", [*p["at"], p["z0"]])
        for run in (self.c["wall"] or {}).get("runs", []):
            for x0, y0, x1, y1, z0, z1 in run:
                low = min(self.ground(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t) for t in (0, 0.5, 1))
                if z0 - low > G["float_max"]:
                    self.bad("접지", "성벽", f"성벽 밑이 {100 * (z0 - low):.0f}cm 떴다", [(x0 + x1) / 2, (y0 + y1) / 2, z0])

    # ---------------------------------------------------------------- 2
    def 부품(self):
        """기단 위에 기둥, 기둥 위에 지붕. 층마다 맞닿는지 본다."""
        for h in self.c["houses"]:
            for n in {p["block"] for p in h["parts"] if p["block"] >= 0}:
                slot = {}
                for p in h["parts"]:
                    if p["block"] == n:
                        slot.setdefault(p["slot"], []).append(p)
                if not all(slot.get(k) for k in ("plinth", "post", "body", "roof")):
                    self.bad("부품", h["id"], "기단·기둥·벽·지붕 중 빠진 것이 있다", [*h["lot"][0], 0])
                    continue
                base, roof = slot["plinth"][0], slot["roof"][0]
                foot = rect(*base["at"], *base["size"], h["yaw"])
                for p in slot["post"]:
                    if abs(p["z0"] - base["z1"]) > 0.02 or not inside(p["at"], foot):
                        self.bad("부품", h["id"], "기둥이 기단을 딛지 않는다", [*p["at"], p["z0"]])
                        break
                    if roof["z0"] - p["z1"] > 0.02:
                        self.bad("부품", h["id"], f"지붕이 기둥 위로 {100 * (roof['z0'] - p['z1']):.0f}cm 떠 있다", [*roof["at"], roof["z0"]])
                        break

    # ---------------------------------------------------------------- 3
    def 겹침(self):
        """위에서 본 처마 외곽선끼리, 그리고 길·물·나무와 겹치는지. 중심점 거리로 판단하지 않는다."""
        seen, half = Buckets(), self.c["stream"]["width"] / 2
        water = self.c["stream"]["line"]
        for h in self.c["houses"]:
            for e in self.eaves(h):
                for other, q in seen.near(*bounds(e)):
                    if other != h["id"] and overlap(e, q):
                        self.bad("겹침", h["id"], f"처마가 {other} 처마와 겹친다", [*e[0], 0])
                for a, b, r, _ in self.segs.near(*bounds(e)):
                    if seg_poly(a, b, e) < r["width"] / 2 - 0.05:
                        self.bad("겹침", h["id"], f"처마가 {r['id']} 길 위로 나왔다", [*e[0], 0])
                        break
                if any(seg_poly(a, b, e) < half for a, b in zip(water, water[1:])):
                    self.bad("겹침", h["id"], "집이 물길 위에 있다", [*e[0], 0])
                seen.add(*bounds(e), (h["id"], e))
        for p in self.c["props"]:
            if p["kind"] != "tree":
                continue
            (x, y), r = p["at"], p["r"]
            hit = next((i for i, e in seen.near(x - r, y - r, x + r, y + r) if inside((x, y), e) or min(nearest((x, y), e[k - 1], e[k])[0] for k in range(4)) < r * 0.9), None)
            if hit:
                self.bad("겹침", hit, "나무 잎이 처마를 뚫는다", [x, y, p["z1"] + p["h"]])

    # ---------------------------------------------------------------- 4
    def 길(self):
        """모든 길이 큰길과 이어지는지, 노면이 뜨거나 묻히지 않는지, 걸을 수 있는 경사인지."""
        roads, G = self.c["roads"], self.G
        reach, todo = {roads[0]["id"]}, [roads[0]]
        while todo:
            r = todo.pop()
            for o in roads:
                if o["id"] in reach:
                    continue
                if any(self.meets(p, r) for p in (o["line"][0], o["line"][-1])) or any(self.meets(p, o) for p in (r["line"][0], r["line"][-1])):
                    reach.add(o["id"])
                    todo.append(o)
        for r in roads:
            if r["id"] not in reach:
                self.bad("길", r["id"], "큰길에서 걸어갈 수 없다(끊김 또는 높이 차이)", r["line"][0])
            wet, worst, count = set(r["bridge"]), None, 0
            for i, (a, b) in enumerate(zip(r["line"], r["line"][1:])):
                run = math.dist(a[:2], b[:2])
                if run and abs(b[2] - a[2]) / run > 0.22:
                    self.bad("길", r["id"], f"경사 {100 * abs(b[2] - a[2]) / run:.0f}%", a)
                if i in wet or i + 1 in wet or i - 1 in wet or i + 2 in wet:
                    continue
                nx, ny = -(b[1] - a[1]) / (run or 1), (b[0] - a[0]) / (run or 1)
                for side in (-0.4, 0, 0.4):
                    x, y = a[0] + nx * r["width"] * side, a[1] + ny * r["width"] * side
                    gap = a[2] - self.ground(x, y)
                    if abs(gap) > G["road_gap_max"] and not self.joins(x, y, r):
                        count += 1
                        if worst is None or abs(gap) > abs(worst[0]):
                            worst = (gap, [x, y, a[2]])
                        break
            if worst:
                self.bad("길", r["id"], f"노면이 땅보다 {100 * abs(worst[0]):.0f}cm {'떴다' if worst[0] > 0 else '묻혔다'}({count}곳 가운데 가장 큰 값)", worst[1])

    def meets(self, p, road):
        return any(d < 0.3 and abs(a[2] + (b[2] - a[2]) * t - p[2]) < self.G["road_gap_max"]
                   for a, b in zip(road["line"], road["line"][1:]) for d, t in [nearest(p, a, b)])

    def joins(self, x, y, road):
        return any(r is not road and nearest((x, y), a, b)[0] < r["width"] / 2 + 0.6 for a, b, r, _ in self.segs.near(x - 3, y - 3, x + 3, y + 3))

    # ---------------------------------------------------------------- 5
    def 문앞(self):
        """큰길에서 대문, 마당, 댓돌까지 한 걸음씩 걸어 본다. 폭과 단 높이를 함께 본다."""
        G = self.G
        props = Buckets()
        for p in self.c["props"]:
            if p["kind"] != "tree":
                poly = rect(*p["at"], *p.get("size", [1.5, 1.5]), p.get("yaw", 0))
                props.add(*bounds(poly), (p["kind"], poly))
        for h in self.c["houses"]:
            path, steps = h["path"], [(rect(*p["at"], *p["size"], h["yaw"]), p["z1"]) for p in h["parts"] if p["slot"] in ("step", "plinth")]
            if not any(nearest(path[0], a, b)[0] <= r["width"] / 2 for a, b, r, _ in self.segs.near(*bounds(path[:1], 1))):
                self.bad("문앞", h["id"], "대문 앞 흙길이 큰길에 닿지 않는다", [*path[0], 0])
                continue

            def top(p):
                return max([self.ground(*p)] + [z for poly, z in steps if inside(p, poly)])
            last, stop = None, False
            for a, b in zip(path, path[1:]):
                n = max(1, math.ceil(math.dist(a, b) / 0.15))
                for i in range(n + 1):
                    p = (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
                    z = top(p)
                    if last is not None and abs(z - last) > G["step_max"]:
                        self.bad("문앞", h["id"], f"한 걸음에 {100 * abs(z - last):.0f}cm 를 올라야 한다", [*p, z])
                        stop = True
                        break
                    last = z
                if stop:
                    break
            for a, b in zip(path, path[1:]):
                wall = next((f for f in h["fence"] if crosses(a, b, f[:2], f[2:4]) or min(nearest(f[:2], a, b)[0], nearest(f[2:4], a, b)[0]) < G["path_width"] / 2), None)
                kind = next((k for k, poly in props.near(*bounds([a, b], 1)) if seg_poly(a, b, poly) < G["path_width"] / 2), None)
                if wall or kind:
                    self.bad("문앞", h["id"], f"{'담' if wall else KO.get(kind, kind)} 때문에 대문에서 댓돌까지 걸어갈 수 없다", [*b, 0])
                    break

    # ---------------------------------------------------------------- 6
    def 바둑판(self):
        """집 방향과 간격이 자로 잰 듯 고른지 본다. 고정 격자에 잡음만 더한 배치도 여기서 걸린다."""
        hs = self.c["houses"]
        if len(hs) < 8:
            return
        turn = [h["yaw"] % 90 for h in hs]
        share = max(sum(min(abs(t - c), 90 - abs(t - c)) <= 5 for t in turn) for c in range(0, 90, 2)) / len(hs)
        mid = [(sum(p[0] for p in h["lot"]) / 4, sum(p[1] for p in h["lot"]) / 4) for h in hs]
        near = [min(math.dist(a, b) for b in mid if b is not a) for a in mid]
        vary = statistics.pstdev(near) / statistics.mean(near)
        if share > self.G["grid_max"]:
            self.bad("바둑판", "마을 전체", f"집의 {100 * share:.0f}%가 같은 방향을 본다", [*mid[0], 0])
        if vary < self.G["spacing_cv_min"]:
            self.bad("바둑판", "마을 전체", f"집 사이 간격이 너무 고르다(변동 {vary:.2f})", [*mid[0], 0])
        self.note = dict(같은방향=round(share, 2), 간격변동=round(vary, 2))

    # ---------------------------------------------------------------- 7
    def 반복(self):
        """바로 옆집들과 부품 조합이 똑같은지, 전체 조합 수가 너무 적은지."""
        hs = self.c["houses"]
        key = [(h["kind"], h["bays"], *(h["choice"][k] for k in ("plan", "roof", "wall", "fence", "age"))) for h in hs]
        for i, h in enumerate(hs):
            close = sorted((j for j in range(len(hs)) if j != i), key=lambda j: math.dist(h["lot"][0], hs[j]["lot"][0]))[:self.G["same_near"]]
            if any(key[j] == key[i] for j in close):
                self.bad("반복", h["id"], "바로 옆에 똑같은 집이 있다", [*h["lot"][0], 0])
        if hs and len(set(key)) / len(hs) < self.G["combos_min_ratio"]:
            self.bad("반복", "마을 전체", f"{len(hs)}채에 조합이 {len(set(key))}가지뿐이다", [*hs[0]["lot"][0], 0])

    # ---------------------------------------------------------------- 8
    def 살림(self):
        """집마다 장독대가 있는지, 살림이 몇 가지인지, 걸어갈 만한 거리에 우물이 있는지."""
        own = {}
        for p in self.c["props"]:
            if p.get("house"):
                own.setdefault(p["house"], Counter())[p["kind"]] += 1
        wells = [p["at"] for p in self.c["props"] if p["kind"] == "well"]
        for h in self.c["houses"]:
            have, at = own.get(h["id"], {}), [*h["lot"][0], 0]
            if not have.get("jars"):
                self.bad("살림", h["id"], "장독대가 없다", at)
            if len(have) < self.G["living_min"]:
                self.bad("살림", h["id"], f"살림이 {len(have)}가지뿐이다", at)
            if not wells or min(math.dist(h["lot"][0], w) for w in wells) > self.G["well_reach"]:
                self.bad("살림", h["id"], f"{self.G['well_reach']}m 안에 우물이 없다", at)

    # ---------------------------------------------------------------- 9
    def 성벽(self):
        """성벽이 문에서 문까지 틈 없이 이어지는지, 길과 물을 막지 않는지."""
        w = self.c["wall"]
        if not w:
            return
        gates, runs, tol = w["gates"], w["runs"], self.G["wall_gap_max"]
        for i, run in enumerate(runs):
            ends = [gates[i]["ends"][1]] + [q for s in run for q in (s[:2], s[2:4])] + [gates[(i + 1) % len(gates)]["ends"][0]]
            for a, b in zip(ends[::2], ends[1::2]):
                if math.dist(a, b) > tol:
                    self.bad("성벽", f"구간 {i}", f"{100 * math.dist(a, b):.0f}cm 벌어졌다", [*a, run[0][5]])
            for s in run:
                for name, line in [(r["id"], r["line"]) for r in self.c["roads"]] + [("물길", self.c["stream"]["line"])]:
                    if any(crosses(s[:2], s[2:4], a, b) for a, b in zip(line, line[1:])):
                        self.bad("성벽", f"구간 {i}", f"성벽이 {name} 을(를) 막는다", [*s[:2], s[5]])

    # ---------------------------------------------------------------- 10
    def 물(self):
        """물이 아래로만 흐르는지, 땅에 묻히지 않는지, 다리 밑이 비었는지."""
        line = self.c["stream"]["line"]
        for a, b in zip(line, line[1:]):
            if b[2] > a[2] + 0.001:
                self.bad("물", "물길", f"물이 {100 * (b[2] - a[2]):.0f}cm 거꾸로 올라간다", b)
        for x, y, z in line:
            if self.ground(x, y) > z - 0.2:
                self.bad("물", "물길", "바닥이 물 위로 올라왔다(물길이 묻힘)", [x, y, z])
        for r in self.c["roads"]:
            for i in r["bridge"]:
                p = r["line"][i]
                d, z = min((d, a[2] + (b[2] - a[2]) * t) for a, b in zip(line, line[1:]) for d, t in [nearest(p, a, b)])
                if d < self.c["stream"]["width"] / 2 and p[2] - z < 1.2:
                    self.bad("물", r["id"], f"다리와 수면 사이가 {100 * (p[2] - z):.0f}cm 뿐이다", p)

    ALL = ("접지", "부품", "겹침", "길", "문앞", "바둑판", "반복", "살림", "성벽", "물")

    def run(self, only=ALL):
        self.note = {}
        for name in only:
            getattr(self, name)()
        return self.found


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("city", type=Path)
    ap.add_argument("--rules", type=Path, default=HERE / "rules.json")
    ap.add_argument("--report", type=Path)
    ap.add_argument("--only", default=",".join(Gate.ALL))
    args = ap.parse_args()
    raw = args.city.read_bytes()
    city, names = json.loads(raw.decode("utf8")), args.only.split(",")
    if any(name not in Gate.ALL for name in names) or len(set(names)) != len(names):
        ap.error("--only: unknown or duplicate gate")
    complete = set(names) == set(Gate.ALL)
    rules_raw = args.rules.read_bytes()
    gate = Gate(city, json.loads(rules_raw.decode("utf8")))
    found = gate.run(names)
    count = Counter(f["gate"] for f in found)
    for name in names:
        print(f"{'막힘' if count[name] else '통과'}  {name:<4} {str(count[name]) + '건' if count[name] else ''}")
        for f in [f for f in found if f["gate"] == name][:3]:
            print(f"        {f['where']}: {f['why']}  (x {f['at'][0]}, y {f['at'][1]})")
    (args.report or args.city.with_name("report.json")).write_text(json.dumps(dict(seed=city["seed"], city_sha256=hashlib.sha256(raw).hexdigest(), rules_sha256=hashlib.sha256(rules_raw).hexdigest(), checked_gates=names, complete=complete, passed=complete and not found, count=count, found=found, note=gate.note), ensure_ascii=False, indent=1), "utf8")
    if not complete:
        print(f"부분 검사 {len(names)}/{len(Gate.ALL)} (전체 미검사)")
    print(f"\n{('관문 통과' if complete else '부분 검사 통과') if not found else f'막힘 {len(found)}건. 규칙이나 생성기를 고치고 처음부터 다시 지으세요'}  {gate.note or ''}")
    sys.exit(1 if found else 0)
