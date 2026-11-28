# DocQA - Trợ lý tự động trả lời câu hỏi dựa trên tài liệu nội bộ

Đồ án cuối khóa môn **Phát triển hệ thống thông minh (INT14151)** - Nhóm 10, Đề tài 6:
*RAG-based Document QA Assistant*.

DocQA là chatbot web trả lời câu hỏi về quy chế, quy định của Học viện Công nghệ Bưu chính
Viễn thông dựa trên kho tài liệu nội bộ (PDF/DOCX/TXT). Câu trả lời luôn kèm trích dẫn nguồn
(tên văn bản, trang, Điều). Hệ thống được phát triển theo quy trình **LLMOps/DevOps**: so sánh
mô hình có kiểm soát, đánh giá RAG tự động bằng **Ragas**, prompt registry có version,
container hóa, CI/CD và giám sát.

- Ứng dụng: https://docqa-nhom10.pages.dev
- Mã nguồn: https://github.com/ptit-cntt/int14151-nhom10
- Tài liệu (thư mục `BaoCao/`): Báo cáo cuối khóa (.docx/.pdf), Action Plan, WBS (.xlsx),
  slide trình bày `DocQA_Slides.pptx`/`.pdf`

| Thành viên | Mã SV | Vai trò |
|---|---|---|
| Cung Duy Thanh (Trưởng nhóm) | K24DTCN089 | Kiến trúc, LLMOps, quản lý dự án |
| Nguyễn Phú Sang | K24DTCN084 | Thu thập, tiền xử lý dữ liệu, EDA, testset |
| Ngô Gia Phú | K24DTCN093 | Embedding, LLM, đánh giá Ragas |
| Đàm Công Trung | K24DTCN094 | Web, Docker, CI/CD, triển khai |

## 1. Kiến trúc

```
Trình duyệt --HTTPS--> Cloudflare Pages (web tĩnh + Pages Function /api/*)
                              |  (header bí mật X-Origin-Auth)
                              v
                     Nginx reverse proxy ---> Docker Compose
                                               |- api        FastAPI + LangChain + ChromaDB
                                               |- mlflow     Tracking + Prompt Registry
                                               |- prometheus Thu thập metrics
                                               '- grafana    Dashboard LLMOps
                                     Ollama (GPU host): bge-m3, llama3.1, mistral, qwen3, qwen2.5vl
                                     API ngoài: OpenAI (ada-002, giám khảo Ragas), Gemini
```

Luồng RAG: tài liệu -> (OCR nếu là bản scan) -> làm sạch Unicode NFC -> chia chunk theo
Chương/Điều -> embedding -> ChromaDB -> truy xuất top-k -> prompt (từ registry) -> LLM ->
câu trả lời + trích dẫn [n].

## 2. Cấu trúc thư mục

```
README.md
BaoCao/                     Báo cáo (.docx/.pdf), Action Plan, WBS, Slide (.pptx/.pdf)
source/
  app/                      Mã nguồn API: rag/ (loaders, chunking, models, pipeline, prompts),
                            api/ (FastAPI, schemas, feedback), monitoring/ (Prometheus metrics)
  web/                      Giao diện chatbot (HTML/CSS/JS thuần)
  configs/params.yaml       Tham số RAG, danh sách mô hình, ngưỡng quality gate
  configs/prompts/          Prompt registry (YAML có version + alias production/staging)
  data/raw/                 Corpus gốc (PDF scan văn bản quy chế PTIT)
  data/processed/           Kết quả OCR theo trang
  data/eval/                Testset hỏi-đáp chuẩn cho đánh giá
  scripts/                  ocr, ingest, generate_testset, compare_embeddings, compare_llms,
                            run_ragas, register_prompts, make_figures
  tests/                    Unit test + API test (pytest)
  reports/                  Kết quả so sánh mô hình, Ragas, biểu đồ
  docker/, docker-compose.yml
  monitoring/               Prometheus, alert rules, Grafana dashboard
  deploy/                   Cloudflare Pages Function, Nginx template, deploy.sh
.github/workflows/          ci-cd.yml (lint, test, build image, deploy), rag-eval.yml (Ragas)
```

## 3. Sử dụng ứng dụng

1. Mở https://docqa-nhom10.pages.dev.
2. Nhập câu hỏi vào ô chat (Enter để gửi, Shift+Enter xuống dòng) hoặc chọn một câu hỏi gợi ý.
3. Câu trả lời hiển thị dần (streaming). Bên dưới là danh sách nguồn trích dẫn; bấm vào từng
   nguồn để xem đoạn văn bản gốc và độ liên quan.
4. Bấm "Hữu ích" / "Chưa đúng" để gửi phản hồi (dữ liệu cho vòng cải tiến).
5. Quản trị viên nạp thêm tài liệu ở mục "Quản trị tài liệu": nhập Admin token, chọn file
   PDF/DOCX/TXT/MD (tối đa 20 MB) rồi bấm "Tải lên và lập chỉ mục".

