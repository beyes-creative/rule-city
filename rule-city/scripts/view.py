"""city.json 을 브라우저로 열어 보는 파일 하나(HTML)로 만든다. 관문에 걸린 곳은 빨간 핀으로 선다.

    python view.py city.json [--out city.html] [--report report.json] [--rules rules.json] [--obj city.obj]

인터넷도 추가 설치도 필요 없다. --obj 를 주면 블렌더·언리얼이 읽는 모형도 함께 쓴다(미터, Z 위).
숫자가 다 맞아도 눈으로 한 번은 돌려 본다. 관문은 '틀린 곳'만 알고 '못생긴 곳'은 모른다.
"""
import argparse
from array import array
import base64
import hashlib
import json
import math
from pathlib import Path

from geo import Ground, rect
from gate import Gate

COLOR = {
    "길": (176, 141, 101), "골목": (164, 131, 94), "물": (62, 104, 116), "돌": (158, 150, 136), "흙": (186, 152, 108), "기둥": (98, 62, 40),
    "초가": (202, 163, 92), "묵은이엉": (163, 137, 94), "기와": (70, 74, 80), "이끼": (82, 92, 76), "흙벽": (206, 170, 118), "회벽": (232, 225, 208), "판벽": (128, 88, 56), "화방벽": (188, 172, 152),
    "문": (92, 58, 36), "창": (240, 232, 210), "담": (168, 148, 120), "기와담": (150, 142, 132), "싸리울": (142, 112, 66), "성벽": (190, 182, 166), "나무": (74, 108, 58), "솔": (58, 92, 58), "과일": (118, 140, 62), "줄기": (94, 70, 50),
    "옹기": (96, 62, 46), "장작": (150, 110, 70), "짚": (206, 174, 104), "텃밭": (108, 126, 64), "핀": (240, 40, 24),
}


class Mesh:
    """꼭짓점(위치+색)과 삼각형 번호. 물체마다 어디부터 어디까지인지도 적어 둔다(OBJ 이름용)."""
    def __init__(self):
        self.v, self.c, self.i, self.names = array("f"), array("B"), array("I"), []

    def name(self, text):
        self.names.append((text, len(self.i)))

    def poly(self, pts, color, shade=1.0):
        k = len(self.v) // 3
        for p in pts:
            self.v.extend(p)
            self.c.extend([max(0, min(255, round(c * shade))) for c in color] + [255])
        for n in range(1, len(pts) - 1):
            self.i.extend((k, k + n, k + n + 1))

    def prism(self, ring, z0, z1, color, top=None):
        low, high = [(x, y, z0) for x, y in ring], [(x, y, z1) for x, y in ring]
        for n in range(len(ring)):
            self.poly([low[n - 1], low[n], high[n], high[n - 1]], color)
        self.poly(high, top or color)

    def cone(self, x, y, z0, z1, r, color, sides=7, tip=0.0):
        ring = [(math.cos(2 * math.pi * n / sides), math.sin(2 * math.pi * n / sides)) for n in range(sides)]
        for n, (a, b) in enumerate(ring):
            c, d = ring[n - 1]
            self.poly([(x + c * r, y + d * r, z0), (x + a * r, y + b * r, z0), (x + a * tip, y + b * tip, z1), (x + c * tip, y + d * tip, z1)], color)


def roof(m, p, yaw, color):
    """맞배는 용마루가 끝까지, 우진각은 네 면이 모이고, 팔작은 그 중간이다."""
    (w, d), z0, z1 = p["size"], p["z0"], p["z1"]
    if d > w:
        yaw, w, d = yaw + 90, d, w
    kind = p["type"]
    ridge = w if kind.startswith("맞배") else max(0.6, w - d * (0.5 if kind in ("팔작", "까치구멍") else 0.9))
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    a, b = ((p["at"][0] + k * ridge / 2 * c, p["at"][1] + k * ridge / 2 * s, z1) for k in (-1, 1))
    q = [(x, y, z0) for x, y in rect(*p["at"], w, d, yaw)]
    for pts in ([q[0], q[1], b, a], [q[2], q[3], a, b], [q[1], q[2], b], [q[3], q[0], a], q[::-1]):
        m.poly(pts, color)


