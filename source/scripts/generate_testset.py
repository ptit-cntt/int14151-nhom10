"""Sinh bộ testset hỏi-đáp (ground truth) từ corpus để đánh giá RAG.

Mỗi mẫu được sinh từ đúng 1 chunk (reference context) bằng LLM sinh dữ liệu
(không thuộc nhóm LLM được so sánh, tránh thiên vị). Sau khi sinh, nhóm rà soát
thủ công và chỉnh sửa/loại bỏ câu hỏi kém trong data/eval/qa_testset.jsonl.

Usage:
    python scripts/generate_testset.py --size 80 --generator gpt-judge
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict

from eval_common import ROOT, logger, setup_logging, write_jsonl

from app.config import get_settings, load_params
from app.rag.chunking import split_documents
from app.rag.loaders import load_directory
from app.rag.models import get_chat_model

MIN_CHUNK_CHARS = 400
RANDOM_SEED = 42
GENERATION_PROMPT = """Bạn là chuyên gia xây dựng bộ đề kiểm thử cho hệ thống hỏi đáp quy chế
của Học viện Công nghệ Bưu chính Viễn thông (PTIT).

Đoạn văn bản (trích từ tài liệu "{source}", {article}):
\"\"\"
{context}
\"\"\"

Hãy viết 1 câu hỏi mà sinh viên/cán bộ có thể hỏi thực tế, với các yêu cầu:
- Câu trả lời nằm HOÀN TOÀN trong đoạn văn trên (có con số, điều kiện, thời hạn cụ thể càng tốt).
- Câu hỏi tự đủ nghĩa, KHÔNG dùng các cụm "đoạn văn", "văn bản trên", "điều này".
- Nêu ngữ cảnh loại văn bản nếu cần phân biệt (vd: "theo quy định đào tạo từ xa").
- Câu trả lời chuẩn ngắn gọn 1-3 câu, chính xác theo đoạn văn.
Nếu đoạn văn chỉ là thủ tục hành chính, danh sách nơi nhận, chữ ký... không có quy định thực
chất, trả về {{"skip": true}}.

Chỉ trả về JSON: {{"question": "...", "answer": "..."}}"""

# Câu hỏi ngoài phạm vi: kiểm tra khả năng từ chối (không dùng cho retrieval metrics)
OUT_OF_SCOPE_QUESTIONS = [
    "Giá vé xe buýt từ Hà Đông đến Cầu Giấy là bao nhiêu?",
    "Thời tiết Hà Nội tuần tới thế nào?",
    "Học viện có bao nhiêu sân bóng đá?",
    "Cách nấu phở bò ngon?",
    "Lương khởi điểm của kỹ sư phần mềm năm 2026 là bao nhiêu?",
    "Ai là huấn luyện viên đội tuyển bóng đá Việt Nam?",
]
REFUSAL_ANSWER = "Tôi không tìm thấy thông tin này trong tài liệu hiện có."
_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def parse_json(text: str) -> dict:
    match = _JSON_OBJECT.search(text)
    if not match:
        raise ValueError(f"Không tìm thấy JSON: {text[:200]}")
    return json.loads(match.group(0))


def sample_chunks(size: int):
    settings = get_settings()
    rag = load_params()["rag"]
    documents = load_directory(settings.raw_dir, settings.processed_dir)
    chunks = split_documents(documents, rag["chunk_size"], rag["chunk_overlap"])
    by_source = defaultdict(list)
    for chunk in chunks:
        if len(chunk.page_content) >= MIN_CHUNK_CHARS:
            by_source[chunk.metadata["source"]].append(chunk)
    rng = random.Random(RANDOM_SEED)
    total = sum(len(items) for items in by_source.values())
    selected = []
    for _source, items in sorted(by_source.items()):
        # Phân bổ theo tỉ lệ số chunk, tối thiểu 2 câu/tài liệu để phủ đủ corpus
        quota = max(2, round(size * len(items) / total))
        selected.extend(rng.sample(items, min(quota, len(items))))
    rng.shuffle(selected)
    return selected


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=80)
    parser.add_argument("--generator", default="gpt-judge")
    args = parser.parse_args()
    setup_logging()
    llm = get_chat_model(args.generator, temperature=0.3)
    rows = []
    # Sinh dư 30% vì một phần chunk bị skip
    for chunk in sample_chunks(int(args.size * 1.3)):
        if len(rows) >= args.size:
            break
        meta = chunk.metadata
        prompt = GENERATION_PROMPT.format(
            source=meta["source"],
            article=meta.get("article") or f"trang {meta['page']}",
            context=chunk.page_content,
        )
        try:
            data = parse_json(str(llm.invoke(prompt).content))
        except Exception:  # noqa: BLE001 - bỏ qua mẫu lỗi, log để rà soát
            logger.warning("Sinh lỗi cho %s", meta["chunk_id"], exc_info=True)
            continue
        if data.get("skip") or not data.get("question"):
            continue
        rows.append(
            {
                "id": f"q{len(rows) + 1:03d}",
                "type": "in_scope",
                "question": data["question"].strip(),
                "reference": data["answer"].strip(),
                "reference_context": chunk.page_content,
                "reference_chunk_id": meta["chunk_id"],
                "source": meta["source"],
                "page": meta["page"],
                "article": meta.get("article", ""),
            }
        )
        logger.info("%d/%d %s", len(rows), args.size, rows[-1]["question"][:80])
    for index, question in enumerate(OUT_OF_SCOPE_QUESTIONS, start=1):
        rows.append(
            {
                "id": f"oos{index:02d}",
                "type": "out_of_scope",
                "question": question,
                "reference": REFUSAL_ANSWER,
                "reference_context": "",
                "reference_chunk_id": "",
                "source": "",
                "page": None,
                "article": "",
            }
        )
    output = ROOT / load_params()["evaluation"]["testset"]
    write_jsonl(output, rows)
    logger.info("Đã ghi %d mẫu vào %s", len(rows), output)


if __name__ == "__main__":
    main()
