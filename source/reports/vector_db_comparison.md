# So sánh vector DB (embedding bge-m3+header)

| vector_db                      |   search_p50_ms |   search_p95_ms |   build_ms |   overlap@5 |
|:-------------------------------|----------------:|----------------:|-----------:|------------:|
| ChromaDB (HNSW, persistent)    |          1.6830 |          2.2860 |            |             |
| FAISS (IndexFlatIP, in-memory) |          0.2550 |          0.5070 |     2.2000 |      1.0000 |
