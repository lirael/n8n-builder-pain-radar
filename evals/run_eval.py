#!/usr/bin/env python3
"""Regression eval for the radar's triage prompt.

Scores Claude's triage of the golden posts in evals/golden.jsonl against the
expected labels, records the prompt version, and exits with code 1 when a
metric falls below its threshold. Standard library only.

  ANTHROPIC_API_KEY=... python3 evals/run_eval.py
  python3 evals/run_eval.py --model claude-haiku-5-5 --min-kappa 0.7
  python3 evals/run_eval.py --self-test      # no API calls: checks the scorer
  python3 evals/run_eval.py --check-workflows # prompt in the n8n workflows == prompts/triage-system.txt

The same prompt text lives in prompts/triage-system.txt and in the n8n
workflows; the prompt version is a hash of prompt + model, so any change to
either shows up as a new version in the history.
"""
import argparse, csv, datetime, html, json, os, re, ssl, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CATS = ["bug", "feature_request", "docs_gap", "question", "praise", "other"]


def fnv1a(text):
    """32-bit FNV-1a over UTF-8 bytes, same as the n8n workflows use."""
    h = 0x811C9DC5
    for b in text.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return format(h, "08x")


def ssl_context():
    """python.org builds on macOS ship without CA certificates; fall back to the system bundle."""
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats().get("x509_ca") and os.path.exists("/etc/ssl/cert.pem"):
        ctx.load_verify_locations("/etc/ssl/cert.pem")
    return ctx


SSL = ssl_context()


def http_json(url, headers=None, data=None, timeout=60, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers or {})
            with urllib.request.urlopen(req, timeout=timeout, context=SSL) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # retry with backoff
            last = e
            time.sleep(2 * (i + 1))
    raise last