def house(m, h):
    look, yaw = h["choice"], h["yaw"]
    thatch = h["kind"] == "choga"
    tile = COLOR["묵은이엉" if look["age"] == "묵은이엉" else "초가"] if thatch else COLOR["이끼" if look["age"] == "이끼" else "기와"]
    front = [p for p in h["parts"] if p["slot"] == "body" and p["block"] == 0][0]
    for p in h["parts"]:
        ring = rect(*p["at"], *p["size"], yaw)
        if p["slot"] == "roof":
            roof(m, p, yaw, tile)
        else:
            color = {"plinth": COLOR["돌"], "step": COLOR["돌"], "post": COLOR["기둥"], "body": COLOR[look["wall"]]}[p["slot"]]
            m.prism(ring, p["z0"], p["z1"], color)
        if p is front:
            # 앞면 칸마다 문이나 창을 하나씩. 대문에서 오는 길과 가장 가까운 칸이 문이다.
            (ax, ay), (bx, by) = ring[0], ring[1]
            n, door = p["bays"], h["path"][-1]
            out = ((by - ay) / p["size"][0] * 0.04, -(bx - ax) / p["size"][0] * 0.04)
            at = [(ax + (bx - ax) * (k + 0.5) / n, ay + (by - ay) * (k + 0.5) / n) for k in range(n)]
            gate = min(range(n), key=lambda k: math.dist(at[k], door))
            for k, (x, y) in enumerate(at):
                half, lo, hi = (0.28, 0.05, 1.85) if k == gate else (0.2, 0.75, 1.6)
                ux, uy = (bx - ax) / n * half, (by - ay) / n * half
                m.poly([(x + s * ux + out[0], y + s * uy + out[1], p["z0"] + z) for s, z in ((-1, lo), (1, lo), (1, hi), (-1, hi))], COLOR["문" if k == gate else "창"])
    wall = COLOR.get(look["fence"], COLOR["담"])
    for x0, y0, x1, y1, z0, z1 in h["fence"]:
        bar(m, (x0, y0), (x1, y1), 0.28, z0, z1, wall, COLOR["기와"] if look["fence"] == "기와담" else None)


def bar(m, a, b, thick, z0, z1, color, top=None):
    size = math.dist(a, b) or 1
    nx, ny = (a[1] - b[1]) / size * thick / 2, (b[0] - a[0]) / size * thick / 2
    m.prism([(a[0] - nx, a[1] - ny), (b[0] - nx, b[1] - ny), (b[0] + nx, b[1] + ny), (a[0] + nx, a[1] + ny)], z0, z1, color, top)


def strip(m, line, width, color, lift=0.03, thick=0.0):
    """길과 물. 꺾이는 곳에서 틈이 벌어지지 않게 앞뒤 방향의 평균으로 폭을 잡는다."""
    side = []
    for i, p in enumerate(line):
        a, b = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
        size = math.dist(a[:2], b[:2]) or 1
        nx, ny = (a[1] - b[1]) / size * width / 2, (b[0] - a[0]) / size * width / 2
        side.append(((p[0] + nx, p[1] + ny, p[2] + lift), (p[0] - nx, p[1] - ny, p[2] + lift)))
    for (a, b), (c, d) in zip(side, side[1:]):
        m.poly([b, d, c, a], color)
        if thick:
            for u, v in ((a, c), (d, b)):
                m.poly([u, v, (*v[:2], v[2] - thick), (*u[:2], u[2] - thick)], color)


