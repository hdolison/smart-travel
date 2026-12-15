export interface ResumeStat {
  value: string
  label: string
}

export interface ResumeProject {
  name: string
  role: string
  stack: string
  points: string[]
  metrics?: string[]
}

export interface ResumeExperience {
  company: string
  period: string
  role: string
  bullets: string[]
}

export const resume = {
  name: '胡荣心',
  headline: 'Java Agent / AI 应用开发',
  intro:
    '17 年 Java 开发经验，具备开发团队管理经验。近一年聚焦 Spring AI / MCP / Agent 工程化，做过质量问题判级智能体与知识中台 MCP Server，关注可评测、可治理、可上线的 AI 应用。',
  location: '广州',
  target: 'Java Agent / AI 应用开发',
  salary: '25K',
  basics: [
    { label: '性别', value: '男' },
    { label: '年龄', value: '38 岁' },
    { label: '学历', value: '本科' },
    { label: '经验', value: '17 年 Java' },
    { label: '城市', value: '广州' },
  ],
  stats: [
    { value: '17 年', label: 'Java 开发经验' },
    { value: '开发团队', label: '管理经验' },
    { value: '93.4%', label: '问题等级判定智能体准确率' },
    { value: '1700+', label: '智能体评测集' },
  ] as ResumeStat[],
  skills: [
    {
      title: '后端与框架',
      items: ['Java', 'Spring Boot', 'Spring Cloud', 'MyBatis', 'Groovy', 'MySQL', 'Oracle'],
    },
    {
      title: 'AI / Agent',
      items: [
        'Spring AI（ChatClient / Tool / Advisor）',
        'MCP Server',
        'Agent Skill 化',
        'Prompt Engineering',
        '批量评测与回归',
      ],
    },
    {
      title: '中间件与可观测',
      items: [
        'Redis',
        'RabbitMQ',
        'Elasticsearch',
        'MinIO',
        'Prometheus',
        'OpenTelemetry',
        'Langfuse',
      ],
    },
  ],
  experience: [
    {
      company: '北京汉克时代科技有限公司',
      period: '2026.05 - 至今',
      role: '高级 Java 工程师',
      bullets: [
        '参与京东知识图谱与知识管理平台建设，负责知识中台相关服务与广汽项目交付。',
        '推进知识中台 MCP Server 与可观测性体系落地，支撑 AI 应用对知识能力的统一调用。',
      ],
    },
    {
      company: '软通动力技术服务有限公司',
      period: '2012.11 - 2026.05',
      role: '开发组长 / 高级 Java 工程师',
      bullets: [
        '带领开发团队交付广东移动 ASP、第三代 BOSS、BRM 等项目，担任 CodeReview Committer。',
        '负责 Redis 分布式锁、OOM 排查、React + AntD 前端升级、动态表单等关键改造。',
        '通过流程与技术优化，将部分业务开发周期缩短约 30%。',
      ],
    },
  ] as ResumeExperience[],
  projects: [
    {
      name: '质量问题等级判定智能体',
      role: '核心开发 / Agent 工程化',
      stack: 'Spring AI、ToolCallAdvisor、ToolContext、JSON Schema',
      points: [
        '将质量问题判级流程 Agent Skill 化，用确定性规则约束 LLM 的输出边界。',
        '通过 ToolContext 注入权限与预算，利用 JSON Schema 固化输出契约。',
        '建立 1700+ 评测集与回归流程，持续跟踪量产与在研准确率。',
      ],
      metrics: ['量产准确率 93.4%', '在研准确率 89.2%', '评测集 1700+'],
    },
    {
      name: '知识中台 MCP Server',
      role: 'MCP Server 工程化',
      stack: 'Spring AI MCP、OAuth2 / JWT',
      points: [
        '对知识能力进行 MCP Tools / Resources 建模，统一 AI 侧能力出口。',
        '设计工具授权、调用审计与认证链路，保证 AI 调用的可治理性。',
        '沉淀调用规范与错误契约，降低不同 Agent 接入成本。',
      ],
    },
    {
      name: '知识中台可观测性体系',
      role: '可观测性建设',
      stack: 'OpenTelemetry、Prometheus、Langfuse',
      points: [
        '建设全链路追踪与 AI 可用性主动探测，定位跨模型、跨工具的调用问题。',
        '沉淀 11 项关键指标与 8 条告警规则，覆盖可用性、时延与调用质量。',
      ],
    },
    {
      name: '广东移动 ASP / 第三代 BOSS / BRM',
      role: '开发组长',
      stack: 'Spring Boot、Redis、React、AntD',
      points: [
        '负责 Redis 分布式锁、OOM 排查、前端 React + AntD 升级与动态表单。',
        '带领团队完成多期项目交付，推动 CodeReview 与工程规范落地。',
      ],
      metrics: ['部分业务开发周期缩短约 30%'],
    },
  ] as ResumeProject[],
  education: {
    school: '广东海洋大学',
    degree: '本科',
    major: '信息与计算科学',
    period: '2006 - 2010',
  },
  contact: {
    email: '243992780@qq.com',
    wechat: '18664731624',
  },
  project: {
    name: '智能出行 Agent 在线 Demo',
    description:
      '支持行程规划、天气路线、火车票、酒店房价与景点门票实时查询的智能出行 Agent，采用 Spring AI Alibaba + SSE + Nacos + Redis 额度 + MySQL + Docker 的生产级实现。',
    highlights: [
      '服务端按能力模式裁剪工具，客户端无法指定工具名',
      'SSE 流式输出思考、答案与工具轨迹',
      'Redis Lua 单飞锁 + 永久 token 额度',
      'Nacos 动态配置 + Docker Compose 单机部署',
    ],
  },
}