def strip_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def fetch_post(item, cache_dir):
    """Live text of the post, cached per run day so reruns are stable."""
    path = os.path.join(cache_dir, re.sub(r"[^a-zA-Z0-9_-]", "_", item["id"]) + ".json")
    if os.path.exists(path):
        return json.load(open(path))
    if item["id"].startswith("gh-"):
        n = item["id"][3:]
        hdr = {"Accept": "application/vnd.github+json", "User-Agent": "n8n-builder-pain-radar-eval"}
        if os.environ.get("GITHUB_TOKEN"):
            hdr["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        j = http_json(f"https://api.github.com/repos/n8n-io/n8n/issues/{n}", hdr)
        post = {"title": j["title"], "body": (j.get("body") or "")[:4000],
                "labels": [l["name"] for l in j.get("labels", [])]}
    else:
        j = http_json(item["url"] + ".json", {"User-Agent": "n8n-builder-pain-radar-eval"})
        post = {"title": j["title"], "body": strip_html(j["post_stream"]["posts"][0]["cooked"])[:4000],
                "labels": [t if isinstance(t, str) else t.get("name", "") for t in j.get("tags", [])]}
    json.dump(post, open(path, "w"))
    return post


def triage(item, post, system, model, key):
    user = (f"Source: {item['source']}\nTitle: {post['title']}\n"
            f"Labels: {', '.join(post['labels']) or 'none'}\nURL: {item['url']}\n\n{post['body'] or '(no body)'}")
    body = json.dumps({"model": model, "max_tokens": 800, "system": system,
                       "messages": [{"role": "user", "content": user}]}).encode()
    r = http_json("https://api.anthropic.com/v1/messages",
                  {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                  data=body, timeout=120)
    raw = "".join(c.get("text", "") for c in r.get("content", []) if c.get("type") == "text")  # skip thinking blocks
    m = re.search(r"\{[\s\S]*\}", raw)
    return json.loads(m.group(0) if m else raw)


def norm(s):
    return str(s or "").strip().lower().replace(" ", "_").replace("-", "_")


def score(pairs):
    """pairs: list of (expected, predicted, ambiguous). Returns metric dict."""
    n = len(pairs)
    if not n:
        return {"n": 0}
    cat = [(norm(e["category"]), norm(p.get("category"))) for e, p, _ in pairs]
    agree = sum(a == b for a, b in cat)
    labels = set(x for pair in cat for x in pair)
    pe = sum((sum(a == c for a, _ in cat) / n) * (sum(b == c for _, b in cat) / n) for c in labels)
    po = agree / n
    kappa = 1.0 if pe == 1 else (po - pe) / (1 - pe)
    sv = lambda s: int(str(s).strip().upper().lstrip("S") or 0) if re.match(r"^S[1-4]$", str(s).strip(), re.I) else None
    sev = [(sv(e["severity"]), sv(p.get("severity"))) for e, p, _ in pairs]
    sev = [(a, b) for a, b in sev if a and b]
    clear = [(norm(e["category"]), norm(p.get("category"))) for e, p, amb in pairs if not amb]
    ent = [(bool(e["enterprise_relevant"]), bool(p.get("enterprise_relevant"))) for e, p, _ in pairs]
    confusion = {}
    for a, b in cat:
        confusion[f"{a} -> {b}"] = confusion.get(f"{a} -> {b}", 0) + 1
    r = lambda x: round(x, 3)
    return {
        "n": n,
        "categoryAgreement": r(po),
        "categoryAgreementClear": r(sum(a == b for a, b in clear) / len(clear)) if clear else None,
        "kappa": r(kappa),
        "severityExact": r(sum(a == b for a, b in sev) / len(sev)) if sev else 0,
        "severityWithinOne": r(sum(abs(a - b) <= 1 for a, b in sev) / len(sev)) if sev else 0,
        "enterpriseAgreement": r(sum(a == b for a, b in ent) / n),
        "confusion": confusion,
    }


def check_workflows(system):
    """The prompt is pasted into two n8n Code nodes. Fail if either drifted from prompts/triage-system.txt."""
    found, bad = 0, []
    for name in ("radar-1-daily-scan.json", "radar-5-regression-eval.json"):
        path = os.path.join(ROOT, "workflows", name)
        if not os.path.exists(path):
            continue
        for node in json.load(open(path))["nodes"]:
            if node["name"] not in ("Build triage request", "Build triage requests"):
                continue
            js = node.get("parameters", {}).get("jsCode", "")
            if "const system = `" in js:
                found += 1
                if js.split("const system = `")[1].split("`;")[0] != system:
                    bad.append(f"{name} / {node['name']}")
            for line in js.splitlines():
                if line.startswith("const system = \""):
                    found += 1
                    if json.loads(line[len("const system = "):].rstrip(";")) != system:
                        bad.append(f"{name} / {node['name']}")
    return found, bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("RADAR_TRIAGE_MODEL", "claude-haiku-5-5"))
    ap.add_argument("--prompt", default=os.path.join(ROOT, "prompts", "triage-system.txt"))
    ap.add_argument("--golden", default=os.path.join(HERE, "golden.jsonl"))
    ap.add_argument("--min-agreement", type=float, default=0.80)
    ap.add_argument("--min-kappa", type=float, default=0.70)
    ap.add_argument("--min-severity-within-one", type=float, default=0.85)
    ap.add_argument("--max-unreachable", type=float, default=0.20, help="share of posts that may fail to load")
    ap.add_argument("--self-test", action="store_true", help="predict the expected labels; no network")
    ap.add_argument("--check-workflows", action="store_true", help="only check the n8n workflows use prompts/triage-system.txt")
    a = ap.parse_args()

    system = open(a.prompt).read()
    if a.check_workflows:
        found, bad = check_workflows(system)
        print(f"{found} prompt copies checked" + (": drifted in " + ", ".join(bad) if bad else ": all match"))
        sys.exit(1 if bad or not found else 0)
    golden_text = open(a.golden).read()
    golden = [json.loads(l) for l in golden_text.splitlines() if l.strip()]
    prompt_version = fnv1a(system + "|" + a.model)
    golden_version = fnv1a(golden_text)
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not a.self_test and not key:
        sys.exit("Set ANTHROPIC_API_KEY (or use --self-test).")

    day = datetime.date.today().isoformat()
    cache = os.path.join(HERE, ".cache", day)
    if not a.self_test:
        os.makedirs(cache, exist_ok=True)
    pairs, errors, rows = [], [], []
    for item in golden:
        try:
            if a.self_test:
                pred = dict(item["expected"])
            else:
                pred = triage(item, fetch_post(item, cache), system, a.model, key)
            pairs.append((item["expected"], pred, item.get("ambiguous", False)))
            rows.append({"id": item["id"], "expected": item["expected"], "predicted": pred})
            ok = norm(pred.get("category")) == norm(item["expected"]["category"])
            print(f"{'✓' if ok else '✗'} {item['id']:<14} expected {item['expected']['category']}/{item['expected']['severity']}"
                  f"  got {pred.get('category')}/{pred.get('severity')}")
        except Exception as e:
            errors.append({"id": item["id"], "error": str(e)[:200]})
            print(f"! {item['id']:<14} {e}")

    m = score(pairs)
    unreachable = len(errors) / len(golden)
    checks = {
        "categoryAgreement": (m.get("categoryAgreement", 0), a.min_agreement),
        "kappa": (m.get("kappa", 0), a.min_kappa),
        "severityWithinOne": (m.get("severityWithinOne", 0), a.min_severity_within_one),
    }
    failures = [f"{k} {v:.2f} < {t:.2f}" for k, (v, t) in checks.items() if v < t]
    if unreachable > a.max_unreachable:
        failures.append(f"{len(errors)} of {len(golden)} posts could not be triaged")
    passed = not failures

    result = {"runAt": datetime.datetime.now().isoformat(timespec="seconds"), "promptVersion": prompt_version,
              "model": a.model, "goldenVersion": golden_version, "selfTest": a.self_test, **m,
              "unreachable": len(errors), "passed": passed, "failures": failures, "errors": errors, "items": rows}
    if not a.self_test:
        os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
        out = os.path.join(HERE, "results", f"{day}_{prompt_version}.json")
        json.dump(result, open(out, "w"), indent=2, ensure_ascii=False)
        hist = os.path.join(HERE, "results", "history.csv")
        new = not os.path.exists(hist)
        with open(hist, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["runAt", "promptVersion", "model", "goldenVersion", "n", "categoryAgreement",
                            "kappa", "severityExact", "severityWithinOne", "enterpriseAgreement", "passed"])
            w.writerow([result["runAt"], prompt_version, a.model, golden_version, m.get("n"), m.get("categoryAgreement"),
                        m.get("kappa"), m.get("severityExact"), m.get("severityWithinOne"), m.get("enterpriseAgreement"), passed])

    print("\n" + json.dumps({k: result[k] for k in ["promptVersion", "model", "goldenVersion", "n", "categoryAgreement",
                                                     "categoryAgreementClear", "kappa", "severityExact",
                                                     "severityWithinOne", "enterpriseAgreement", "unreachable", "passed"]}, indent=2))
    if failures:
        print("FAILED: " + "; ".join(failures))
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
