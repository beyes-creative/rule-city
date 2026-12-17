"""규칙(rules.json)과 시드 하나로 마을을 짓는다: 땅 → 물 → 길 → 문·성벽 → 필지 → 집 → 살림 → 나무.

    python plan_city.py --out city.json [--seed 7] [--rules rules.json]

추가 설치 없이 파이썬 3.9 이상이면 된다. 좌표는 미터, x 동쪽 · y 북쪽 · z 위.
"""
import argparse
import json
import math
import random
from pathlib import Path

from geo import Buckets, Ground, bounds, inside, nearest, overlap, rect, seg_poly

HERE = Path(__file__).resolve().parent


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class Noise:
    def __init__(self, seed):
        self.v, self.seed = {}, seed

    def at(self, i, j):
        k = (i, j)
        if k not in self.v:
            self.v[k] = random.Random(f"{self.seed}:{i}:{j}").uniform(-1, 1)
        return self.v[k]

    def __call__(self, x, y, size):
        u, v = x / size, y / size
        i, j = math.floor(u), math.floor(v)
        a, b = ease(u - i), ease(v - j)
        return (self.at(i, j) * (1 - a) + self.at(i + 1, j) * a) * (1 - b) + (self.at(i, j + 1) * (1 - a) + self.at(i + 1, j + 1) * a) * b


def pick(rng, table):
    return rng.choices(list(table), weights=list(table.values()))[0]


def r3(values):
    return [round(v, 3) for v in values]


