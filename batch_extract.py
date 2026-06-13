"""
배치 자동화 파이프라인
01. passage_extractor/ 안의 시험 폴더를 자동 감지하여 처리:
  - STEP 1A: 텍스트 추출 (ocr_extract.md 기반)
  - STEP 1B: 검증 (verify_extract.md 기반)
  - PASS 시 SHA-256 잠금 후 02. 본문_ex/ 저장
  - FAIL 시 최대 3회 재시도, 초과 시 수동 검토 플래그

사용법:
  python batch_extract.py                         # 전체 자동 감지
  python batch_extract.py --dir 절대유형_2024      # 특정 시험 폴더만
  python batch_extract.py --round 16회             # 모든 시험 폴더에서 해당 회차만
  python batch_extract.py --dir 절대유형_2024 --round 16회
"""

import hashlib
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# ─── 경로 설정 ───────────────────────────────────────────────────────────────
BASE_DIR   = Path(r"C:\Users\jinta\OneDrive\바탕 화면\더퍼스트\000. the_first_project_revision")
WORK_DIR   = BASE_DIR / "01. passage_extractor"
OUTPUT_DIR = Path(r"C:\Users\jinta\OneDrive\바탕 화면\더퍼스트\000. the_first_project_revision\02. 본문_ex")
SKILLS_DIR = BASE_DIR / "01. passage_extractor" / "skills"

# 시험 폴더로 인정하지 않을 폴더명 (skills, tmp_* 등)
_EXCLUDE_DIRS = {"skills"}


def find_exam_dirs(work_dir: Path, target: str = None) -> list[Path]:
    """
    work_dir 안에서 회차 서브폴더(PNG 포함)를 가진 시험 폴더를 자동 감지.
    target 지정 시 해당 이름의 폴더만 반환.
    """
    candidates = []
    for d in sorted(work_dir.iterdir()):
        if not d.is_dir():
            continue
        if d.name in _EXCLUDE_DIRS or d.name.startswith("tmp_"):
            continue
        if target and d.name != target:
            continue
        # 내부에 PNG가 있는 서브폴더(회차)가 하나라도 있으면 시험 폴더로 인정
        has_rounds = any(
            sub.is_dir() and list(sub.glob("*.png"))
            for sub in d.iterdir()
        )
        if has_rounds:
            candidates.append(d)
    return candidates

# ─── 설정 ────────────────────────────────────────────────────────────────────
MAX_RETRIES = 3
MAX_WORKERS = 5   # 동시 처리 수 (폴더 내 이미지 병렬)

_print_lock = threading.Lock()

def _log(*args, **kwargs):
    with _print_lock:
        print(*args, **kwargs, flush=True)


def load_skills() -> tuple[str, str]:
    ocr_path = SKILLS_DIR / "ocr_extract.md"
    verify_path = SKILLS_DIR / "verify_extract.md"
    ocr_skill = ocr_path.read_text(encoding="utf-8")
    verify_skill = verify_path.read_text(encoding="utf-8")
    return ocr_skill, verify_skill


def sha256_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_xml_tag(text: str, tag: str) -> str:
    pattern = rf"<{tag}>(.*?)</{tag}>"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else ""


