# RAG 离线管线建设总结（面试向）

> 角色：高级程序员（Java 主、Python 辅），岗位：Agent 开发 / RAG 建设
> 项目：生产级文档 RAG 离线管线（设计 + 全链路实现 + 真实环境验证）

## 一、架构一句话

Java 负责服务编排（上传、元数据、对象存储），通过 RabbitMQ 把解析任务投给 Python Worker；Worker 完成探测路由 → 双档解析 → 图片语义化 → 切分 → 向量化，写入 PG/pgvector；S3 存原件，向量库存文本块+向量+溯源指针。

## 二、分层职责与关键设计

### 1. Java 编排层（Spring Boot）
- 上传服务：元数据入 DB、附件入 S3、发布解析任务
- **消息只传引用**（S3 key + document_id），不传文件内容
- 幂等键 = document_id；失败分类：不可重试（文件损坏）→ 失败回传 + 存档死信；可重试（超时）→ 延迟重试队列（TTL+死信路由回主队列），header 记 retry_count，3 次耗尽转人工
- 在线检索服务：查询向量化（与写入共用同一 Embedding 服务），召回后处理

### 2. 解析层（Python，格式差异全部消化在这里）
- **统一中间形态**：所有格式输出 Markdown + metadata，切分层不感知格式
- **页级探测与分级路由**（核心设计）：PyMuPDF 毫秒级探测（字号中位数标题识别、get_images/get_drawings/find_tables），连续同类页合并成段再分发——简单页走快速抽取，图表页才走版面分析（unstructured/MinerU），算力花在刀刃上
- **图片语义化**：OCR 只拿文字层（图注/术语），流程图的箭头语义必须 VLM；矢量图无原件，按 get_drawings 包围盒并集 + clip 渲染成位图；VLM 走 OpenAI 兼容服务（Qwen3-VL），prompt 约束防幻觉；VLM 不可用时降级为图注弱描述（宁缺勿错）
- **Excel**：语义单元是 sheet→表→行；合并格白名单填充（merged_cells.ranges + unmerge 后写值）；行组切块、表头重复携带；嵌入图复用 VLM 管线，原生图表优先读底层数据
- Word/PPT：显式样式（Heading）与 slide 天然单元，直接映射到统一形态

### 3. 切分层（一套切分器吃所有格式）
- **两段式**：标题栈切分（弹所有 ≥ 层级的旧标题再压栈，栈即祖先链；先 flush 后弹栈 → title_path 含块自身标题）保归属 → 超长块递归切分（中文分隔符优先级 段落>换行>句号>…>硬切，块间 overlap）保长度
- 子块继承父块 title_path（metadata 传递）；递归切分解决长度，标题切分解决归属，顺序不可反
- **A/B 双块设计（图片进 RAG 的关键）**：正文流只插图占位符（防止图描述被切碎），完整 VLM 描述作为独立块入库；切分出口正则扫占位符自动生成 meta.figures；命中正文块→figures→取描述+S3 出图，命中图块→title_path+邻接扩展→补上下文
- Excel 行组切块：块=表头+N 行 MD 表，表头重复携带（结构型 overlap）

### 4. 向量化与存储
- Embedding：BGE-M3（1024 维，中英混合，8K 上下文），OpenAI 兼容服务独立部署，写入与查询共用同一个 embed 函数（保证同模型/同前处理/同归一化）；批量调用+指数退避重试；返回按 index 重排（顺序错配是最阴险的静默 bug）
- **选 pgvector 而非独立向量库**：先删后写要事务（重解析覆盖）、复用 PG 运维、过滤检索能力强；规模 <千万够用，HNSW 索引 vector_cosine_ops
- 块表：chunk_type 区分 text/image_desc；figures 数组、s3_key、page_no 作真列（参与 WHERE）；document_id 必须随局部编号（图3-1）一起用（文档内编号不是全局键）
- 归一化收口在 embed 函数唯一出口；入库归一化则查询也归一化

## 三、用到的重要 Python 类库与技术

