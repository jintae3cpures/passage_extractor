"""
지문 검증·해시·저장 유틸리티 v2  (API 키 불필요)
 
Claude Code가 AI 작업(추출·복원·파싱)을 수행하고
이 스크립트를 호출하여 Python 검증·SHA-256 잠금·저장을 처리한다.
 
사용법 (Claude Code가 호출):
  python passage_extractor_v2.py verify-extract  <추출결과.txt>
  python passage_extractor_v2.py lock-raw        <추출결과.txt> --state state.json --q-name Q20 --type QUESTION_FORM --source 빈칸추론
  python passage_extractor_v2.py verify-restore  <복원결과.txt> --state state.json
  python passage_extractor_v2.py lock-restored   <복원결과.txt> --state state.json
  python passage_extractor_v2.py verify-parse    <파싱결과.txt> --state state.json
  python passage_extractor_v2.py save            --state state.json
"""
 
import argparse
import difflib
import hashlib
import json
import re
import shutil
import sys
from difflib import SequenceMatcher
from pathlib import Path
 
OUTPUT_DIR = Path(r"C:\Users\jinta\OneDrive\바탕 화면\더퍼스트\000. the_first_project_revision\02. 본문_ex")
EXTRACT_MIN_SCORE = 98
 
 
# ══════════════════════════════════════════════
# Python 검증 유틸
# ══════════════════════════════════════════════
 
def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
 
 
def _normalize(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text).strip()
 
 
def verify_passage(canonical: str, target: str) -> tuple[bool, list[str], float]:
    c = _normalize(canonical)
    t = _normalize(target)
    if c == t:
        return True, [], 1.0
    ratio = SequenceMatcher(None, c, t).ratio()
    if ratio >= 0.999:
        return True, [], ratio
    diffs = list(difflib.unified_diff(
        canonical.splitlines(keepends=True),
        target.splitlines(keepends=True),
        fromfile="canonical", tofile="target", n=2,
    ))
    errors = [f"유사도 {ratio:.4f} (기준 0.999 미달)"] + [l.rstrip("\n") for l in diffs[:15]]
    return False, errors, ratio
 
 
def check_question_artifacts(text: str) -> list[str]:
    issues = []
    if re.search(r"[①②③④⑤]", text):
        issues.append("선지 번호 잔재 (①②③④⑤)")
    if re.search(r"_{4,}", text):
        issues.append("빈칸 마커 잔재 (_____)")
    if re.search(r"\(\s{3,}\)", text):
        issues.append("빈칸 마커 잔재 (   )")
    if re.search(r"\(A\).*?\(B\).*?\(C\)", text, re.DOTALL):
        issues.append("순서 배열 단락 태그 잔재 (A)(B)(C)")
    if re.search(r"다음 글의|글의 흐름과|관계없는 문장|빈칸에 들어갈", text):
        issues.append("문제 지시문 잔재")
    return issues
 
 
def verify_sentence_count(canonical: str, passage: str) -> tuple[bool, str]:
    def count_sent(t: str) -> int:
        t = re.sub(r"\b(Mr|Mrs|Ms|Dr|Prof|St|vs|etc|e\.g|i\.e|U\.S|U\.K)\.",
                   lambda m: m.group().replace(".", "★"), t)
        t = re.sub(r"\d+\.\d+", "", t)
        return len(re.findall(r"[.!?](?:\s|$)", t))
    cc, pc = count_sent(canonical), count_sent(passage)
    if cc != pc:
        return False, f"문장 수 불일치: canonical={cc}, passage={pc}"
    return True, f"문장 수 일치: {cc}"
 
 
def load_state(state_path: str) -> dict:
    return json.loads(Path(state_path).read_text(encoding="utf-8"))
 
 
def save_state(state: dict, state_path: str):
    Path(state_path).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
 
 
def ok(msg: str = ""):
    print(f"PASS{' ' + msg if msg else ''}")
 
 
def fail(msg: str):
    print(f"FAIL {msg}")
    sys.exit(1)
 
 