def _call_claude_cli(system_prompt: str, user_prompt: str) -> str:
    """Claude Code CLI 호출 — API 키 불필요, 계정 인증 재사용"""
    cmd = [
        "claude", "-p", user_prompt,
        "--system-prompt", system_prompt,
        "--allowedTools", "Read",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError(f"Claude CLI 오류 (exit {result.returncode}): {result.stderr[:300]}")
    return result.stdout.strip()


def step1a_extract(image_path: Path, ocr_skill: str) -> dict:
    user_prompt = (
        f"다음 파일을 Read 도구로 읽은 후 텍스트를 추출하고 지정된 XML 형식으로만 출력하시오: {image_path}"
    )
    response_text = _call_claude_cli(ocr_skill, user_prompt)
    return {
        "raw_response": response_text,
        "extracted_text": extract_xml_tag(response_text, "extracted_text"),
        "input_type": extract_xml_tag(response_text, "input_type"),
        "source_question_types": extract_xml_tag(response_text, "source_question_types"),
        "unclear_count": extract_xml_tag(response_text, "unclear_count"),
        "unclear_list": extract_xml_tag(response_text, "unclear_list"),
    }


def step1b_verify(image_path: Path, extract_result: dict, verify_skill: str) -> dict:
    verify_prompt = (
        f"다음 파일을 Read 도구로 읽은 후 아래 추출 결과를 문자 단위로 비교하여 검증하시오: {image_path}\n\n"
        f"추출 결과:\n"
        f"<extracted_text>\n{extract_result['extracted_text']}\n</extracted_text>\n"
        f"<input_type>{extract_result['input_type']}</input_type>\n"
        f"<unclear_count>{extract_result['unclear_count']}</unclear_count>\n\n"
        f"지정된 XML 형식으로만 검증 결과를 출력하시오."
    )
    response_text = _call_claude_cli(verify_skill, verify_prompt)
    return {
        "raw_response": response_text,
        "verdict": extract_xml_tag(response_text, "verdict"),
        "score": extract_xml_tag(response_text, "score"),
        "fail_items": extract_xml_tag(response_text, "fail_items"),
        "detail": extract_xml_tag(response_text, "detail"),
    }


def init_folder_file(output_path: Path, folder_name: str):
    """회차 파일 새로 생성 (헤더 작성)"""
    output_path.write_text(
        f"{'═'*55}\n"
        f"  {folder_name}\n"
        f"{'═'*55}\n",
        encoding="utf-8",
    )


def append_result(output_path: Path, problem_num: str, extract_result: dict, verify_result: dict):
    """회차 파일에 한 문제 결과를 추가 (append)"""
    raw_text = extract_result["extracted_text"]
    text_hash = sha256_hash(raw_text)

    block = (
        f"\n{'─'*55}\n"
        f"# 문제 {problem_num}번\n"
        f"# SHA-256: {text_hash}\n"
        f"# 입력타입: {extract_result['input_type']}\n"
        f"# 원본문제유형: {extract_result['source_question_types']}\n"
        f"# UNCLEAR 수: {extract_result['unclear_count']}\n"
        f"# 검증점수: {verify_result['score']}\n"
        f"{'─'*55}\n\n"
        f"{raw_text}\n"
    )
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(block)


def process_image(
    image_path: Path,
    ocr_skill: str,
    verify_skill: str,
) -> tuple[dict, dict] | None:
    """PASS 시 (extract_result, verify_result) 반환, 실패 시 None"""
    n = image_path.name
    _log(f"  [{n}] 시작")

    for attempt in range(1, MAX_RETRIES + 1):
        _log(f"  [{n}] 1A 추출 중... (시도 {attempt})")
        try:
            extract_result = step1a_extract(image_path, ocr_skill)
        except Exception as e:
            _log(f"  [{n}] 1A 오류: {e}")
            continue

        if not extract_result["extracted_text"]:
            _log(f"  [{n}] 1A extracted_text 없음 → FAIL")
            continue

        _log(f"  [{n}] 1B 검증 중...")
        try:
            verify_result = step1b_verify(image_path, extract_result, verify_skill)
        except Exception as e:
            _log(f"  [{n}] 1B 오류: {e}")
            continue

        verdict = verify_result["verdict"].strip().upper()
        score = verify_result["score"]
        _log(f"  [{n}] {verdict} (점수: {score})")

        if verdict == "PASS":
            return extract_result, verify_result

        if attempt < MAX_RETRIES:
            _log(f"  [{n}] 재시도...")

    _log(f"  [{n}] ✗ 3회 모두 FAIL")
    return None


def get_folder_sort_key(folder: Path) -> int:
    match = re.search(r"(\d+)", folder.name)
    return int(match.group(1)) if match else 0


def main():
    import argparse
    parser = argparse.ArgumentParser(description="영어 지문 배치 추출")
    parser.add_argument("--dir",   default=None, help="특정 시험 폴더만 처리 (예: 절대유형_2024)")
    parser.add_argument("--round", default=None, help="특정 회차만 처리 (예: 16회)")
    cli = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("스킬 파일 로딩...", end="", flush=True)
    ocr_skill, verify_skill = load_skills()
    print(" 완료\n")

    exam_dirs = find_exam_dirs(WORK_DIR, target=cli.dir)
    if not exam_dirs:
        target_msg = f"'{cli.dir}'" if cli.dir else WORK_DIR
        print(f"오류: 시험 폴더를 찾을 수 없습니다 → {target_msg}")
        return

    print(f"감지된 시험 폴더: {[d.name for d in exam_dirs]}\n")

    total = 0
    success = 0
    failed_list: list[str] = []

    for exam_dir in exam_dirs:
        exam_name = exam_dir.name

        # 회차 폴더 목록 (--round 필터 적용)
        round_dirs = sorted(
            [d for d in exam_dir.iterdir() if d.is_dir()],
            key=get_folder_sort_key,
        )
        if cli.round:
            round_dirs = [d for d in round_dirs if d.name == cli.round]
            if not round_dirs:
                print(f"\n[{exam_name}] '{cli.round}' 회차 없음 — 건너뜀")
                continue

        for round_dir in round_dirs:
            round_name = round_dir.name
            images = sorted(
                list(round_dir.glob("*.png")),
                key=lambda p: int(p.stem) if p.stem.isdigit() else 0,
            )

            if not images:
                print(f"\n[{exam_name}/{round_name}] PNG 없음 — 건너뜀")
                continue

            print(f"\n{'═'*55}")
            print(f"  {exam_name} / {round_name}  ({len(images)}개 이미지)")
            print(f"{'═'*55}")

            # 회차별 단일 파일 준비
            out_file = OUTPUT_DIR / f"{exam_name}_{round_name}.txt"
            init_folder_file(out_file, f"{exam_name} {round_name}")

            # 회차 내 이미지 병렬 처리
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                future_to_img = {
                    executor.submit(process_image, img, ocr_skill, verify_skill): img
                    for img in images
                }
                results: dict[str, tuple | None] = {}
                for future in as_completed(future_to_img):
                    img = future_to_img[future]
                    try:
                        results[img.stem] = future.result()
                    except Exception as e:
                        _log(f"  [{img.name}] 예외: {e}")
                        results[img.stem] = None

            # 문제 번호 순서대로 파일에 기록
            for img in images:
                total += 1
                problem_num = img.stem
                result = results.get(problem_num)
                if result:
                    append_result(out_file, problem_num, result[0], result[1])
                    print(f"  ✓ {out_file.name} ← {problem_num}번")
                    success += 1
                else:
                    failed_list.append(f"{exam_name}/{round_name}/{img.name}")

    # 최종 리포트
    print(f"\n{'═'*55}")
    print(f"  완료: {success}/{total} 성공")
    print(f"{'═'*55}")

    if failed_list:
        print(f"\n  수동 검토 필요 ({len(failed_list)}개):")
        for item in failed_list:
            print(f"    - {item}")

        # 실패 목록 저장
        fail_log = OUTPUT_DIR / "FAILED_LIST.txt"
        fail_log.write_text("\n".join(failed_list), encoding="utf-8")
        print(f"\n  실패 목록 저장: {fail_log}")
    else:
        print("\n  모든 이미지 처리 완료!")


if __name__ == "__main__":
    main()
