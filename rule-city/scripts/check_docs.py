"""규칙 문서를 검사하는 관문. 규칙이 많아져 AI 가 못 읽게 되는 일을 막는다. 하나라도 걸리면 종료 코드 1.

    python check_docs.py 폴더 [--head SKILL.md] [--head-kb 8] [--doc-kb 12]

보는 것: 첫 문서 크기 · 딸린 문서 크기 · 끊긴 링크 · 아무도 안 가리키는 문서 · 두 곳에 적힌 같은 규칙 · 규칙에 섞인 작업 일지 · 남에게 보이면 안 되는 것(경로·메일·키)
"""
import argparse
from pathlib import Path
import re
import sys
from urllib.parse import unquote

HEADS = ("SKILL.md", "AGENTS.md", "CLAUDE.md", "README.md")
PRIVATE = {
    "개인 폴더 경로": r"[A-Za-z]:\\+Users\\+[^\\\s<]+|/(?:Users|home)/(?!<)[\w.-]+", "메일 주소": r"[\w.+-]+@[\w-]+\.[a-z]{2,}",
    "비밀 키": r"\b(?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}|AIza[\w-]{30,}|ghp_\w{30,}|AKIA[A-Z0-9]{16}",
}


def check(root, head, head_kb, doc_kb):
    docs = [p for p in sorted(root.rglob("*.md")) if not any(q.startswith(".") for q in p.relative_to(root).parts)]
    bad, linked, said = [], {head.resolve()}, {}
    for p in docs:
        text, name = p.read_text("utf8"), p.relative_to(root).as_posix()
        history = re.search(r"history|이력|기록|changelog", name, re.I)
        size, limit = len(text.encode("utf8")) / 1024, head_kb if p == head else doc_kb
        if size > limit and not history:
            bad.append(f"{name}: {size:.1f}KB. {limit}KB 를 넘었다. 작업별로 나누고 첫 문서에는 '언제 읽는지'만 남긴다")
        for link in re.findall(r"\]\(([^)#\s]+)[^)]*\)", text):
            if re.match(r"[/\\\\]", unquote(link)):
                bad.append(f"{name}: 링크는 이 문서에서 시작하는 길로 적는다 → {link}")    # 남의 서버(//이름)를 건드리지 않게
            elif not re.match(r"[a-z]+:", link):
                to = (p.parent / unquote(link)).resolve()
                linked.add(to)
                if not to.exists():
                    bad.append(f"{name}: 링크가 끊겼다 → {link}")
        code = False
        for n, line in enumerate(text.splitlines(), 1):
            code ^= line.startswith("```")
            for what, rule in PRIVATE.items():
                if re.search(rule, line):
                    bad.append(f"{name}:{n}: {what}가 들어 있다")
            plain = re.sub(r"[\s*`|-]+", " ", line).strip()
            if code or history or len(plain) < 28 or line.startswith("#"):
                continue
            if re.search(r"\b20\d\d-\d\d-\d\d\b", line):
                bad.append(f"{name}:{n}: 날짜가 있는 줄은 작업 일지다. history.md 로 옮긴다")
            if plain in said and said[plain][0] != name:
                bad.append(f"{name}:{n}: {said[plain][0]}:{said[plain][1]} 와 같은 규칙이다. 한 곳에만 둔다")
            said.setdefault(plain, (name, n))
    bad += [f"{p.relative_to(root).as_posix()}: 아무 문서도 가리키지 않는다. AI 가 있는 줄 모른다" for p in docs if p.resolve() not in linked]
    return docs, bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--head")
    ap.add_argument("--head-kb", type=float, default=8)
    ap.add_argument("--doc-kb", type=float, default=12)
    args = ap.parse_args()
    head = next((args.folder / n for n in ([args.head] if args.head else HEADS) if (args.folder / n).exists()), None)
    if not head:
        sys.exit(f"첫 문서가 없다: {' · '.join(HEADS)}")
    docs, bad = check(args.folder, head, args.head_kb, args.doc_kb)
    for line in bad:
        print("막힘 ", line)
    print(f"{'문서 관문 통과' if not bad else f'막힘 {len(bad)}건'} · 문서 {len(docs)}개 · 첫 문서 {head.stat().st_size / 1024:.1f}KB")
    sys.exit(1 if bad else 0)