### 核心管线
| 库 | 用途 | 关键点 |
|---|---|---|
| **pymupdf (fitz)** | PDF 探测/快速抽取/矢量图渲染 | get_text("dict"/"blocks") 三层文本树、get_drawings() 矢量信号、find_tables()、get_pixmap(clip=矩形并集,dpi=200) |
| **unstructured / MinerU** | 版面分析第二档 | 统一元素类型体系（Title/Table/Image + category_depth），双档路由的「贵的那档」 |
| **openpyxl** | Excel 解析 | merged_cells.ranges 白名单填充、unmerge_cells、data_only=True 读公式缓存值、ws._images/_charts 嵌入媒体 |
| **pydantic / pydantic-settings** | 消息契约与配置 | BaseModel 校验 MQ 消息体（毒消息入死信的第一道闸）、BaseSettings + RAG_ 前缀环境变量/.env |
| **pika** | RabbitMQ 客户端 | BlockingConnection 消费循环、手动 ack、basic_nack(requeue=False) 进 DLQ、queue_declare 挂 x-dead-letter-* 参数、prefetch_count=1 |
| **psycopg2 (+pgvector 包)** | PG/pgvector 读写 | execute_values 批量插入、with 事务边界（先删后写原子性）、<=> 余弦检索、register_vector 类型适配 |
| **httpx** | 调模型服务 | VLM/Embedding 的 OpenAI 兼容协议、base64 data URL、超时+重试 |
| **boto3** | S3 | 附件/图片原件存取，key 按 document_id 前缀设计 |
| **hashlib / zipfile** | Excel 嵌入图双路提取 | sha1 内容去重；zip 直解 xl/media/ 兜底 openpyxl 丢图场景 |
| **Pillow** | openpyxl 贴图依赖 | xl 图像对象操作 |

### 生态与工程
| 库/工具 | 用途 |
|---|---|
| **langchain-text-splitters** | 生产可替换手写切分器（MarkdownHeaderTextSplitter + RecursiveCharacterTextSplitter 两件套，strip_headers=False、split_all_or_none） |
| **uv** | 项目/依赖管理（pyproject.toml ≈ pom.xml），清华镜像源 |
| **Docker** | rabbitmq:3.13-management、pgvector/pgvector:pg15 常驻部署 + 127.0.0.1 绑定 + --restart unless-stopped |

### 值得面试展开的语言级技术点
- 类型注解 + dataclass/Pydantic 建模（Java 工程习惯的 Python 等价物）
- 生成器/迭代器协议（openpyxl iter_rows 惰性读、PyMuPDF 逐页惰性解析——流式内存 O(单页)）
- 正则状态机（标题栈切分、占位符扫描）
- walrus 表达式、列表推导式做数据管道
- 迭代中修改集合的坑（list() 拷贝）、可变对象只读属性（MergedCell）



## 四、可以讲的真实踩坑（面试差异化亮点）

1. `get_images()` 认不出矢量架构图 → 用 `get_drawings()` 计入路由信号
2. OCR/图注降级只能保「图的位置」保不了「图的语义」——降级是止损不是等效替代
3. VLM 会脑补图中没有的流程（无箭头推断调用方向）→ prompt 约束「只描述可见内容」
4. Excel 无脑向前填充把表头复制进幽灵数据行 → 只填合并区域白名单；MergedCell 只读要先 unmerge
5. 测试数据先 merge 后 append 凭空造空行，伪装成解析器 bug
6. 空行剔除后用列表下标冒充 Excel 行号 → 溯源错位；**溯源元数据必须源头绑定随数据走**
7. MQ 内存水位告警静默拒绝发布方连接——「连接莫名被断」要想到服务端限流
8. API 返回的 embedding 数组顺序不保证 → 必须按 index 重排，否则块向量错配静默降智
9. 归一化只写在注释没实现——「注释撒谎」比没注释危险

## 五、系统现状与下一步

- 已真实验证：MQ 全链路（含死信）、双档解析、VLM 图语义化、两段式切分、Excel 管线、pgvector 入库+向量检索（A/B 双块行为按设计生效）
- 待做：BM25 路（中文分词或 bge-m3 sparse）+ RRF 融合、召回去重与邻接扩展、检索评估（召回率/MRR）、Java 在线服务对接
- 架构图：`~/learning/ai/rag-offline-pipeline.html`