def build(city):
    m, g = Mesh(), city["ground"]
    G = Ground(**g)
    m.name("땅")
    skip = 2
    xs, ys = range(0, g["nx"], skip), range(0, g["ny"], skip)
    for j in ys:
        for i in xs:
            x, y = g["x0"] + i * g["cell"], g["y0"] + j * g["cell"]
            z = g["z"][j * g["nx"] + i]
            steep = min(1, (abs(G(x + 2, y) - G(x - 2, y)) + abs(G(x, y + 2) - G(x, y - 2))) / 4)
            far = min(1, max(0, (math.hypot(x, y) - 90) / 60))
            spot = 0.94 + 0.06 * math.sin(x * 0.31 + 2 * math.sin(y * 0.23))
            m.v.extend((x, y, z))
            m.c.extend([round(min(255, (a + (b - a) * far + (c - a) * steep * 0.5) * spot)) for a, b, c in zip((168, 150, 104), (118, 132, 82), (140, 120, 92))] + [255])
    n = len(xs)
    for j in range(len(ys) - 1):
        for i in range(n - 1):
            k = j * n + i
            m.i.extend((k, k + 1, k + n + 1, k, k + n + 1, k + n))
    m.name("물")
    strip(m, city["stream"]["line"], city["stream"]["width"], COLOR["물"], 0)
    for r in city["roads"]:
        m.name(r["id"])
        strip(m, r["line"], r["width"], COLOR["골목" if r["kind"] == "alley" else "길"], 0.06 if r["kind"] == "main" else 0.04)
        for a, b in zip(r["bridge"], r["bridge"][1:]):
            if b == a + 1:
                strip(m, r["line"][a:b + 1], r["width"], COLOR["돌"], 0.08, 0.5)
    for h in city["houses"]:
        m.name(h["id"])
        house(m, h)
    m.name("살림과_나무")
    for p in city["props"]:
        (x, y), z, kind = p["at"], p["z0"], p["kind"]
        if kind == "tree":
            pine, r, h = p.get("type") == "소나무", p["r"], p["h"]
            m.cone(x, y, z - 0.2, z + h * 0.5, 0.14 + h * 0.015, COLOR["줄기"], 5, 0.08)
            leaf = COLOR["과일" if p.get("type") == "과일나무" else "솔" if pine else "나무"]
            m.cone(x, y, z + h * 0.35, z + h * (0.7 if pine else 0.62), r * (1 if pine else 0.75), leaf, 7, r * (0.5 if pine else 1))
            m.cone(x, y, z + h * (0.65 if pine else 0.62), z + h, r * (0.8 if pine else 1), leaf, 7, 0.05 if pine else r * 0.35)
        elif kind == "well":
            m.cone(x, y, z, z + p["h"], p["r"], COLOR["돌"], 8, p["r"] * 0.95)
        elif kind == "jars":
            m.prism(rect(x, y, *p["size"], p["yaw"]), z, p["z1"] + 0.12, COLOR["돌"])
            for k in range(p["n"]):
                u, v = rect(x, y, p["size"][0] * (0.2 + 0.6 * (k % 4) / 3), p["size"][1] * 0.5, p["yaw"])[k % 4]
                m.cone(u, v, p["z1"] + 0.12, p["z1"] + 0.75, 0.2, COLOR["옹기"], 7, 0.24)
        else:
            tall = p.get("h", {"woodpile": 1.1, "straw": 1.6, "coop": 0.9, "mortar": 0.6, "garden": 0.16}.get(kind, 0.6))
            color = COLOR[{"woodpile": "장작", "straw": "짚", "garden": "텃밭", "coop": "판벽"}.get(kind, "돌")]
            if kind == "straw":
                m.cone(x, y, z, z + tall, p["size"][0] / 2, color, 8)
            else:
                m.prism(rect(x, y, *p["size"], p["yaw"]), z, z + tall, color)
    if city["wall"]:
        m.name("성벽")
        for run in city["wall"]["runs"]:
            for x0, y0, x1, y1, z0, z1 in run:
                bar(m, (x0, y0), (x1, y1), 2.2, z0, z1, COLOR["성벽"])
        for gate in city["wall"]["gates"]:
            (ax, ay, *_), (bx, by, *_) = gate["ends"]
            top = max(q[5] for run in city["wall"]["runs"] for q in run if min(math.dist(q[:2], e[:2]) for e in gate["ends"]) < 14 or min(math.dist(q[2:4], e[:2]) for e in gate["ends"]) < 14)
            bar(m, (ax, ay), (bx, by), 3.4, top - 1.0, top + 0.5, COLOR["성벽"])
            if gate["kind"] == "gate":
                size = math.dist((ax, ay), (bx, by))
                yaw = math.degrees(math.atan2(by - ay, bx - ax))
                mid = ((ax + bx) / 2, (ay + by) / 2)
                m.prism(rect(*mid, size * 0.8, 3.0, yaw), top + 0.5, top + 3.0, COLOR["기둥"])
                roof(m, dict(at=mid, size=(size * 1.05, 5.4), z0=top + 2.8, z1=top + 5.2, type="팔작"), yaw, COLOR["기와"])
    return m


