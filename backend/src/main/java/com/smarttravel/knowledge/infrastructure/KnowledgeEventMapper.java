package com.smarttravel.knowledge.infrastructure;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.time.LocalDateTime;

@Mapper
public interface KnowledgeEventMapper extends BaseMapper<KnowledgeEventEntity> {

    @Select("""
            <script>
            SELECT d.id AS documentId,
                   d.file_name AS fileName,
                   d.user_id AS userId,
                   le.stage AS latestStage,
                   le.status AS latestStatus,
                   le.occurred_at AS latestAt,
                   (SELECT COUNT(*) FROM knowledge_upload_event cnt WHERE cnt.document_id = d.id) AS eventCount
            FROM knowledge_document d
            JOIN knowledge_upload_event le ON le.id = (
                SELECT e.id FROM knowledge_upload_event e
                WHERE e.document_id = d.id
                ORDER BY e.occurred_at DESC, e.id DESC
                LIMIT 1
            )
            <where>
                <if test="!all">d.user_id = #{userId}</if>
                <if test="all and targetUserId != null and targetUserId != ''">AND d.user_id = #{targetUserId}</if>
            </where>
            ORDER BY le.occurred_at DESC, le.id DESC
            </script>
            """)
    IPage<HistoryDocumentRow> pageHistoryDocuments(Page<HistoryDocumentRow> page,
                                                   @Param("userId") String userId,
                                                   @Param("all") boolean all,
                                                   @Param("targetUserId") String targetUserId);

    class HistoryDocumentRow {
        private Long documentId;
        private String fileName;
        private String userId;
        private String latestStage;
        private String latestStatus;
        private LocalDateTime latestAt;
        private Integer eventCount;

        public Long getDocumentId() {
            return documentId;
        }

        public void setDocumentId(Long documentId) {
            this.documentId = documentId;
        }

        public String getFileName() {
            return fileName;
        }

        public void setFileName(String fileName) {
            this.fileName = fileName;
        }

        public String getUserId() {
            return userId;
        }

        public void setUserId(String userId) {
            this.userId = userId;
        }

        public String getLatestStage() {
            return latestStage;
        }

        public void setLatestStage(String latestStage) {
            this.latestStage = latestStage;
        }

        public String getLatestStatus() {
            return latestStatus;
        }

        public void setLatestStatus(String latestStatus) {
            this.latestStatus = latestStatus;
        }

        public LocalDateTime getLatestAt() {
            return latestAt;
        }

        public void setLatestAt(LocalDateTime latestAt) {
            this.latestAt = latestAt;
        }

        public Integer getEventCount() {
            return eventCount;
        }

        public void setEventCount(Integer eventCount) {
            this.eventCount = eventCount;
        }
    }
}