class City:
    def __init__(self, rules, seed):
        self.R, self.seed = rules, seed
        self.half = rules["size"] / 2
        self.noise = Noise(seed)
        self.roads, self.houses, self.props, self.plots = [], [], [], []
        self.ring = rules["wall"]["radius"] * rules["size"]
        self.course = [(x, self.stream_y(x)) for x in range(-int(self.half), int(self.half) + 1, 4)]

    def rng(self, *key):
        """자리마다 자기 주사위를 쓴다. 한 집을 고쳐도 옆집이 바뀌지 않는다."""
        return random.Random(f"{self.seed}|" + "|".join(map(str, key)))

    # 1. 땅과 물 ------------------------------------------------------------
    def stream_y(self, x):
        return -24 + 13 * math.sin(x / 47 + self.seed % 7) + 5 * self.noise(x, 900, 60)

    def water_z(self, x):
        return -self.R["stream"]["fall"] * (x + self.half)

    def stream_dist(self, x, y):
        """물길 중심선까지의 실제 거리. 굽이 안쪽에서는 세로 거리보다 가깝다."""
        pts, i = self.course, int((x + self.half) // 4)
        near = abs(y - self.stream_y(x))
        n = int(min(near, 60) // 4) + 1
        return min(near, *(nearest((x, y), p, q)[0] for p, q in zip(pts[max(0, i - n):i + n + 1], pts[max(0, i - n) + 1:i + n + 2])))

    def raw(self, x, y):
        t, s = self.R["terrain"], self.R["stream"]
        d = self.stream_dist(x, y)
        land = self.water_z(x) + 1.1 + t["relief"] * ease(d / t["valley"]) * (1 + 0.35 * self.noise(x, y, 55)) + 0.5 * self.noise(x, y, 23)
        far = math.hypot(x, y) - self.ring * 0.93
        land += t["rim"] * ease(far / 60) * (1 + 0.5 * self.noise(x + 500, y, 38)) * ease(d / 45)
        bed = self.water_z(x) - s["depth"] * (1 - 0.35 * min(1, 2 * d / s["width"]) ** 2)
        return bed + (land - bed) * ease((d - s["width"] / 2 + 0.6) / 2.6)

    def make_ground(self):
        n = int(self.half * 2) + 1
        z = [self.raw(i - self.half, j - self.half) for j in range(n) for i in range(n)]
        self.ground = Ground(-self.half, -self.half, 1.0, n, n, z)
        self.stream = dict(width=self.R["stream"]["width"], line=[
            [x, round(y, 3), round(self.water_z(x), 3)] for x, y in self.course])

    # 2. 길 -----------------------------------------------------------------
    def near_road(self, p, skip=()):
        best = (1e9, None, 0, 0)
        for r in self.roads:
            if r["id"] in skip:
                continue
            for i, (a, b) in enumerate(zip(r["line"], r["line"][1:])):
                d, t = nearest(p, a, b)
                if d < best[0]:
                    best = (d, r, i, t)
        return best

    def lay(self, kind, pts, start_z, parent=None, end_z=None, flat=(0, 0)):
        """길 높이: 땅을 따라가되 경사 한도를 넘지 않는다. 물 위는 다리로 띄운다."""
        rule = self.R["roads"][kind]
        g, n = rule["grade"], len(pts)
        z = [self.ground(*p) for p in pts]
        for _ in range(12):
            z = [z[0]] + [(z[i - 1] + 2 * z[i] + z[i + 1]) / 4 for i in range(1, n - 1)] + [z[-1]]
        # 물길을 비스듬히 건너면 길 가장자리가 먼저 물가에 닿는다. 가운데 선이 아니라 양쪽 끝까지 본다.
        wet = []
        for i, p in enumerate(pts):
            a, b = pts[max(0, i - 1)], pts[min(n - 1, i + 1)]
            size, half = math.dist(a, b) or 1, rule["width"] * 0.42
            side = ((a[1] - b[1]) / size * half, (b[0] - a[0]) / size * half)
            wet.append(min(self.stream_dist(p[0] + k * side[0], p[1] + k * side[1]) for k in (-1, 0, 1)) < self.R["stream"]["width"] / 2 + 2.2)
        run = [0]
        for a, b in zip(pts, pts[1:]):
            run.append(run[-1] + math.dist(a, b))
        for i, w in enumerate(wet):
            if w:
                deck = self.water_z(pts[i][0]) + 2.3
                z = [max(v, deck - g * 0.7 * abs(run[k] - run[i])) for k, v in enumerate(z)]
        # 갈림길은 어미 길 폭을 벗어날 때까지 어미 길 높이를 그대로 쓴다.
        if start_z is not None:
            z = [start_z if run[i] <= flat[0] else v for i, v in enumerate(z)]
        for i in range(1, n):
            step = g * (run[i] - run[i - 1]) if run[i] > flat[0] or start_z is None else 0
            z[i] = max(z[i - 1] - step, min(z[i - 1] + step, z[i]))
        if end_z is not None:
            z[-1] = end_z
            for i in range(n - 2, -1, -1):
                step = g * (run[i + 1] - run[i]) if run[-1] - run[i] > flat[1] else 0
                z[i] = max(z[i + 1] - step, min(z[i + 1] + step, z[i]))
            if any(abs(v - start_z) > 0.01 for i, v in enumerate(z) if run[i] <= flat[0]):
                return None
        road = dict(id=f"{kind}{len(self.roads)}", kind=kind, width=rule["width"], parent=parent,
                    line=[r3((x, y, h)) for (x, y), h in zip(pts, z)], bridge=[i for i, w in enumerate(wet) if w])
        self.roads.append(road)
        return road

    def branch(self, kind, parent):
        rule, rng = self.R["roads"][kind], self.rng(kind, parent["id"])
        keep, line, edge = self.R["roads"]["keep_apart"], parent["line"], parent["width"] / 2 + 1
        for side in (1, -1):
            at, s = rng.uniform(9, rule["gap"][1] * 0.7), 0.0
            for i, (a, b) in enumerate(zip(line, line[1:])):
                s += math.dist(a[:2], b[:2])
                if s < at or i in parent["bridge"]:
                    continue
                at = s + rng.uniform(*rule["gap"])
                way = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) + side * 90 + rng.choice((-1, 1)) * rng.uniform(*rule["lean"])
                want, pts, turn = rng.uniform(*rule["length"]), [tuple(b[:2])], 0
                gone, link = 0, None
                while gone < want:
                    if gone % 14 == 0:
                        turn = rng.uniform(-1, 1) * rule["bend"]
                    way += turn * 0.2
                    p = (pts[-1][0] + 2 * math.cos(math.radians(way)), pts[-1][1] + 2 * math.sin(math.radians(way)))
                    if math.hypot(*p) > self.ring * 0.9 or self.stream_dist(*p) < self.R["stream"]["width"] / 2 + self.R["stream"]["keep_clear"] + rule["width"] / 2:
                        break
                    if gone > 16 and min(nearest(p, u, v)[0] for u, v in zip(line, line[1:])) < keep:
                        break
                    d, other, k, t = self.near_road(p, skip=(parent["id"],))
                    if other and d < keep:
                        link = (other, k, t) if gone > 20 and rng.random() < 0.6 else None
                        break
                    pts.append(p)
                    gone += 2
                if gone < rule["length"][0] * 0.6:
                    continue
                if link and link[1] not in link[0]["bridge"]:
                    other, k, t = link
                    u, v = other["line"][k], other["line"][k + 1]
                    hit = [u[m] + (v[m] - u[m]) * t for m in range(3)]
                    e = pts[-1]
                    steps = max(1, round(math.dist(e, hit[:2]) / 2))
                    more = pts + [(e[0] + (hit[0] - e[0]) * q / steps, e[1] + (hit[1] - e[1]) * q / steps) for q in range(1, steps + 1)]
                    if self.lay(kind, more, b[2], parent["id"], hit[2], (edge, other["width"] / 2 + 1)):
                        continue
                self.lay(kind, pts, b[2], parent["id"], flat=(edge, 0))

    def make_roads(self):
        end, rng = int(self.ring + 14), self.rng("main")
        lift = rng.uniform(26, 34)
        self.lay("main", [(x, self.stream_y(x) * 0.35 + lift + 6 * self.noise(x, 77, 50)) for x in range(-end, end + 1, 2)], None)
        east = self.roads[0]["line"]
        k = rng.randint(int(len(east) * 0.42), int(len(east) * 0.58))
        way, pts = -90 + rng.choice((-1, 1)) * rng.uniform(4, 13), [tuple(east[k][:2])]
        while math.hypot(*pts[-1]) < end or pts[-1][1] > -40:
            way = max(-112, min(-68, way + rng.uniform(-1, 1) * self.R["roads"]["main"]["bend"] * 0.5))
            pts.append((pts[-1][0] + 2 * math.cos(math.radians(way)), pts[-1][1] + 2 * math.sin(math.radians(way))))
        self.lay("main", pts, east[k][2], self.roads[0]["id"], flat=(self.roads[0]["width"] / 2 + 1, 0))
        for road in list(self.roads):
            self.branch("lane", road)
        for road in [r for r in self.roads if r["kind"] == "lane"]:
            self.branch("alley", road)

    # 3. 문을 먼저 세우고 성벽은 문과 문 사이를 한 번에 잇는다 ----------------------
    def make_wall(self):
        w = self.R["wall"]
        self.wall = None
        if not w["on"]:
            return

        def ring(a):
            return self.ring * (1 + 0.05 * self.noise(math.cos(a) * 80, math.sin(a) * 80, 46))

        def crossing(line):
            for a, b in zip(line, line[1:]):
                da, db = (math.hypot(*q[:2]) - ring(math.atan2(q[1], q[0])) for q in (a, b))
                if da * db < 0:
                    t = da / (da - db)
                    yield [a[m] + (b[m] - a[m]) * t for m in range(3)], math.atan2(b[1] - a[1], b[0] - a[0])

        gates = [("gate", c, way, r["width"] / 2 + 0.6) for r in self.roads if r["kind"] == "main" for c, way in crossing(r["line"])]
        gates += [("water", c, way, self.stream["width"] / 2 + 1.6) for c, way in crossing(self.stream["line"])]
        out = []
        for kind, c, way, half in sorted(gates, key=lambda g: math.atan2(g[1][1], g[1][0])):
            nx, ny, here = -math.sin(way), math.cos(way), math.atan2(c[1], c[0])
            ends = [(c[0] + nx * half, c[1] + ny * half), (c[0] - nx * half, c[1] - ny * half)]
            ends.sort(key=lambda q: (math.atan2(q[1], q[0]) - here + math.pi) % (2 * math.pi))
            out.append(dict(kind=kind, at=r3(c), way=round(math.degrees(way), 2), half=half, ends=[r3(q) for q in ends]))
        runs = []
        for g, nxt in zip(out, out[1:] + out[:1]):
            a, b = g["ends"][1], nxt["ends"][0]
            t0, t1 = math.atan2(a[1], a[0]), math.atan2(b[1], b[0])
            span = (t1 - t0) % (2 * math.pi)
            n = max(2, round(span * self.ring / w["piece"]))
            mid = [t0 + span * i / n for i in range(1, n)]
            # 문 어깨에서 시작한 반지름을 고리 반지름으로 서서히 옮긴다.
            ra, rb = math.hypot(*a) - ring(t0), math.hypot(*b) - ring(t1)
            pts = [a]
            for i, t in enumerate(mid, 1):
                fix = ra * (1 - ease(i / 4)) + rb * (1 - ease((n - i) / 4))
                pts.append(r3(((ring(t) + fix) * math.cos(t), (ring(t) + fix) * math.sin(t))))
            runs.append(pts + [b])
        self.wall = dict(gates=out, runs=runs)

    def near_wall(self, poly):
        return self.wall and any(seg_poly(a, b, poly) < 5 for run in self.wall["runs"] for a, b in zip(run, run[1:]))

    # 4. 우물과 필지 ---------------------------------------------------------
    def free(self, poly, pad=0.3):
        if any(overlap(poly, q) for q in self.taken.near(*bounds(poly))):
            return False
        if any(seg_poly(a, b, poly) < half + pad for a, b, half in self.segs.near(*bounds(poly, 1))):
            return False
        clear = self.R["stream"]["width"] / 2 + self.R["stream"]["keep_clear"]
        x0, _, x1, _ = bounds(poly, clear + 4)   # 네 귀만 보면 물길이 굽은 곳에서 변이 물에 걸친다
        water = [seg for seg in zip(self.course, self.course[1:]) if seg[1][0] > x0 and seg[0][0] < x1]
        return all(math.hypot(*p) < self.ring * 0.93 for p in poly) and all(seg_poly(a, b, poly) > clear for a, b in water)

    def take(self, poly):
        self.taken.add(*bounds(poly), poly)

    @staticmethod
    def at(road, want):
        s = 0
        for i, (a, b) in enumerate(zip(road["line"], road["line"][1:])):
            d = math.dist(a[:2], b[:2])
            if want <= s + d:
                t = (want - s) / d
                return [a[m] + (b[m] - a[m]) * t for m in range(3)], math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), i
            s += d
        return None

    def make_lots(self):
        self.taken, self.segs = Buckets(), Buckets()
        for r in self.roads:
            for a, b in zip(r["line"], r["line"][1:]):
                self.segs.add(min(a[0], b[0]) - 5, min(a[1], b[1]) - 5, max(a[0], b[0]) + 5, max(a[1], b[1]) + 5, (a[:2], b[:2], r["width"] / 2))
        order, wells = {"main": 0, "lane": 1, "alley": 2}, []
        for r in sorted(self.roads, key=lambda r: -order[r["kind"]]):
            rng, s = self.rng("well", r["id"]), 6
            while (hit := self.at(r, s)):
                (x, y, z), way, _ = hit
                yaw, c = way + rng.choice((0, 180)), r["width"] / 2 + 2.6
                p = (x - math.sin(math.radians(yaw)) * c, y + math.cos(math.radians(yaw)) * c)
                poly = rect(*p, 3.8, 3.8, yaw)
                if r["kind"] != "main" and all(math.dist(p, q) > self.R["living"]["well_every"] for q in wells) and self.free(poly):
                    wells.append(p)
                    self.take(poly)
                    self.plots.append(dict(use="well", poly=poly, z=z, at=p, yaw=yaw))
                s += 9
        L = self.R["lots"]
        for r in sorted(self.roads, key=lambda r: order[r["kind"]]):
            for side in (0, 180):
                rng, s = self.rng("lots", r["id"], side), r["width"] / 2 + 1
                while True:
                    thatch = self.R["kinds"]["choga"]["share_near" if r["kind"] == "main" else "share_far"]
                    kind = "choga" if rng.random() < thatch else "giwa"
                    w, d = (rng.uniform(*self.R["kinds"][kind][k]) for k in ("lot_w", "lot_d"))
                    hit = self.at(r, s + w / 2)
                    if not hit:
                        break
                    (x, y, z), way, i = hit
                    yaw, base = way + side + rng.uniform(-L["jitter"], L["jitter"]), math.radians(way + side)
                    off = r["width"] / 2 + L["setback"] + d / 2
                    c = (x - math.sin(base) * off, y + math.cos(base) * off)
                    poly = rect(*c, w, d, yaw)
                    hs = [self.ground(*p) for p in poly + [c]]
                    if i in r["bridge"] or not self.free(poly) or self.near_wall(poly) or max(hs) - min(hs) > L["max_drop"]:
                        s += 2.5
                        continue
                    level = z + max(L["sill"][0], min(L["sill"][1], sum(hs) / len(hs) - z))
                    use = "garden" if rng.random() < L["vacant"] else kind
                    self.take(poly)
                    self.plots.append(dict(use=use, poly=poly, z=level, at=c, yaw=yaw, w=w, d=d, road=r["id"], key=f"{r['id']}:{side}:{round(s)}"))
                    s += w + rng.uniform(*L["side_gap"])

    # 5. 터 닦기: 집터와 길을 평평하게 하고 바깥 땅으로 서서히 잇는다 ---------------------
    def grade_ground(self):
        g, want = self.ground, {}

        def vote(box, look, road):
            for j in range(max(0, int(box[1] - g.y0)), min(g.ny - 1, int(box[3] - g.y0) + 1) + 1):
                for i in range(max(0, int(box[0] - g.x0)), min(g.nx - 1, int(box[2] - g.x0) + 1) + 1):
                    d, z = look((g.x0 + i, g.y0 + j))
                    if d < 4:
                        want.setdefault(j * g.nx + i, []).append((d, z, road))

        for r in self.roads:
            half = r["width"] / 2 + 0.45
            for i, (a, b) in enumerate(zip(r["line"], r["line"][1:])):
                if i in r["bridge"] and i + 1 in r["bridge"]:
                    continue

                def look(p, a=a, b=b):
                    d, t = nearest(p, a, b)
                    return d - half, a[2] + (b[2] - a[2]) * t
                vote(bounds([a, b], half + 4), look, True)
        for q in self.plots:
            def look(p, poly=q["poly"], z=q["z"]):
                return (0 if inside(p, poly) else min(nearest(p, poly[k - 1], poly[k])[0] for k in range(4))), z
            vote(bounds(q["poly"], 4), look, False)
        wide = self.R["stream"]["width"] / 2
        for k, votes in want.items():
            x, y = g.x0 + k % g.nx, g.y0 + k // g.nx
            on = min((v for v in votes if v[2] and v[0] <= 0), default=None)
            if on:
                flat = on[1]
            else:
                mix = [((1 - ease(v[0] / 4)) / (0.15 + v[0]) ** 2, v[1]) for v in votes]
                mix.append((ease(min(v[0] for v in votes) / 4) * 0.4 + 1e-4, g.z[k]))
                flat = sum(a * b for a, b in mix) / sum(a for a, _ in mix)
            g.z[k] += (flat - g.z[k]) * ease((self.stream_dist(x, y) - wide - 1.4) / 2.2)

    # 6. 집: 기단 · 기둥 · 벽 · 지붕을 따로 고른다 ------------------------------------
    def make_houses(self):
        for q in self.plots:
            if q["use"] in self.R["kinds"]:
                self.house(q)
            elif q["use"] == "well":
                z = self.lowest(rect(*q["at"], 2.2, 2.2, q["yaw"]))
                self.props.append(dict(kind="well", at=r3(q["at"]), z0=round(z - 0.15, 3), z1=round(z, 3), r=0.75, h=0.95, yaw=round(q["yaw"], 1)))

    def lowest(self, poly):
        """둘레 여덟 점 중 가장 낮은 땅. 밑면은 늘 여기보다 아래에 둔다."""
        return min(self.ground(*p) for p in [*poly, *(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(poly, poly[1:] + poly[:1]))])

    def step(self, q, p, width, top, block):
        low = self.lowest(rect(*p, width, 0.36, q["yaw"]))
        return dict(slot="step", block=block, at=r3(p), size=[width, 0.36], z0=round(min(low, top) - 0.06, 3), z1=round(top, 3))

    def house(self, q):
        K, rng = self.R["kinds"][q["use"]], self.rng("house", q["key"])
        c, s = math.cos(math.radians(q["yaw"])), math.sin(math.radians(q["yaw"]))
        W, D, yaw = q["w"], q["d"], q["yaw"]

        def put(x, y):
            return q["at"][0] + x * c - y * s, q["at"][1] + x * s + y * c

        choice = {k: pick(rng, K[k]) for k in ("plan", "roof", "wall", "fence", "age")}
        eave, bay, deep = K["eave"], rng.uniform(*K["bay"]), rng.uniform(*K["deep"])
        bays = min(rng.randint(*K["bays"]), int((W - 2 * eave - 1.2) / bay))
        w, hand = bays * bay, rng.choice((-1, 1))
        shift = hand * max(0, (W - w - 2 * eave - 1.2) / 2) * rng.random()
        yc = D / 2 - 0.75 - eave - deep / 2
        front = yc - deep / 2
        blocks = [dict(x=shift, y=yc, w=w, d=deep, bays=bays, rows=2)]
        if choice["plan"] == "ㄱ자":
            ww, room = min(deep * 0.82, 3.6), front + D / 2 - 2.6 - eave
            if room >= bay and w - ww - eave * 2 > 2.6:
                n = min(2, int(room / bay))
                blocks.append(dict(x=shift + hand * (w - ww) / 2, y=front - n * bay / 2, w=ww, d=n * bay, bays=1, rows=n))
            else:
                choice["plan"] = "일자"
        # 바로 옆집들과 조합이 같으면 뼈대는 두고 담과 지붕 마감만 다시 고른다.
        def same():
            mine = (q["use"], bays, *choice.values())
            return any(math.dist(q["at"], o["mid"]) < 70 and mine == (o["kind"], o["bays"], *o["choice"].values()) for o in self.houses)
        for _ in range(12):
            if not same():
                break
            choice.update({k: pick(rng, K[k]) for k in ("wall", "fence", "age")})
        up, post, rise = rng.uniform(*K["plinth"]), rng.uniform(*K["post"]), rng.uniform(*K["rise"])
        top, parts, eaves = q["z"] + up, [], []
        for n, b in enumerate(blocks):
            at, pw, pd = r3(put(b["x"], b["y"])), b["w"] + 0.7, b["d"] + 0.7
            low = self.lowest(rect(*at, pw, pd, yaw))

            def add(slot, z0, z1, size, at=at, n=n, **kw):
                parts.append(dict(slot=slot, block=n, at=r3(at), size=r3(size), z0=round(z0, 3), z1=round(z1, 3), **kw))

            add("plinth", low - 0.12, top, (pw, pd))
            for i in range(b["bays"] + 1):
                for j in range(b["rows"] + 1):
                    if 0 < j < b["rows"] and 0 < i < b["bays"]:
                        continue
                    add("post", top, top + post, (0.2, 0.2), put(b["x"] - b["w"] / 2 + b["w"] * i / b["bays"], b["y"] - b["d"] / 2 + b["d"] * j / b["rows"]))
            add("body", top, top + post, (b["w"] - 0.08, b["d"] - 0.08), bays=b["bays"])
            size = (b["w"] + 2 * eave, b["d"] + 2 * eave)
            lift = rise * min(size) / (deep + 2 * eave)
            add("roof", top + post - 0.12, top + post - 0.12 + lift, size, type=choice["roof"])
            eaves.append(rect(*at, *size, yaw))
        # 대문은 날개채 반대쪽. 큰길에서 대문, 마당, 댓돌까지 걸어 들어갈 길을 먼저 비운다.
        gx = -hand * rng.uniform(0.12, 0.3) * W if len(blocks) > 1 else rng.uniform(-0.28, 0.28) * W
        gx = max(-W / 2 + 1.5, min(W / 2 - 1.5, gx))
        dx = max(shift - w / 2 + 0.9, min(shift + w / 2 - 0.9, gx))
        road = next(r for r in self.roads if r["id"] == q["road"])
        out = put(gx, -D / 2 - 0.2)
        d, t, i = min((*nearest(out, a, b), i) for i, (a, b) in enumerate(zip(road["line"], road["line"][1:])))
        a, b = road["line"][i], road["line"][i + 1]
        foot = [a[m] + (b[m] - a[m]) * t for m in range(3)]
        k = (road["width"] / 2 - 0.4) / max(d, 0.01)
        start = (foot[0] + (out[0] - foot[0]) * k, foot[1] + (out[1] - foot[1]) * k)
        path = [start, out, put(gx, -D / 2 + 1.0), put(dx, front - 1.6), put(dx, front + 0.1)]
        n = math.ceil(up / 0.2)
        for m in range(1, n):
            parts.append(self.step(q, put(dx, front - 0.35 - 0.34 * (n - m - 0.5)), 1.5, q["z"] + up * m / n, 0))
        climb = q["z"] - foot[2]
        n = math.ceil(climb / 0.18) if climb > 0.1 else 0
        for m in range(1, n + 1):
            parts.append(self.step(q, put(gx, -D / 2 - 0.95 + 0.34 * m), 1.6, foot[2] + climb * m / n, -1))
        fence, e = [], 0.22
        line = [(-W / 2 + e, -D / 2 + e), (gx - 0.85, -D / 2 + e), None, (gx + 0.85, -D / 2 + e), (W / 2 - e, -D / 2 + e), (W / 2 - e, D / 2 - e), (-W / 2 + e, D / 2 - e), (-W / 2 + e, -D / 2 + e)]
        for u, v in zip(line, line[1:]):
            if not (u and v and math.dist(u, v) > 0.3):
                continue
            cut = max(1, round(math.dist(u, v) / 2.5))
            for m in range(cut):
                p, r = (put(u[0] + (v[0] - u[0]) * f, u[1] + (v[1] - u[1]) * f) for f in (m / cut, (m + 1) / cut))
                hs = [self.ground(p[0] + (r[0] - p[0]) * f, p[1] + (r[1] - p[1]) * f) for f in (0, 0.25, 0.5, 0.75, 1)]
                fence.append(r3((*p, *r, min(hs) - 0.1, max(min(hs), q["z"]) + 1.25)))
        H = dict(id=f"h{len(self.houses)}", key=q["key"], kind=q["use"], mid=r3(q["at"]), road=q["road"], yaw=round(yaw, 3), lot=[r3(p) for p in q["poly"]],
                 choice=choice, bays=bays, parts=parts, fence=fence, path=[r3(p) for p in path])
        self.houses.append(H)
        self.living(H, q, rng, put, eaves, path, hand)

    # 7. 살림: 장독대는 반드시, 나머지는 마당에 자리가 나는 대로 ------------------------------
    def living(self, H, q, rng, put, eaves, path, hand):
        V, W, D, used = self.R["living"], q["w"], q["d"], []

        def spot(w, d, tries):
            for _ in range(tries):
                x, y = rng.uniform(-W / 2 + 0.5 + w / 2, W / 2 - 0.5 - w / 2), rng.uniform(-D / 2 + 0.5 + d / 2, D / 2 - 0.5 - d / 2)
                poly = rect(*put(x, y), w, d, q["yaw"])
                if not any(overlap(poly, e) for e in eaves + used) and all(seg_poly(a, b, poly) > 0.62 for a, b in zip(path, path[1:])):
                    used.append(poly)
                    return put(x, y), poly
            return None

        def add(kind, p, poly, **kw):
            low = self.lowest(poly)
            self.props.append(dict(kind=kind, house=H["id"], at=r3(p), yaw=round(q["yaw"], 1), z0=round(low - 0.05, 3), z1=round(q["z"], 3), **kw))

        for count in range(rng.randint(*V["jars"]), 1, -1):
            size = [round(math.ceil(count / 2) * 0.62 + 0.3, 2), 1.5]
            hit = spot(*size, 80)
            if hit:
                add("jars", *hit, n=count, size=size)
                break
        stock = (("woodpile", [1.9, 0.8], 0.9), ("mortar", [0.8, 0.8], 0.65), ("straw", [1.7, 1.7], 0.5), ("coop", [1.3, 1.0], 0.45))
        have = set()
        for force in (False, True):
            for kind, size, odds in stock:
                if kind in have or (force and len(have) >= self.R["gate"]["living_min"] - 1) or (not force and rng.random() > odds):
                    continue
                hit = spot(*size, 120 if force else 40)
                if hit:
                    have.add(kind)
                    add(kind, *hit, size=size)
        if rng.random() < V["garden"]:
            hit = spot(2.6, 1.8, 40)
            if hit:
                add("garden", *hit, size=[2.6, 1.8])
        if rng.random() < V["fruit_tree"]:
            hit = spot(2.8, 2.8, 40)
            if hit:
                add("tree", *hit, r=1.35, h=round(rng.uniform(3, 4.2), 2), type="과일나무")
        b, roof = H["parts"][0], next(p for p in H["parts"] if p["slot"] == "roof")
        c, s = math.cos(math.radians(q["yaw"])), math.sin(math.radians(q["yaw"]))
        x, y = (b["size"][0] / 2 + 0.28) * -hand, b["size"][1] * 0.25
        p = (b["at"][0] + x * c - y * s, b["at"][1] + x * s + y * c)
        add("chimney", p, rect(*p, 0.5, 0.5, q["yaw"]), size=[0.5, 0.5], h=round(roof["z0"] - q["z"] - 0.2, 2))

    # 8. 나무: 집터와 길과 물을 다 정한 뒤 남은 땅에 무리 지어 심는다 -------------------------
    def make_trees(self):
        rng, block, spots = self.rng("trees"), Buckets(), Buckets()
        for q in self.plots:
            block.add(*bounds(q["poly"], 1), q["poly"])
        lines = [(a, b) for run in self.wall["runs"] for a, b in zip(run, run[1:])] if self.wall else []
        walls = Buckets()
        for a, b in lines:
            walls.add(*bounds([a, b], 6), (a, b))
        gates = self.wall["gates"] if self.wall else []
        for _ in range(self.R["living"]["wild_trees"] * 9):
            x, y = (rng.uniform(-self.half + 3, self.half - 3) for _ in "xy")
            far, bank = math.hypot(x, y) / self.ring, self.stream_dist(x, y) - self.R["stream"]["width"] / 2
            crowd = (0.1 + 0.9 * ease((far - 0.8) / 0.35)) * (0.5 + 0.9 * self.noise(x, y, 26))
            if rng.random() > crowd and not (2.8 < bank < 6 and rng.random() < 0.3):
                continue
            kind = "버드나무" if bank < 8 else ("소나무" if far > 0.8 and rng.random() < 0.75 else "활엽수")
            r = rng.uniform(1.5, 2.9) if kind != "버드나무" else rng.uniform(1.8, 2.6)
            box, here = (x - r - 1, y - r - 1, x + r + 1, y + r + 1), rect(x, y, 2 * r, 2 * r, 0)
            if bank < 2.4 or any(overlap(here, p) for p in block.near(*box)) or any(math.dist((x, y), p[:2]) < (r + p[2]) * 0.62 for p in spots.near(*box)):
                continue
            if any(nearest((x, y), a, b)[0] < half + r * 0.75 + 0.4 for a, b, half in self.segs.near(*box)):
                continue
            if any(nearest((x, y), a, b)[0] < r + 2.2 for a, b in walls.near(*box)) or any(math.dist((x, y), g["at"][:2]) < g["half"] + r + 3 for g in gates):
                continue
            spots.add(x - r, y - r, x + r, y + r, (x, y, r))
            z = self.ground(x, y)
            self.props.append(dict(kind="tree", at=r3((x, y)), z0=round(self.lowest(rect(x, y, 0.4, 0.4, 0)) - 0.1, 3), z1=round(z, 3), r=round(r, 2), h=round(r * rng.uniform(2.1, 2.9), 2), type=kind))

    def finish_wall(self):
        if not self.wall:
            return
        w, runs = self.R["wall"], []
        for run in self.wall["runs"]:
            row = []
            for a, b in zip(run, run[1:]):
                hs = [self.ground(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in (0, 0.25, 0.5, 0.75, 1)]
                row.append([*a, *b, round(min(hs) - 0.4, 3), round(max(hs) + w["height"], 3)])
            runs.append(row)
        self.wall = dict(thick=w["thick"], gates=self.wall["gates"], runs=runs)

    def build(self):
        for job in (self.make_ground, self.make_roads, self.make_wall, self.make_lots, self.grade_ground, self.make_houses, self.make_trees, self.finish_wall):
            job()
        g = self.ground
        return dict(seed=self.seed, unit="m", axes="x=동 y=북 z=위",
                    ground=dict(x0=g.x0, y0=g.y0, cell=g.cell, nx=g.nx, ny=g.ny, z=r3(g.z)),
                    stream=self.stream, roads=self.roads, wall=self.wall, houses=self.houses, props=self.props,
                    gardens=[dict(poly=[r3(p) for p in q["poly"]], z=round(q["z"], 3), yaw=round(q["yaw"], 1)) for q in self.plots if q["use"] == "garden"])


def plan(rules, seed=None):
    return City(rules, rules["seed"] if seed is None else seed).build()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules", type=Path, default=HERE / "rules.json")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--out", type=Path, default=Path("city.json"))
    args = ap.parse_args()
    city = plan(json.loads(args.rules.read_text("utf8")), args.seed)
    args.out.write_text(json.dumps(city, ensure_ascii=False, separators=(",", ":")), "utf8")
    count = {k: sum(h["kind"] == k for h in city["houses"]) for k in ("choga", "giwa")}
    print(f"{args.out}: 시드 {city['seed']} · 길 {len(city['roads'])}줄 · 초가 {count['choga']}채 · 기와집 {count['giwa']}채 · 나무 {sum(p['kind'] == 'tree' for p in city['props'])}그루")
