#!/usr/bin/env python3
"""素材パッケージ生成ツール (CD Meta 原稿フロー用)

使い方:
  material_pack.py --keywords "韓国ドラマ,製作委員会,国際化" --limit 5 \
      --output ~/workspace/projects/cd-meta/materials/test-pack.md

動作:
  1. cleaned コーパス (~/workspace/knowledge/articles/cleaned/) を検索する。
     ファイル名と本文の両方を対象に、キーワードのヒット数でスコアリングする
     (タイトルヒットは重み付け)。
  2. 上位 N 件について、本文の先頭 --max-chars 字 (既定 6000) を
     Gemini (gemini-3.5-flash-lite) に渡し、要約・論点・特徴的な言い回しを
     抽出する。
  3. 結果を1つの Markdown「素材パッケージ」にまとめて出力する。
     末尾に API のトークン使用量合計を記録する。

Gemini の呼び出しは custom.gemini のヘルパー経由 (キーはこのスクリプトでは
扱わない)。
"""
import argparse, json, os, re, subprocess, sys
from datetime import datetime

CORPUS = os.path.expanduser("~/workspace/knowledge/articles/cleaned")
GEMINI = os.path.expanduser("~/workspace/custom-connectors/custom.gemini/bin/gemini.py")
MODEL = "gemini-3.5-flash-lite"

PROMPT_TEMPLATE = """以下は、批評チャンネル「コンテンツ探偵メタ」の過去記事です。この記事を、新しい原稿の素材として使える形に整理してください。

# 出力形式
## 要約
（200字程度で、この記事が何を論じているか）
## 論点
（主要な主張・論点を箇条書きで。各項目は1〜2行）
## 特徴的な言い回し・概念
（この著者特有の概念、用語、言い回しを箇条書きで。原文の表現をそのまま引用すること）

# 記事タイトル
{title}

# 記事本文
{text}
"""


def title_of(filename: str) -> str:
    name = filename[:-4] if filename.endswith(".txt") else filename
    # 末尾の -<ページID断片> を除く
    return re.sub(r"-[0-9a-f]{8}$", "", name)


def search(keywords, limit):
    """キーワードでコーパスをスコアリングし、上位 limit 件を返す。"""
    results = []
    for fn in os.listdir(CORPUS):
        if not fn.endswith(".txt"):
            continue
        path = os.path.join(CORPUS, fn)
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        if len(text.strip()) < 50:  # 空白・断片ページは素材にならない
            continue
        title = title_of(fn)
        score = 0
        hits = {}
        for kw in keywords:
            in_title = title.count(kw)
            in_body = text.count(kw)
            if in_title or in_body:
                hits[kw] = {"title": in_title, "body": in_body}
                score += in_title * 20 + min(in_body, 30)
        if score > 0:
            results.append({"file": fn, "title": title, "path": path,
                            "chars": len(text), "score": score, "hits": hits,
                            "text": text})
    results.sort(key=lambda r: (-r["score"], -r["chars"]))
    return results[:limit]


def call_gemini(title, text, max_chars, max_tokens):
    prompt = PROMPT_TEMPLATE.format(title=title, text=text[:max_chars])
    proc = subprocess.run(
        [sys.executable, GEMINI, "generate", "--stdin",
         "--model", MODEL, "--max-tokens", str(max_tokens)],
        input=prompt, capture_output=True, text=True, timeout=300)
    out = proc.stdout.strip()
    try:
        res = json.loads(out)
    except json.JSONDecodeError:
        return {"ok": False, "error": f"JSON parse failed: {out[:200]} stderr={proc.stderr[:200]}"}
    if not res.get("ok"):
        return {"ok": False, "error": json.dumps(res, ensure_ascii=False)[:400]}
    text = res.get("text", "")
    # Gemini が付ける前置き文を落とし、「## 要約」から始める
    idx = text.find("## 要約")
    if idx > 0:
        text = text[idx:]
    return {"ok": True, "text": text, "usage": res.get("usage", {})}


def main():
    ap = argparse.ArgumentParser(description="素材パッケージ生成")
    ap.add_argument("--keywords", required=True, help="カンマ区切りのキーワード")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--output", required=True)
    ap.add_argument("--max-chars", type=int, default=6000,
                    help="Geminiへ渡す本文の上限字数 (既定 6000)")
    ap.add_argument("--max-tokens", type=int, default=2048,
                    help="Gemini出力の上限トークン (既定 2048)")
    args = ap.parse_args()

    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    if not keywords:
        print(json.dumps({"ok": False, "error": "keywords empty"}, ensure_ascii=False))
        sys.exit(1)

    matches = search(keywords, args.limit)
    now = datetime.now().strftime("%Y-%m-%d %H:%M JST")

    lines = []
    lines.append("# 素材パッケージ")
    lines.append("")
    lines.append(f"- 生成日時: {now}")
    lines.append(f"- キーワード: {', '.join(keywords)}")
    lines.append(f"- 使用モデル: {MODEL}（各記事の先頭{args.max_chars}字までを投入）")
    lines.append(f"- 対象記事: {len(matches)}件")
    lines.append("")
    lines.append("---")
    lines.append("")

    totals = {"promptTokenCount": 0, "candidatesTokenCount": 0,
              "thoughtsTokenCount": 0, "totalTokenCount": 0}
    failures = []

    for i, m in enumerate(matches, 1):
        hit_desc = ", ".join(
            f"{kw}（題{k['title']}/文{k['body']}）" for kw, k in m["hits"].items())
        lines.append(f"## {i}. {m['title']}")
        lines.append("")
        lines.append(f"- 元ファイル: `cleaned/{m['file']}`（全文{m['chars']}字）")
        lines.append(f"- キーワードヒット: {hit_desc}")
        lines.append("")
        r = call_gemini(m["title"], m["text"], args.max_chars, args.max_tokens)
        if r["ok"]:
            lines.append(r["text"].strip())
            u = r["usage"]
            for key in totals:
                totals[key] += int(u.get(key, 0) or 0)
            lines.append("")
            lines.append(f"<!-- usage: {json.dumps(u, ensure_ascii=False)} -->")
        else:
            failures.append({"title": m["title"], "error": r["error"]})
            lines.append(f"（Gemini抽出に失敗: {r['error']}）")
        lines.append("")
        lines.append("---")
        lines.append("")

    lines.append("## トークン使用量（合計）")
    lines.append("")
    lines.append(f"- 入力: {totals['promptTokenCount']} / 出力: {totals['candidatesTokenCount']}"
                 f" / 思考: {totals['thoughtsTokenCount']} / 合計: {totals['totalTokenCount']}")
    if failures:
        lines.append(f"- 失敗: {len(failures)}件")
    lines.append("")

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(json.dumps({"ok": True, "output": args.output, "articles": len(matches),
                      "titles": [m["title"] for m in matches],
                      "usage_total": totals, "failures": failures},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
