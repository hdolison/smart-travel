# pgvector for RAG 快速上手

> 面向已经跑通 mini_rag.py 的人，补齐 pgvector 全貌：数据类型、操作符、索引、过滤、常见坑。

## 1. 它是什么

Postgres 扩展，给 PG 加一个 `VECTOR(n)` 列类型 + 三个距离操作符 + ANN 索引。
**不是独立数据库**——你的块表、向量、metadata 全在一个库里，事务/过滤/JOIN 全部用得上。

## 2. 三种距离操作符（必须分清）

| 操作符 | 距离 | 什么时候用 |
|---|---|---|
| `<->` | 欧氏距离 L2 | 向量未归一化时 |
| `<=>` | 余弦距离 | **RAG 默认选它**（语义相似度和方向有关） |
| `<#>` | 负内积 | 向量已归一化时（内积=余弦，且更快） |

```sql
-- 余弦相似度分数（mini_rag 里的写法）：1 - 余弦距离
SELECT content, 1 - (embedding <=> query_vec) AS score
FROM chunks ORDER BY embedding <=> query_vec LIMIT 5;
```

**铁律**：索引类型（`vector_cosine_ops`）必须和查询操作符一致——建了 cosine 索引却用 `<->` 排序，索引失效全表扫。

## 3. 索引：HNSW vs IVFFlat

```sql
-- HNSW（推荐）：图索引，查询快、召回率高，建索引慢、占内存
CREATE INDEX ON chunks USING hnsw (embedding vector_cosine_ops) WITH (m=16, ef_construction=64);
-- 查询时调 ef_search 控精度/速度：SET hnsw.ef_search = 100;（默认40）

-- IVFFlat：倒排文件，建索引快、内存小，需要先有数据再建，召回率略低
CREATE INDEX ON chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
-- lists 建议 ≈ 行数/1000；查询 probes 越大越准越慢
```

选择：数据 <10 万行时**甚至可以不建 ANN 索引**（全表扫也够快，且召回 100%）；生产规模再上 HNSW。
注意：**建 HNSW 前插入数据 vs 后插入**，召回率差别不大（HNSW 支持动态插入），但 IVFFlat 必须有数据后建。

## 4. 半精度省一半内存

```sql
embedding HALFVEC(1024)   -- float16 存储，内存/体积减半
CREATE INDEX ... USING hnsw ((embedding::halfvec) vector_cosine_ops);
```

1024 维 float32 一条 4KB，千万块就是 40GB——halfvec 后 20GB。精度损失对 RAG 检索几乎无感。

## 5. 带过滤的检索（你架构里天天要用）

```sql
-- 只在某文档内检索 / 只搜正文块（邻接扩展用）
SELECT ... FROM chunks
WHERE document_id = %s AND chunk_type = 'text'
ORDER BY embedding <=> %s::vector LIMIT 5;
```

**过滤+向量排序的性能陷阱**：WHERE 过滤后如果剩余行数很少，HNSW 可能返回不足 LIMIT 条（图索引遍历不到满足条件的行）。
解法：`SET hnsw.iterative_scan = relaxed_order;`（pgvector 0.8+），或应用层多取一些再过滤。

## 6. Python 侧标准写法

```python
# pip install pgvector psycopg[binary,pool]
from pgvector.psycopg import register_vector
from psycopg_pool import ConnectionPool

pool = ConnectionPool("postgresql://.../rag", min_size=2, max_size=10)
register_vector(psycopg2)   # 或 psycopg 版本对应写法
# 之后 embedding 列直接传 numpy array，不用手动 ::vector 转型
```

## 7. RAG 专用的三个 SQL 模式

```sql
-- ① 幂等覆盖（重解析文档）：一个事务里先删后写
BEGIN;
DELETE FROM chunks WHERE document_id = %s;
INSERT INTO chunks ... ;
COMMIT;

-- ② 反查正文（图描述命中后邻接扩展）
SELECT * FROM chunks
WHERE document_id = %s AND chunk_type = 'text'
  AND ABS(page_no - %s) <= 1
ORDER BY chunk_index LIMIT 3;

-- ③ 按图反查提到它的正文（必须带 document_id！）
-- 图编号是文档内独立编号（每份文档都有自己的图3-1），
-- 不带 docid 会跨文档污染；或让 figures 直接存全局唯一的 s3_key
SELECT * FROM chunks
WHERE document_id = %s AND figures @> ARRAY[%s];
```

## 8. RAG 场景的坑清单

1. **索引操作符不一致** → 索引静默失效（EXPLAIN ANALYZE 查看是否 Seq Scan）
2. ** 维度不匹配** → 插入报错；换 Embedding 模型必改列定义 + 全量重嵌入
3. **HNSW 返回不足 LIMIT 条**（强过滤时）→ iterative_scan 或多取再筛
4. **删除文档**必须 `DELETE WHERE document_id`（向量残留会造成新旧混合检索）——比表更基础的是：**文档删除是先删块再删 S3 原件**，顺序反了中断后就两头空
5. **don't normalize twice**：入库归一化了，查询也要归一化，否则余弦算错
6. **`ANALYZE chunks`**：大批量灌库后更新统计信息，否则 planner 乱选计划
7. **文档内编号（图3-1、表2-1）不是全局键**——凡按编号反查必须带 document_id，或改存全局唯一的 s3_key

## 9. 何时不该用 pgvector（诚实版）

- 向量 >1 亿、需要多租户配额、colbert 多向量检索 → 看 Qdrant/Milvus
- 但企业文档库 99% 到不了这个规模；「先删后写要事务」这种需求反而是独立向量库的弱项

## 10. 运维速查

```sql
SELECT COUNT(*), pg_size_pretty(pg_total_relation_size('chunks'));        -- 多大
SET hnsw.ef_search = 100;                                                 -- 调精度
EXPLAIN ANALYZE SELECT ... ORDER BY embedding <=> '...' LIMIT 5;          -- 确认走索引
-- 重嵌入（换模型）：
UPDATE chunks SET embedding = NULL WHERE meta->>'embed_model' != 'BAAI/bge-m3';
-- 然后应用侧扫 embedding IS NULL 的行重算
```