Nếu câu hỏi nằm ngoài phạm vi tài liệu, trợ lý trả lời "Tôi không tìm thấy thông tin này
trong tài liệu hiện có." thay vì tự suy đoán.

## 4. Chạy local

Yêu cầu: Docker Desktop, [Ollama](https://ollama.com) (khuyến nghị GPU >= 8 GB VRAM),
Python 3.12 + [uv](https://docs.astral.sh/uv/) (cho script đánh giá).

```bash
# 1. Model local
ollama pull bge-m3
ollama pull qwen3:8b            # LLM production
ollama pull qwen2.5vl:7b        # chỉ cần khi OCR tài liệu scan mới

# 2. Cấu hình
cd source
cp .env.example .env            # điền OPENAI_API_KEY, GOOGLE_API_KEY, ADMIN_TOKEN...

# 3. Chạy toàn bộ stack
docker compose up -d --build
```

| Dịch vụ | Địa chỉ |
|---|---|
| Web + API | http://localhost:8020 (API docs: /docs) |
| MLflow | http://localhost:5020 |
| Grafana | http://localhost:3020 (admin / GRAFANA_ADMIN_PASSWORD) |
| Prometheus | http://localhost:9096 |

Lần khởi động đầu, container `api` tự index corpus (`data/raw` + cache OCR) vào ChromaDB.

### Phát triển không dùng Docker

```bash
cd source
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements-dev.txt
.venv/Scripts/python scripts/ingest.py              # Linux/macOS: .venv/bin/python
.venv/Scripts/uvicorn app.api.main:app --reload --port 8020
.venv/Scripts/pytest -q                              # chạy test
.venv/Scripts/ruff check .                           # lint
```

## 5. Thí nghiệm so sánh mô hình và đánh giá Ragas

```bash
uv pip install --python .venv -r requirements-eval.txt
python scripts/ocr_scanned_pdfs.py        # OCR PDF scan bằng qwen2.5vl (có cache, chạy lại được)
python scripts/generate_testset.py        # sinh testset, sau đó rà soát thủ công
python scripts/compare_embeddings.py      # ada-002 vs BGE-M3 vs PhoBERT vs multilingual-E5
python scripts/compare_llms.py            # Llama 3.1 vs Mistral vs Qwen3 vs Gemini (Ragas)
python scripts/run_ragas.py --gate        # đánh giá cấu hình production + quality gate
python scripts/register_prompts.py        # đồng bộ prompt registry lên MLflow
python scripts/make_figures.py            # vẽ biểu đồ cho báo cáo
```

Kết quả nằm trong `source/reports/` và được log lên MLflow (`MLFLOW_TRACKING_URI`).
`compare_llms.py --reuse` dựng lại bảng từ kết quả đã chấm trong `reports/runs/`, chỉ chạy
mô hình chưa có kết quả (tránh gọi lại API trả phí); thêm `--rescore` để chấm lại từ câu trả
lời đã sinh mà không gọi lại LLM.

### Kết quả (testset 74 câu trong phạm vi + 6 câu ngoài phạm vi)

Truy xuất (top-5, contextual chunk header "tên văn bản - Điều" ở đầu mỗi chunk):

| Embedding | Hit@1 | Hit@5 | MRR | Truy vấn p50 |
|---|---|---|---|---|
| **BGE-M3 + header** | **0,608** | **0,838** | **0,695** | 29 ms |
| OpenAI ada-002 + header | 0,473 | 0,838 | 0,605 | 386 ms |
| BGE-M3 (chunk gốc) | 0,419 | 0,703 | 0,533 | 30 ms |
| PhoBERT + header | 0,392 | 0,730 | 0,524 | 34 ms |
| multilingual-e5-base + header | 0,351 | 0,622 | 0,459 | 44 ms |

Sinh câu trả lời (embedding BGE-M3 + header, prompt v5, giám khảo Ragas GPT-4.1 mini):

| LLM | Faithfulness | Answer rel. | Từ chối đúng | Từ chối nhầm | p95 | Điểm |
|---|---|---|---|---|---|---|
| **Qwen3 8B** | **0,949** | 0,737 | 100% | 6,8% | **2,0 s** | **0,8811** |
| Gemini 2.5 Flash | 0,917 | 0,751 | 100% | 13,5% | 8,0 s | 0,8747 |
| Llama 3.1 8B | 0,923 | 0,724 | 100% | 1,4% | 3,2 s | 0,8681 |
| Mistral 7B | 0,830 | 0,775 | 66,7% | 0% | 20,6 s | 0,7788 |

Mô hình có p95 vượt 20 giây bị loại; hai mô hình chênh dưới 0,01 điểm (nhỏ hơn sai số giữa
hai lần chấm) được coi là hòa và mô hình có p95 thấp hơn được chọn -> **Qwen3 8B** (chạy cục
bộ, không tốn phí theo lượt gọi). Cấu hình production (Qwen3 8B + prompt v5) đạt quality gate:
faithfulness 0,918, answer relevancy 0,733, context recall 0,885, context precision 0,764.

Prompt v5 thay câu ví dụ cụ thể của v4 bằng mẫu trung tính: với v4, Llama 3.1 chép nguyên câu
ví dụ vào 53/80 câu trả lời và có câu lặp vô hạn (điểm 0,64). Ollama giới hạn 1.024 token đầu
ra để chặn lỗi lặp. Giám khảo dự phòng `deepseek-judge` (DeepSeek Flash) có sẵn trong
`params.yaml` nếu cần giảm chi phí chấm.

### Quy trình thay đổi prompt / mô hình (LLMOps)

1. Thêm version mới trong `configs/prompts/rag_qa.yaml`, trỏ alias `staging` vào version đó.
2. `python scripts/run_ragas.py --prompt-ref staging --gate`.
3. Nếu đạt ngưỡng trong `params.yaml > evaluation.thresholds`: đổi alias `production`,
   mở Pull Request. Workflow `rag-eval.yml` chạy lại Ragas trên runner trước khi merge.

### Dựng tài liệu (báo cáo, Action Plan, WBS, slide)

Yêu cầu ONLYOFFICE Desktop Editors (bộ chuyển đổi `x2t` xuất PDF) và Microsoft Edge (chụp
màn hình); số liệu lấy trực tiếp từ `reports/`. Mẫu của môn học (bìa báo cáo, Action Plan,
WBS) nằm sẵn trong `source/scripts/docs/templates/`.

```bash
uv pip install --python .venv -r requirements-docs.txt
python scripts/docs/take_screenshots.py   # cần stack Docker đang chạy
python scripts/docs/build_report.py       # BaoCao/Project_Final Report.docx + .pdf (mục lục có số trang)
python scripts/docs/build_action_plan.py
python scripts/docs/build_wbs.py
python scripts/docs/build_slides.py
```

## 6. Triển khai

Pipeline CI/CD (`.github/workflows/ci-cd.yml`): ruff + pytest -> build image và push GHCR ->
deploy web lên Cloudflare Pages -> cập nhật container API qua self-hosted runner.

Triển khai thủ công bằng `source/deploy/deploy.sh`:

```bash
cd source
npx wrangler login                     # đăng nhập Cloudflare (một lần)
bash deploy/deploy.sh prepare          # sinh ORIGIN_SECRET vào deploy/.env
bash deploy/deploy.sh docker           # build & chạy Docker Compose
bash deploy/deploy.sh pages            # deploy web + Pages Function, đặt secret
bash deploy/deploy.sh nginx            # cài site reverse proxy (cần sudo trên proxy)
bash deploy/deploy.sh check            # kiểm tra end-to-end
```

Cấu hình qua biến môi trường của `deploy.sh`: `SSH_CMD` (lệnh SSH tới reverse proxy),
`UPSTREAM` (địa chỉ API trong LAN), `ORIGIN_HOST`, `PAGES_PROJECT`.

Bảo mật: origin chỉ chấp nhận request có header `X-Origin-Auth` do Pages Function gắn vào;
upload tài liệu yêu cầu `X-Admin-Token`; secret nằm trong `.env` / GitHub Secrets, không commit.

Secrets/variables cần cấu hình trên GitHub: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`,
`OPENAI_API_KEY`, `GOOGLE_API_KEY`; variables `PAGES_DEPLOY_ENABLED=true`,
`SELF_HOSTED_DEPLOY=true` (khi đã đăng ký runner nhãn `docqa`).

## 7. API chính

| Method | Endpoint | Mô tả |
|---|---|---|
| POST | `/api/chat` | Hỏi đáp, trả JSON `{answer, sources, timings_ms, llm, ...}` |
| POST | `/api/chat/stream` | Hỏi đáp streaming (NDJSON: sources -> token... -> done) |
| GET | `/api/documents` | Danh sách tài liệu đã index |
| POST | `/api/documents` | Upload + index tài liệu (header `X-Admin-Token`) |
| DELETE | `/api/documents/{source}` | Xóa tài liệu khỏi index (header `X-Admin-Token`) |
| POST | `/api/feedback` | Gửi đánh giá câu trả lời (`up` / `down`) |
| GET | `/health`, `/ready`, `/metrics` | Health check, readiness, Prometheus metrics |

## 8. Nguồn dữ liệu

Corpus gồm các văn bản quy chế, quy định công khai trên cổng thông tin Phòng Giáo vụ / Tuyển
sinh của Học viện (danh sách chi tiết: `source/data/SOURCES.md`). Dữ liệu chỉ dùng cho mục
đích học tập.