def obj(m, path):
    with path.open("w", encoding="utf8") as f:
        f.write("# 미터 단위, Z 가 위. 색은 꼭짓점 색으로 들어 있다.\n")
        for k in range(0, len(m.v), 3):
            c = m.c[k // 3 * 4:k // 3 * 4 + 3]
            f.write(f"v {m.v[k]:.3f} {m.v[k + 1]:.3f} {m.v[k + 2]:.3f} {c[0] / 255:.3f} {c[1] / 255:.3f} {c[2] / 255:.3f}\n")
        for (name, a), (_, b) in zip(m.names, m.names[1:] + [("", len(m.i))]):
            f.write(f"o {'_'.join(name.split())}\n")
            for k in range(a, b, 3):
                f.write(f"f {m.i[k] + 1} {m.i[k + 1] + 1} {m.i[k + 2] + 1}\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("city", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--report", type=Path)
    ap.add_argument("--rules", type=Path, default=Path(__file__).with_name("rules.json"))
    ap.add_argument("--obj", type=Path)
    args = ap.parse_args()
    raw = args.city.read_bytes()
    city = json.loads(raw.decode("utf8"))
    report = args.report or args.city.with_name("report.json")
    found = None
    if report.exists():
        try:
            candidate = json.loads(report.read_text("utf8"))
            if (isinstance(candidate, dict)
                    and candidate.get("seed") == city["seed"]
                    and candidate.get("city_sha256") == hashlib.sha256(raw).hexdigest()
                    and candidate.get("rules_sha256") == hashlib.sha256(args.rules.read_bytes()).hexdigest()
                    and isinstance(candidate.get("found"), list)
                    and isinstance(candidate.get("checked_gates"), list)):
                found = candidate
        except (ValueError, OSError):
            pass
        if found is None:
            print("이전 검사 결과를 사용할 수 없습니다. gate.py 를 다시 돌리세요.")
    complete = bool(found and found.get("complete") is True
                    and sorted(found["checked_gates"]) == sorted(Gate.ALL))
    passed = bool(complete and found.get("passed") is True and not found["found"])
    mesh, G = build(city), Ground(**city["ground"])
    if args.obj:
        obj(mesh, args.obj)
        print(f"{args.obj}: 삼각형 {len(mesh.i) // 3:,}개")
    pins = [dict(f, at=[f["at"][0], f["at"][1], max(G(*f["at"][:2]), *f["at"][2:])]) for f in (found or {}).get("found", [])][:400]
    data = dict(seed=city["seed"], houses=len(city["houses"]), roads=len(city["roads"]), checked=bool(found), complete=complete, passed=passed, failures=len((found or {}).get("found", [])),
                checked_count=len((found or {}).get("checked_gates", [])), total_gates=len(Gate.ALL), pins=pins, ground=G(0, 0),
                v=base64.b64encode(mesh.v.tobytes()).decode(), c=base64.b64encode(mesh.c.tobytes()).decode(), i=base64.b64encode(mesh.i.tobytes()).decode())
    page = (Path(__file__).with_name("view.html")).read_text("utf8").replace("/*도시*/null", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
    out = args.out or args.city.with_suffix(".html")
    out.write_text(page, "utf8")
    print(f"{out}: 브라우저로 여세요 ({out.stat().st_size / 1e6:.1f}MB){'' if found else ' · gate.py 를 먼저 돌리면 걸린 곳이 핀으로 보입니다'}")
