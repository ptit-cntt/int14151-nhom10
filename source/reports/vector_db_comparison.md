# So sánh vector DB (embedding bge-m3+header)

| vector_db                      |   search_p50_ms |   search_p95_ms |   build_ms |   overlap@5 |
|:-------------------------------|----------------:|----------------:|-----------:|------------:|
| ChromaDB (HNSW, persistent)    |          1.5280 |          1.8940 |            |             |
| FAISS (IndexFlatIP, in-memory) |          0.2290 |          0.3190 |     0.8000 |      1.0000 |
