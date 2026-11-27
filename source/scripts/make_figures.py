"""Sinh biểu đồ cho báo cáo: EDA corpus, kết quả so sánh mô hình, sơ đồ kiến trúc.

Usage:
    python scripts/make_figures.py
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from eval_common import REPORTS_DIR, load_testset, logger, setup_logging  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

from app.config import get_settings, load_params  # noqa: E402
from app.rag.chunking import split_documents  # noqa: E402
from app.rag.loaders import load_directory  # noqa: E402

FIG_DIR = REPORTS_DIR / "figures"
BRAND = "#b3121a"
PALETTE = ["#b3121a", "#2f6db5", "#3c9d5d", "#e0a526", "#7a4fa3", "#6b7280"]
DPI = 200
# Stopword tiếng Việt phổ biến trong văn bản hành chính (bỏ khi đếm từ khóa)
STOPWORDS = set(
    """và của các có được cho trong là theo với không đã những này để một khi tại từ về
    do người phải đến như hoặc trên thì bị đó các cũng nếu sẽ hay vào ra nào mỗi nhưng sau
    trước cùng đối số điều khoản chương học viện quy định ngày năm tháng thể hiện bao gồm
    việc mục the ở lại""".split()
)
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def save(fig, name: str) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG_DIR / f"{name}.png", dpi=DPI)
    plt.close(fig)
    logger.info("Đã vẽ %s", name)


def short_name(source: str) -> str:
    return source.replace(".pdf", "").replace("quy_dinh_", "qđ_").replace("quy_che_", "qc_")


# ---------------- EDA ----------------
def figures_eda() -> dict:
    settings = get_settings()
    rag = load_params()["rag"]
    pages = load_directory(settings.raw_dir, settings.processed_dir)
    chunks = split_documents(pages, rag["chunk_size"], rag["chunk_overlap"])
    page_frame = pd.DataFrame(
        [
            {
                "source": short_name(p.metadata["source"]),
                "chars": len(p.page_content),
                "words": len(p.page_content.split()),
            }
            for p in pages
        ]
    )
    chunk_frame = pd.DataFrame(
        [
            {
                "source": short_name(c.metadata["source"]),
                "chars": len(c.page_content),
                "has_article": bool(c.metadata.get("article")),
            }
            for c in chunks
        ]
    )
    per_doc = page_frame.groupby("source").agg(pages=("chars", "size"), words=("words", "sum"))
    per_doc["chunks"] = chunk_frame.groupby("source").size()
    per_doc = per_doc.sort_values("words")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    axes[0].barh(per_doc.index, per_doc["pages"], color=PALETTE[1])
    axes[0].set_title("Số trang theo văn bản")
    axes[1].barh(per_doc.index, per_doc["words"], color=BRAND)
    axes[1].set_title("Số từ theo văn bản")
    axes[1].set_yticklabels([])
    save(fig, "eda_documents")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    axes[0].hist(page_frame["chars"], bins=30, color=PALETTE[1], edgecolor="white")
    axes[0].set_title("Phân bố độ dài trang (ký tự) sau OCR")
    axes[0].set_xlabel("Số ký tự")
    axes[1].hist(chunk_frame["chars"], bins=30, color=BRAND, edgecolor="white")
    axes[1].axvline(rag["chunk_size"], color="black", linestyle="--", linewidth=1)
    axes[1].set_title(f"Phân bố độ dài chunk (chunk_size={rag['chunk_size']})")
    axes[1].set_xlabel("Số ký tự")
    save(fig, "eda_lengths")

    words = Counter()
    for page in pages:
        tokens = re.findall(r"[a-zà-ỹđ]+", page.page_content.lower())
        bigrams = [
            f"{a} {b}"
            for a, b in zip(tokens, tokens[1:], strict=False)
            if a not in STOPWORDS and b not in STOPWORDS and len(a) > 1 and len(b) > 1
        ]
        words.update(bigrams)
    top = words.most_common(20)[::-1]
    fig, ax = plt.subplots(figsize=(8, 6))
    ax.barh([w for w, _ in top], [c for _, c in top], color=PALETTE[2])
    ax.set_title("20 cụm từ (bigram) xuất hiện nhiều nhất")
    save(fig, "eda_keywords")

    testset = load_testset()
    type_counts = Counter(row["type"] for row in testset)
    source_counts = Counter(short_name(row["source"]) for row in testset if row["source"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={"width_ratios": [1, 2.2]})
    axes[0].pie(
        type_counts.values(),
        labels=[f"{k} ({v})" for k, v in type_counts.items()],
        colors=[BRAND, PALETTE[5]],
        startangle=90,
        wedgeprops={"width": 0.45},
    )
    axes[0].set_title("Loại câu hỏi trong testset")
    items = sorted(source_counts.items(), key=lambda item: item[1])
    axes[1].barh([k for k, _ in items], [v for _, v in items], color=PALETTE[1])
    axes[1].set_title("Số câu hỏi theo văn bản nguồn")
    save(fig, "eda_testset")

    stats = {
        "documents": int(per_doc.shape[0]),
        "pages": int(page_frame.shape[0]),
        "words": int(page_frame["words"].sum()),
        "chunks": int(chunk_frame.shape[0]),
        "chunk_chars_mean": float(chunk_frame["chars"].mean()),
        "chunk_with_article_ratio": float(chunk_frame["has_article"].mean()),
        "testset": dict(type_counts),
        "per_document": per_doc.reset_index().to_dict(orient="records"),
    }
    (REPORTS_DIR / "eda_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return stats


# ---------------- Kết quả so sánh ----------------
def figures_comparison() -> None:
    embedding_csv = REPORTS_DIR / "embedding_comparison.csv"
    if embedding_csv.exists():
        frame = pd.read_csv(embedding_csv)
        metrics = ["hit@1", "hit@3", "hit@5", "mrr", "ndcg@5"]
        fig, ax = plt.subplots(figsize=(10, 4.5))
        width = 0.8 / len(frame)
        for index, (_, row) in enumerate(frame.iterrows()):
            positions = [m + index * width for m in range(len(metrics))]
            ax.bar(
                positions,
                [row[m] for m in metrics],
                width,
                label=row["embedding"],
                color=PALETTE[index % len(PALETTE)],
            )
        ax.set_xticks([m + width * (len(frame) - 1) / 2 for m in range(len(metrics))], metrics)
        ax.set_ylim(0, 1)
        ax.set_title("So sánh Embedding - chất lượng truy xuất")
        ax.legend(ncol=len(frame), loc="upper center", bbox_to_anchor=(0.5, -0.1), frameon=False)
        save(fig, "cmp_embeddings")

    llm_csv = REPORTS_DIR / "llm_comparison.csv"
    if llm_csv.exists():
        frame = pd.read_csv(llm_csv)
        metrics = [
            "faithfulness",
            "answer_relevancy",
            "context_precision",
            "context_recall",
            "refusal_accuracy",
        ]
        fig, ax = plt.subplots(figsize=(11, 4.6))
        width = 0.8 / len(frame)
        for index, (_, row) in enumerate(frame.iterrows()):
            positions = [m + index * width for m in range(len(metrics))]
            ax.bar(
                positions,
                [row[m] for m in metrics],
                width,
                label=row["llm"],
                color=PALETTE[index % len(PALETTE)],
            )
        ax.set_xticks([m + width * (len(frame) - 1) / 2 for m in range(len(metrics))], metrics)
        ax.set_ylim(0, 1.05)
        ax.set_title("So sánh LLM - chỉ số Ragas")
        ax.legend(ncol=len(frame), loc="upper center", bbox_to_anchor=(0.5, -0.1), frameon=False)
        save(fig, "cmp_llms_ragas")

        fig, ax = plt.subplots(figsize=(8, 4))
        ax.bar(frame["llm"], frame["latency_p50_ms"] / 1000, color=PALETTE[1], label="p50")
        ax.bar(
            frame["llm"],
            (frame["latency_p95_ms"] - frame["latency_p50_ms"]) / 1000,
            bottom=frame["latency_p50_ms"] / 1000,
            color=PALETTE[3],
            label="p95",
        )
        ax.set_ylabel("Giây")
        ax.set_title("Thời gian trả lời end-to-end")
        ax.legend(frameon=False)
        save(fig, "cmp_llms_latency")


# ---------------- Sơ đồ ----------------
def _box(ax, x, y, w, h, text, color="#ffffff", edge="#1d2330", size=9, bold=False):
    ax.add_patch(
        FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.02,rounding_size=0.08",
            facecolor=color,
            edgecolor=edge,
            linewidth=1.2,
        )
    )
    ax.text(
        x + w / 2,
        y + h / 2,
        text,
        ha="center",
        va="center",
        fontsize=size,
        fontweight="bold" if bold else "normal",
        wrap=True,
    )


def _arrow(ax, start, end, text="", style="-|>", color="#1d2330"):
    ax.add_patch(
        FancyArrowPatch(start, end, arrowstyle=style, mutation_scale=12, color=color, linewidth=1.2)
    )
    if text:
        ax.text(
            (start[0] + end[0]) / 2,
            (start[1] + end[1]) / 2 + 0.12,
            text,
            ha="center",
            fontsize=8,
            color="#444",
        )


def figure_architecture() -> None:
    fig, ax = plt.subplots(figsize=(12, 6.5))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 7)
    ax.axis("off")
    _box(ax, 0.2, 5.6, 1.8, 0.8, "Người dùng\n(Trình duyệt)", "#fdecec")
    _box(
        ax,
        2.8,
        5.4,
        2.6,
        1.2,
        "Cloudflare Pages\nWeb tĩnh + Pages Function\n/api/* proxy",
        "#e8f0fb",
    )
    _box(ax, 6.2, 5.6, 2.0, 0.8, "Nginx\nreverse proxy", "#f3f4f6")
    _arrow(ax, (2.0, 6.0), (2.8, 6.0), "HTTPS")
    _arrow(ax, (5.4, 6.0), (6.2, 6.0), "X-Origin-Auth")
    ax.add_patch(
        FancyBboxPatch(
            (0.2, 0.3),
            11.5,
            4.6,
            boxstyle="round,pad=0.02",
            facecolor="#fafafa",
            edgecolor="#9aa3b5",
            linestyle="--",
        )
    )
    ax.text(0.4, 4.6, "Docker Compose (máy chủ ứng dụng)", fontsize=9, color="#555")
    _box(
        ax,
        6.0,
        3.0,
        2.4,
        1.3,
        "API FastAPI\nLangChain RAG\n(chat, upload, feedback)",
        "#fdecec",
        bold=True,
    )
    _arrow(ax, (7.2, 5.6), (7.2, 4.3))
    _box(ax, 3.0, 3.0, 2.2, 1.3, "ChromaDB\nvector store\n(cosine, HNSW)", "#e9f6ee")
    _arrow(ax, (6.0, 3.65), (5.2, 3.65), "top-k")
    _box(
        ax,
        9.2,
        3.0,
        2.3,
        1.3,
        "Ollama (GPU)\nbge-m3, qwen3, llama3.1,\nmistral, qwen2.5vl",
        "#fff6e0",
    )
    _arrow(ax, (8.4, 3.65), (9.2, 3.65), "embed/LLM")
    _box(ax, 9.2, 1.0, 2.3, 1.2, "API ngoài\nOpenAI (ada-002, judge)\nGemini", "#f3f4f6")
    _arrow(ax, (8.0, 3.0), (9.6, 2.2))
    _box(ax, 0.5, 1.0, 2.0, 1.2, "Prometheus\n(metrics, alert)", "#e8f0fb")
    _box(ax, 3.0, 1.0, 2.0, 1.2, "Grafana\ndashboard", "#e8f0fb")
    _box(ax, 5.6, 1.0, 2.6, 1.2, "MLflow\ntracking + prompt registry", "#efe8f7")
    _arrow(ax, (6.5, 3.0), (1.6, 2.2), "/metrics", style="<|-")
    _arrow(ax, (2.5, 1.6), (3.0, 1.6))
    _box(ax, 0.5, 3.0, 2.0, 1.3, "Corpus PDF/DOCX/TXT\n+ cache OCR", "#ffffff")
    _arrow(ax, (2.5, 3.65), (3.0, 3.65), "ingest")
    ax.set_title("Kiến trúc tổng thể hệ thống DocQA", fontsize=12, fontweight="bold")
    save(fig, "architecture")


def figure_rag_pipeline() -> None:
    fig, ax = plt.subplots(figsize=(12, 3.8))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 4)
    ax.axis("off")
    offline = [
        "Tài liệu\nPDF/DOCX/TXT",
        "OCR (VLM)\nnếu bản scan",
        "Làm sạch\nUnicode NFC",
        "Chunking\ntheo Điều",
        "Embedding\nBGE-M3",
        "ChromaDB",
    ]
    online = [
        "Câu hỏi",
        "Embedding\ncâu hỏi",
        "Truy xuất\ntop-k",
        "Prompt v2\n(registry)",
        "LLM\nQwen3",
        "Trả lời +\ntrích dẫn [n]",
    ]
    for row, (labels, y, color, title) in enumerate(
        [(offline, 2.4, "#e8f0fb", "Offline: Ingest"), (online, 0.5, "#fdecec", "Online: Hỏi đáp")]
    ):
        ax.text(0.05, y + 1.05, title, fontsize=9, fontweight="bold")
        for index, label in enumerate(labels):
            x = 0.1 + index * 2.0
            _box(ax, x, y, 1.7, 0.9, label, color, size=8.5)
            if index:
                _arrow(ax, (x - 0.3, y + 0.45), (x, y + 0.45))
        del row
    _arrow(ax, (10.95, 2.4), (4.95, 1.4), style="-|>", color=BRAND)
    ax.set_title("Đường ống RAG của DocQA", fontsize=12, fontweight="bold")
    save(fig, "rag_pipeline")


def figure_llmops() -> None:
    fig, ax = plt.subplots(figsize=(12, 3.2))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 3)
    ax.axis("off")
    steps = [
        "Commit /\nPull Request",
        "CI: ruff +\npytest",
        "Ragas eval +\nquality gate",
        "Build image\n(GHCR)",
        "Deploy Pages\n+ API (CD)",
        "Monitoring\nPrometheus/Grafana",
        "Feedback &\ncải tiến prompt",
    ]
    for index, label in enumerate(steps):
        x = 0.1 + index * 1.7
        _box(ax, x, 1.0, 1.45, 1.0, label, "#fdecec" if index in (2, 6) else "#e8f0fb", size=8.5)
        if index:
            _arrow(ax, (x - 0.25, 1.5), (x, 1.5))
    _arrow(ax, (10.95, 1.0), (0.8, 1.0), style="-|>", color=BRAND)
    ax.text(
        6,
        0.55,
        "vòng lặp LLMOps: dữ liệu phản hồi -> testset/prompt mới -> đánh giá lại",
        ha="center",
        fontsize=8.5,
        color=BRAND,
    )
    ax.set_title("Quy trình LLMOps / CI-CD", fontsize=12, fontweight="bold")
    save(fig, "llmops_flow")


def main() -> None:
    setup_logging()
    stats = figures_eda()
    logger.info("EDA: %s", {k: v for k, v in stats.items() if k != "per_document"})
    figures_comparison()
    figure_architecture()
    figure_rag_pipeline()
    figure_llmops()
    logger.info("Hình lưu tại %s", Path(FIG_DIR))


if __name__ == "__main__":
    main()
