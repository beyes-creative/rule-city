"""평면 기하 몇 가지. 짓는 쪽(plan_city)과 검사하는 쪽(gate)이 함께 쓰는 것은 이 파일뿐이다."""
import math


def rect(cx, cy, w, d, yaw):
    """가운데 (cx, cy), 가로 w · 세로 d, 반시계 yaw(도)인 네모의 네 귀."""
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in ((-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2))]


def overlap(a, b, slack=1e-6):
    """볼록 다각형 둘이 겹치는가(분리축 검사). 맞닿기만 한 것은 겹침이 아니다."""
    for poly in (a, b):
        for i, (x, y) in enumerate(poly):
            px, py = poly[i - 1]
            nx, ny = py - y, x - px
            size = math.hypot(nx, ny) or 1
            pa = [(u * nx + v * ny) / size for u, v in a]
            pb = [(u * nx + v * ny) / size for u, v in b]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= slack:
                return False
    return True


def nearest(p, a, b):
    """선분 ab 에서 p 와 가장 가까운 점까지의 (거리, 0~1 위치)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0 if n == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(a[0] + dx * t - p[0], a[1] + dy * t - p[1]), t


def crosses(a, b, c, d):
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def inside(p, poly):
    hit = False
    for i, (x, y) in enumerate(poly):
        u, v = poly[i - 1]
        if (y > p[1]) != (v > p[1]) and p[0] < (u - x) * (p[1] - y) / (v - y) + x:
            hit = not hit
    return hit


def seg_poly(a, b, poly):
    """선분과 다각형 사이 거리(닿거나 들어가면 0)."""
    if inside(a, poly) or inside(b, poly):
        return 0.0
    best = 1e9
    for i, q in enumerate(poly):
        p = poly[i - 1]
        if crosses(a, b, p, q):
            return 0.0
        best = min(best, nearest(p, a, b)[0], nearest(a, p, q)[0], nearest(b, p, q)[0])
    return best


class Buckets:
    """가까운 것만 빨리 찾는 모눈 상자."""
    def __init__(self, cell=16):
        self.cell, self.box = cell, {}

    def add(self, x0, y0, x1, y1, item):
        c = self.cell
        for i in range(int(x0 // c), int(x1 // c) + 1):
            for j in range(int(y0 // c), int(y1 // c) + 1):
                self.box.setdefault((i, j), []).append(item)

    def near(self, x0, y0, x1, y1):
        c, seen, out = self.cell, set(), []
        for i in range(int(x0 // c), int(x1 // c) + 1):
            for j in range(int(y0 // c), int(y1 // c) + 1):
                for it in self.box.get((i, j), ()):
                    if id(it) not in seen:
                        seen.add(id(it))
                        out.append(it)
        return out


def bounds(poly, pad=0):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad


class Ground:
    """높이 격자. 어디든 (x, y) 를 물으면 네 귀를 섞어 높이를 준다."""
    def __init__(self, x0, y0, cell, nx, ny, z):
        self.x0, self.y0, self.cell, self.nx, self.ny, self.z = x0, y0, cell, nx, ny, z

    def __call__(self, x, y):
        u = max(0, min(self.nx - 1.001, (x - self.x0) / self.cell))
        v = max(0, min(self.ny - 1.001, (y - self.y0) / self.cell))
        i, j = int(u), int(v)
        a, b, n, z = u - i, v - j, self.nx, self.z
        k = j * n + i
        return (z[k] * (1 - a) + z[k + 1] * a) * (1 - b) + (z[k + n] * (1 - a) + z[k + n + 1] * a) * b
