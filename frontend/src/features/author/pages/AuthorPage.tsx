import { CopyOutlined, RocketOutlined } from '@ant-design/icons'
import { App, Button, Card, Tag, Timeline } from 'antd'
import { Link } from 'react-router-dom'
import { Disclaimer } from '../../../shared/ui/Disclaimer'
import { resume } from '../data/resume'

export function AuthorPage() {
  const { message } = App.useApp()

  const copyText = async (text: string) => {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text)
        return true
      }
    } catch {
      // fall back to execCommand below
    }
    const textarea = document.createElement('textarea')
    textarea.value = text
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.select()
    const copied = document.execCommand('copy')
    document.body.removeChild(textarea)
    return copied
  }

  const copyWechat = async () => {
    const copied = await copyText(resume.contact.wechat)
    if (copied) {
      message.success('微信号已复制')
    } else {
      message.warning('复制失败，请手动选择微信号')
    }
  }

  const copyEmail = async () => {
    const copied = await copyText(resume.contact.email)
    if (copied) {
      message.success('邮箱已复制')
    } else {
      message.warning('复制失败，请手动选择邮箱')
    }
  }

  return (
    <div className="author-page">
      <header className="author-topbar">
        <Link to="/" className="brand brand-small">
          <img src="/logo.jpg" alt="" className="brand-logo" />
          <span>智能出行</span>
        </Link>
        <div className="author-topbar-actions">
          <Link to="/chat">
            <Button type="primary" icon={<RocketOutlined />}>
              在线体验
            </Button>
          </Link>
        </div>
      </header>

      <main className="author-main">
        <section className="author-hero">
          <div className="author-avatar">{resume.name.slice(0, 1)}</div>
          <div className="author-hero-body">
            <div className="author-title-row">
              <h1>{resume.name}</h1>
              <Tag color="blue">{resume.headline}</Tag>
            </div>
            <p className="author-intro">{resume.intro}</p>
            <div className="author-basics">
              {resume.basics.map((item) => (
                <span key={item.label}>
                  {item.label}：{item.value}
                </span>
              ))}
            </div>
            <div className="author-contact">
              <Button size="small" icon={<CopyOutlined />} onClick={copyEmail}>
                邮箱：{resume.contact.email}
              </Button>
              <Button size="small" icon={<CopyOutlined />} onClick={copyWechat}>
                微信：{resume.contact.wechat}
              </Button>
            </div>
            <div className="author-cta">
              <Link to="/chat">
                <Button size="large">在线体验本项目</Button>
              </Link>
            </div>
          </div>
        </section>

        <div className="author-notice">
          简历仅在线展示，不提供下载 / 打印。登录密钥请通过邮箱或微信联系作者获取。
        </div>

        <section className="author-stats">
          {resume.stats.map((stat) => (
            <div key={stat.label} className="author-stat">
              <strong>{stat.value}</strong>
              <span>{stat.label}</span>
            </div>
          ))}
        </section>

        <section className="author-section">
          <h2>专业技能</h2>
          <div className="skill-grid">
            {resume.skills.map((group) => (
              <Card key={group.title} size="small" title={group.title} className="skill-card">
                <div className="tag-row">
                  {group.items.map((item) => (
                    <Tag key={item}>{item}</Tag>
                  ))}
                </div>
              </Card>
            ))}
          </div>
        </section>

        <section className="author-section">
          <h2>工作经历</h2>
          <Timeline
            items={resume.experience.map((item) => ({
              color: 'blue',
              children: (
                <div className="timeline-item">
                  <div className="timeline-head">
                    <strong>{item.company}</strong>
                    <span>{item.period}</span>
                  </div>
                  <div className="timeline-role">{item.role}</div>
                  <ul>
                    {item.bullets.map((bullet) => (
                      <li key={bullet}>{bullet}</li>
                    ))}
                  </ul>
                </div>
              ),
            }))}
          />
        </section>

        <section className="author-section">
          <h2>重点项目</h2>
          <div className="project-grid">
            {resume.projects.map((project) => (
              <Card key={project.name} className="project-card" title={project.name}>
                <div className="project-role">
                  {project.role} · {project.stack}
                </div>
                <ul>
                  {project.points.map((point) => (
                    <li key={point}>{point}</li>
                  ))}
                </ul>
                {project.metrics && (
                  <div className="tag-row">
                    {project.metrics.map((metric) => (
                      <Tag key={metric} color="blue">
                        {metric}
                      </Tag>
                    ))}
                  </div>
                )}
              </Card>
            ))}
          </div>
        </section>

        <section className="author-section">
          <h2>在线作品</h2>
          <Card className="project-card demo-card" title={resume.project.name}>
            <p>{resume.project.description}</p>
            <ul>
              {resume.project.highlights.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
            <div className="author-cta">
              <Link to="/chat">
                <Button type="primary">在线体验</Button>
              </Link>
              <a href="#tech">
                <Button>查看技术说明</Button>
              </a>
            </div>
          </Card>
          <div id="tech" className="tech-note">
            智能出行 Agent 支持深度思考、联网搜索与行程规划：可按城市和日期生成行程，并实时查询
            天气、路线、火车票余票、酒店房价和景点门票。服务端按能力模式裁剪工具，SSE 流式输出
            思考、答案与工具轨迹，额度与配置可动态治理。
          </div>
        </section>

        <section className="author-section">
          <h2>教育经历</h2>
          <div className="education-line">
            {resume.education.school} · {resume.education.degree} · {resume.education.major} ·{' '}
            {resume.education.period}
          </div>
        </section>

        <section className="author-footer">
          <h2>想聊聊 AI 应用落地？</h2>
          <p>
            求职方向：{resume.target} · 期望薪资：{resume.salary} · 城市：{resume.location}
          </p>
          <div className="author-cta">
            <Button size="large" icon={<CopyOutlined />} onClick={copyEmail}>
              复制邮箱
            </Button>
            <Button size="large" icon={<CopyOutlined />} onClick={copyWechat}>
              复制微信
            </Button>
          </div>
          <Disclaimer variant="compact" />
        </section>
      </main>

      <div className="print-only">
        <h1>简历仅在线展示</h1>
        <p>本页简历不提供下载或打印，请访问在线页面查看完整内容。</p>
      </div>
    </div>
  )
}