# ══════════════════════════════════════════════
# 커맨드: verify-extract
# STEP 1B — 추출 텍스트 구조 검증
# ══════════════════════════════════════════════
def cmd_verify_extract(args):
    text = Path(args.file).read_text(encoding="utf-8").strip()
 
    if not text:
        fail("추출된 텍스트 없음")
 
    if len(text) < 100:
        fail(f"텍스트 너무 짧음: {len(text)}자 (최소 100자)")
 
    unclear_count = len(re.findall(r"\[UNCLEAR[^\]]*\]", text))
    score = 100 - (unclear_count * 5)
 
    if score < EXTRACT_MIN_SCORE:
        fail(f"점수 미달: {score}/{EXTRACT_MIN_SCORE} (UNCLEAR {unclear_count}개)")
 
    ok(f"score={score} unclear={unclear_count} len={len(text)}")
 
 
# ══════════════════════════════════════════════
# 커맨드: lock-raw
# STEP 1B PASS → raw_text SHA-256 잠금 + 상태 초기화
# ══════════════════════════════════════════════
def cmd_lock_raw(args):
    text = Path(args.file).read_text(encoding="utf-8").strip()
    state = {
        "q_name":               args.q_name,
        "input_type":           args.type,
        "source_question_types": [s.strip() for s in args.source.split(",") if s.strip()],
        "raw_text":             text,
        "raw_text_hash":        sha256(text),
        "restored_text":        "",
        "restored_text_hash":   "",
    }
    save_state(state, args.state)
    ok(f"hash={state['raw_text_hash'][:16]}...")
 
 
# ══════════════════════════════════════════════
# 커맨드: verify-restore
# STEP 2B — 복원 텍스트 Python 선검증
# ══════════════════════════════════════════════
def cmd_verify_restore(args):
    restored = Path(args.file).read_text(encoding="utf-8").strip()
    state    = load_state(args.state)
 
    # PURE_PASSAGE: raw_text와 완전 일치 검증
    if state["input_type"] == "PURE_PASSAGE":
        is_ok, errors, ratio = verify_passage(state["raw_text"], restored)
        if not is_ok:
            fail(f"원문 불일치 유사도={ratio:.4f} | {errors[0]}")
        ok(f"PURE ratio={ratio:.4f}")
        return
 
    # QUESTION_FORM: 구조 잔재 탐지
    artifacts = check_question_artifacts(restored)
    if artifacts:
        fail("구조 잔재: " + " | ".join(artifacts))
 
    ok("구조 선검증 PASS → Claude Code가 AI 심층검증 수행")
 
 
# ══════════════════════════════════════════════
# 커맨드: lock-restored
# STEP 2B PASS → restored_text SHA-256 잠금
# ══════════════════════════════════════════════
def cmd_lock_restored(args):
    text  = Path(args.file).read_text(encoding="utf-8").strip()
    state = load_state(args.state)
    state["restored_text"]      = text
    state["restored_text_hash"] = sha256(text)
    save_state(state, args.state)
    ok(f"hash={state['restored_text_hash'][:16]}...")
 
 
# ══════════════════════════════════════════════
# 커맨드: verify-parse
# STEP 4 — Python difflib 파싱 검증 (AI 미사용)
# ══════════════════════════════════════════════
def cmd_verify_parse(args):
    parse_output = Path(args.file).read_text(encoding="utf-8")
    state        = load_state(args.state)
    canonical    = (state["restored_text"] or state["raw_text"]).strip()
 
    passages = re.findall(r"<passage[^>]*>(.*?)</passage>", parse_output, re.DOTALL)
    if not passages:
        fail("<passage> 태그 없음")
 
    errors = []
    for i, raw_p in enumerate(passages):
        passage = raw_p.strip()
        is_ok, errs, ratio = verify_passage(canonical, passage)
        if not is_ok:
            errors.extend([f"[passage {i+1}] 유사도={ratio:.4f}"] + errs[:3])
        sent_ok, sent_msg = verify_sentence_count(canonical, passage)
        if not sent_ok:
            errors.append(f"[passage {i+1}] {sent_msg}")
 
    if errors:
        fail(" | ".join(errors[:3]))
 
    ok(f"passage {len(passages)}개 원문 100% 일치")
 
 
