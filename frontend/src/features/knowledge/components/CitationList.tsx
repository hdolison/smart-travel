import { FileTextOutlined, PictureOutlined } from '@ant-design/icons'
import { Image, Spin, Tag } from 'antd'
import { useEffect, useState } from 'react'
import type { KnowledgeCitation } from '../../../shared/api/types'
import { loadImageBlob } from '../api'

const CACHE_LIMIT = 50
const imageCache = new Map<number, string>()
const pending = new Map<number, Promise<string>>()

function cacheImage(imageId: number, url: string) {
  imageCache.set(imageId, url)
  while (imageCache.size > CACHE_LIMIT) {
    const oldest = imageCache.keys().next().value
    if (oldest === undefined) {
      break
    }
    const evicted = imageCache.get(oldest)
    imageCache.delete(oldest)
    if (evicted) {
      URL.revokeObjectURL(evicted)
    }
  }
}

export function useKnowledgeImage(imageId: number | null | undefined) {
  const [url, setUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let cancelled = false
    setFailed(false)
    if (!imageId) {
      setUrl(null)
      return
    }
    const cached = imageCache.get(imageId)
    if (cached) {
      setUrl(cached)
      return
    }
    setUrl(null)
    let request = pending.get(imageId)
    if (!request) {
      request = loadImageBlob(imageId).then((blob) => {
        const objectUrl = URL.createObjectURL(blob)
        cacheImage(imageId, objectUrl)
        return objectUrl
      })
      pending.set(imageId, request)
      void request.finally(() => pending.delete(imageId))
    }
    request
      .then((objectUrl) => {
        if (!cancelled) {
          setUrl(objectUrl)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setFailed(true)
        }
      })
    return () => {
      cancelled = true
    }
  }, [imageId])

  return { url, failed }
}

function CitationImage({ imageId }: { imageId: number }) {
  const { url, failed } = useKnowledgeImage(imageId)
  if (failed) {
    return <span className="citation-image-missing">图片已删除</span>
  }
  if (!url) {
    return <Spin size="small" />
  }
  return (
    <Image
      src={url}
      width={112}
      height={80}
      className="citation-image"
      style={{ objectFit: 'cover', borderRadius: 8 }}
    />
  )
}

export function CitationList({ citations }: { citations: KnowledgeCitation[] }) {
  if (!citations.length) {
    return null
  }
  return (
    <div className="citation-list">
      <div className="citation-title">
        <FileTextOutlined />
        <span>知识库引用</span>
      </div>
      <div className="citation-grid">
        {citations.map((citation) => {
          const images = (citation.imageAssetIds ?? []).slice(0, 4)
          return (
            <div className="citation-card" key={`${citation.ref}-${citation.documentId}`}>
              <div className="citation-head">
                <Tag color="geekblue">{citation.ref}</Tag>
                <span className="citation-file" title={citation.fileName}>
                  {citation.fileName}
                </span>
                {citation.pageNo != null && (
                  <span className="citation-page">第 {citation.pageNo} 页</span>
                )}
                {citation.rerankScore != null && (
                  <span className="citation-score" title="重排模型相关度得分">
                    重排 {citation.rerankScore.toFixed(3)}
                  </span>
                )}
              </div>
              {citation.titlePath && (
                <div className="citation-path">{citation.titlePath}</div>
              )}
              <p className="citation-snippet">{citation.snippet}</p>
              {images.length > 0 && (
                <div className="citation-images">
                  <span className="citation-images-label">
                    <PictureOutlined /> 原文图片
                  </span>
                  <Image.PreviewGroup>
                    {images.map((imageId) => (
                      <CitationImage key={imageId} imageId={imageId} />
                    ))}
                  </Image.PreviewGroup>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
