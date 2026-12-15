package com.smarttravel.shared.error;

public enum ErrorCode {
    INVALID_CREDENTIALS(401, "账号或访问密钥不正确"),
    TOKEN_INVALID(401, "登录状态已失效"),
    FORBIDDEN(403, "禁止访问"),
    QUOTA_EXCEEDED(429, "体验额度已超过限制"),
    RATE_LIMITED(429, "请求过于频繁，请稍后再试"),
    CONCURRENT_REQUEST(409, "已有生成中的请求"),
    VALIDATION_ERROR(400, "请求参数不合法"),
    NOT_FOUND(404, "资源不存在"),
    CONFLICT(409, "资源冲突"),
    PAYLOAD_TOO_LARGE(413, "文件超过大小限制"),
    UNSUPPORTED_FORMAT(415, "不支持的文件格式"),
    MODEL_ERROR(502, "模型服务暂时不可用"),
    TOOL_ERROR(502, "工具服务暂时不可用"),
    DEPENDENCY_UNAVAILABLE(503, "依赖服务暂时不可用"),
    KNOWLEDGE_DISABLED(503, "知识库功能未开启"),
    EXPERT_TEAM_UNAVAILABLE(503, "多助手协作暂时不可用"),
    INTERNAL_ERROR(500, "服务内部错误");

    private final int status;
    private final String title;

    ErrorCode(int status, String title) {
        this.status = status;
        this.title = title;
    }

    public int status() {
        return status;
    }

    public String title() {
        return title;
    }
}