# ══════════════════════════════════════════════
# 커맨드: save
# 최종 결과 저장
# ══════════════════════════════════════════════
def cmd_save(args):
    state      = load_state(args.state)
    output_dir = Path(args.output) if args.output else OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    q_name    = state["q_name"]
    canonical = (state["restored_text"] or state["raw_text"]).strip()

    # q_name에서 회차 부분 추출 (예: 절대유형_2024_16회_Q20 → 절대유형_2024_16회)
    folder_name = re.sub(r"_Q\d+$", "", q_name)
    out_path    = output_dir / f"{folder_name}.txt"

    # 회차 파일이 없으면 헤더 생성
    if not out_path.exists():
        out_path.write_text(
            f"{'═'*55}\n  {folder_name}\n{'═'*55}\n",
            encoding="utf-8",
        )

    # 문제 블록 추가 (append)
    block = (
        f"\n{'─'*55}\n"
        f"# {q_name}\n"
        f"# HASH_RAW: {state['raw_text_hash']}\n"
        f"# HASH_RESTORED: {state['restored_text_hash']}\n"
        f"# TYPE: {state['input_type']}\n"
        f"# SOURCE: {','.join(state['source_question_types'])}\n"
        f"{'─'*55}\n\n"
        f"{canonical}\n"
    )
    with open(out_path, "a", encoding="utf-8") as f:
        f.write(block)

    ok(f"저장 완료: {out_path.name} ({q_name} 추가)")

    if args.tmp_dir:
        tmp = Path(args.tmp_dir)
        if tmp.exists():
            shutil.rmtree(tmp)
            print(f"임시 폴더 삭제: {tmp.name}")
 
 
# ──────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="지문 검증·해시·저장 유틸리티")
    sub    = parser.add_subparsers(dest="command", required=True)
 
    # verify-extract
    p = sub.add_parser("verify-extract")
    p.add_argument("file", help="추출된 텍스트 파일")
    p.set_defaults(func=cmd_verify_extract)
 
    # lock-raw
    p = sub.add_parser("lock-raw")
    p.add_argument("file",    help="추출된 텍스트 파일")
    p.add_argument("--state", required=True, help="상태 JSON 파일 경로")
    p.add_argument("--q-name",required=True, help="문항명 (예: Q20)")
    p.add_argument("--type",  required=True, choices=["PURE_PASSAGE", "QUESTION_FORM"])
    p.add_argument("--source",default="",   help="원본 문제 유형 (쉼표 구분)")
    p.set_defaults(func=cmd_lock_raw)
 
    # verify-restore
    p = sub.add_parser("verify-restore")
    p.add_argument("file",    help="복원된 텍스트 파일")
    p.add_argument("--state", required=True, help="상태 JSON 파일")
    p.set_defaults(func=cmd_verify_restore)
 
    # lock-restored
    p = sub.add_parser("lock-restored")
    p.add_argument("file",    help="복원된 텍스트 파일")
    p.add_argument("--state", required=True, help="상태 JSON 파일")
    p.set_defaults(func=cmd_lock_restored)
 
    # verify-parse
    p = sub.add_parser("verify-parse")
    p.add_argument("file",    help="파싱 결과 파일")
    p.add_argument("--state", required=True, help="상태 JSON 파일")
    p.set_defaults(func=cmd_verify_parse)
 
    # save
    p = sub.add_parser("save")
    p.add_argument("--state",   required=True, help="상태 JSON 파일")
    p.add_argument("--output",  default=None,  help="출력 폴더 (기본: 02. 본문_ex)")
    p.add_argument("--tmp-dir", default=None,  help="저장 완료 후 삭제할 임시 폴더 경로")
    p.set_defaults(func=cmd_save)
 
    args = parser.parse_args()
    args.func(args)
 
 
if __name__ == "__main__":
    main()