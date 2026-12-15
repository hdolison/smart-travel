package com.smarttravel.config;

import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.cloud.context.config.annotation.RefreshScope;
import org.springframework.validation.annotation.Validated;

@Validated
@RefreshScope
@ConfigurationProperties(prefix = "app")
public class AppProperties {

    private Quota quota = new Quota();
    private Search search = new Search();
    private Agent agent = new Agent();
    private Security security = new Security();
    private ChinaTravelKit chinaTravelKit = new ChinaTravelKit();
    private Knowledge knowledge = new Knowledge();
    private ExpertTeam expertTeam = new ExpertTeam();

    public Quota getQuota() {
        return quota;
    }

    public void setQuota(Quota quota) {
        this.quota = quota;
    }

    public Search getSearch() {
        return search;
    }

    public void setSearch(Search search) {
        this.search = search;
    }

    public Agent getAgent() {
        return agent;
    }

    public void setAgent(Agent agent) {
        this.agent = agent;
    }

    public Security getSecurity() {
        return security;
    }

    public void setSecurity(Security security) {
        this.security = security;
    }

    public ChinaTravelKit getChinaTravelKit() {
        return chinaTravelKit;
    }

    public void setChinaTravelKit(ChinaTravelKit chinaTravelKit) {
        this.chinaTravelKit = chinaTravelKit;
    }

    public Knowledge getKnowledge() {
        return knowledge;
    }

    public void setKnowledge(Knowledge knowledge) {
        this.knowledge = knowledge;
    }

    public ExpertTeam getExpertTeam() {
        return expertTeam;
    }

    public void setExpertTeam(ExpertTeam expertTeam) {
        this.expertTeam = expertTeam;
    }

    public static class ExpertTeam {
        private boolean enabled = true;
        private String baseUrl = "http://localhost:8001";
        private String internalToken = "";
        private Duration connectTimeout = Duration.ofSeconds(3);
        private Duration streamTimeout = Duration.ofSeconds(180);
        private int healthCacheSeconds = 30;
        private int deadlineSeconds = 170;

        public boolean isEnabled() {
            return enabled;
        }

        public void setEnabled(boolean enabled) {
            this.enabled = enabled;
        }

        public String getBaseUrl() {
            return baseUrl;
        }

        public void setBaseUrl(String baseUrl) {
            this.baseUrl = baseUrl;
        }

        public String getInternalToken() {
            return internalToken;
        }

        public void setInternalToken(String internalToken) {
            this.internalToken = internalToken;
        }

        public Duration getConnectTimeout() {
            return connectTimeout;
        }

        public void setConnectTimeout(Duration connectTimeout) {
            this.connectTimeout = connectTimeout;
        }

        public Duration getStreamTimeout() {
            return streamTimeout;
        }

        public void setStreamTimeout(Duration streamTimeout) {
            this.streamTimeout = streamTimeout;
        }

        public int getHealthCacheSeconds() {
            return healthCacheSeconds;
        }

        public void setHealthCacheSeconds(int healthCacheSeconds) {
            this.healthCacheSeconds = healthCacheSeconds;
        }

        public int getDeadlineSeconds() {
            return deadlineSeconds;
        }

        public void setDeadlineSeconds(int deadlineSeconds) {
            this.deadlineSeconds = deadlineSeconds;
        }
    }

    public static class Knowledge {
        private boolean enabled = true;
        private String workerBaseUrl = "http://localhost:8000";
        private String internalToken = "";
        private int topK = 8;
        private int bm25TopK = 50;
        private int vectorTopK = 50;
        private int rrfK = 60;
        private double minScore = 0.01;
        private long maxFileBytes = 10_485_760L;
        private long maxTotalBytes = 104_857_600L;
        private int maxDocumentsPerUser = 100;
        private String allowedExtensions = "txt,md,pdf,png,jpg,jpeg,webp,gif,docx,xlsx,pptx";
        private Duration recallTimeout = Duration.ofSeconds(8);
        private String minioEndpoint = "http://localhost:9000";
        private String minioAccessKey = "minioadmin";
        private String minioSecretKey = "minioadmin";
        private String minioBucket = "smart-travel-knowledge";

        public boolean isEnabled() {
            return enabled;
        }

        public void setEnabled(boolean enabled) {
            this.enabled = enabled;
        }

        public String getWorkerBaseUrl() {
            return workerBaseUrl;
        }

        public void setWorkerBaseUrl(String workerBaseUrl) {
            this.workerBaseUrl = workerBaseUrl;
        }

        public String getInternalToken() {
            return internalToken;
        }

        public void setInternalToken(String internalToken) {
            this.internalToken = internalToken;
        }

        public int getTopK() {
            return topK;
        }

        public void setTopK(int topK) {
            this.topK = topK;
        }

        public int getBm25TopK() {
            return bm25TopK;
        }

        public void setBm25TopK(int bm25TopK) {
            this.bm25TopK = bm25TopK;
        }

        public int getVectorTopK() {
            return vectorTopK;
        }

        public void setVectorTopK(int vectorTopK) {
            this.vectorTopK = vectorTopK;
        }

        public int getRrfK() {
            return rrfK;
        }

        public void setRrfK(int rrfK) {
            this.rrfK = rrfK;
        }

        public double getMinScore() {
            return minScore;
        }

        public void setMinScore(double minScore) {
            this.minScore = minScore;
        }

        public long getMaxFileBytes() {
            return maxFileBytes;
        }

        public void setMaxFileBytes(long maxFileBytes) {
            this.maxFileBytes = maxFileBytes;
        }

        public long getMaxTotalBytes() {
            return maxTotalBytes;
        }

        public void setMaxTotalBytes(long maxTotalBytes) {
            this.maxTotalBytes = maxTotalBytes;
        }

        public int getMaxDocumentsPerUser() {
            return maxDocumentsPerUser;
        }

        public void setMaxDocumentsPerUser(int maxDocumentsPerUser) {
            this.maxDocumentsPerUser = maxDocumentsPerUser;
        }

        public String getAllowedExtensions() {
            return allowedExtensions;
        }

        public void setAllowedExtensions(String allowedExtensions) {
            this.allowedExtensions = allowedExtensions;
        }

        public Duration getRecallTimeout() {
            return recallTimeout;
        }

        public void setRecallTimeout(Duration recallTimeout) {
            this.recallTimeout = recallTimeout;
        }

        public String getMinioEndpoint() {
            return minioEndpoint;
        }

        public void setMinioEndpoint(String minioEndpoint) {
            this.minioEndpoint = minioEndpoint;
        }

        public String getMinioAccessKey() {
            return minioAccessKey;
        }

        public void setMinioAccessKey(String minioAccessKey) {
            this.minioAccessKey = minioAccessKey;
        }

        public String getMinioSecretKey() {
            return minioSecretKey;
        }

        public void setMinioSecretKey(String minioSecretKey) {
            this.minioSecretKey = minioSecretKey;
        }

        public String getMinioBucket() {
            return minioBucket;
        }

        public void setMinioBucket(String minioBucket) {
            this.minioBucket = minioBucket;
        }
    }

    public static class ChinaTravelKit {
        private String baseUrl = "http://localhost:8765";
        private Duration timeout = Duration.ofSeconds(20);

        public String getBaseUrl() {
            return baseUrl;
        }

        public void setBaseUrl(String baseUrl) {
            this.baseUrl = baseUrl;
        }

        public Duration getTimeout() {
            return timeout;
        }

        public void setTimeout(Duration timeout) {
            this.timeout = timeout;
        }
    }

    public static class Quota {
        private long defaultLimit = 1_000_000L;
        private List<String> unlimitedUserIds = new ArrayList<>();

        public long getDefaultLimit() {
            return defaultLimit;
        }

        public void setDefaultLimit(long defaultLimit) {
            this.defaultLimit = defaultLimit;
        }

        public List<String> getUnlimitedUserIds() {
            return unlimitedUserIds == null ? List.of() : unlimitedUserIds;
        }

        public void setUnlimitedUserIds(List<String> unlimitedUserIds) {
            this.unlimitedUserIds = unlimitedUserIds;
        }
    }

    public static class Search {
        private String provider = "deepseek";
        private String baseUrl = "https://api.deepseek.com";
        private String searchPath = "/v1/tools/search";
        private String fetchPath = "/v1/tools/fetch";
        private int maxResults = 5;
        private int maxSearchCalls = 3;
        private int maxFetchCalls = 3;
        private Duration timeout = Duration.ofSeconds(20);

        public String getProvider() {
            return provider;
        }

        public void setProvider(String provider) {
            this.provider = provider;
        }

        public String getBaseUrl() {
            return baseUrl;
        }

        public void setBaseUrl(String baseUrl) {
            this.baseUrl = baseUrl;
        }

        public String getSearchPath() {
            return searchPath;
        }

        public void setSearchPath(String searchPath) {
            this.searchPath = searchPath;
        }

        public String getFetchPath() {
            return fetchPath;
        }

        public void setFetchPath(String fetchPath) {
            this.fetchPath = fetchPath;
        }

        public int getMaxResults() {
            return maxResults;
        }

        public void setMaxResults(int maxResults) {
            this.maxResults = maxResults;
        }

        public int getMaxSearchCalls() {
            return maxSearchCalls;
        }

        public void setMaxSearchCalls(int maxSearchCalls) {
            this.maxSearchCalls = maxSearchCalls;
        }

        public int getMaxFetchCalls() {
            return maxFetchCalls;
        }

        public void setMaxFetchCalls(int maxFetchCalls) {
            this.maxFetchCalls = maxFetchCalls;
        }

        public Duration getTimeout() {
            return timeout;
        }

        public void setTimeout(Duration timeout) {
            this.timeout = timeout;
        }
    }

    public static class Agent {
        private String defaultModel = "deepseek-ai/DeepSeek-V4.1-Flash";
        private double temperature = 0.7;
        private int maxOutputTokens = 4096;
        private int maxToolCalls = 8;
        private int toolResultMaxChars = 8000;
        private String baseSystemPrompt = "你是智能出行助手。未开启对应能力时，不要声称能查询实时天气、路线或地点详情。";
        private Map<String, Mode> modes = new LinkedHashMap<>();

        public String getDefaultModel() {
            return defaultModel;
        }

        public void setDefaultModel(String defaultModel) {
            this.defaultModel = defaultModel;
        }

        public double getTemperature() {
            return temperature;
        }

        public void setTemperature(double temperature) {
            this.temperature = temperature;
        }

        public int getMaxOutputTokens() {
            return maxOutputTokens;
        }

        public void setMaxOutputTokens(int maxOutputTokens) {
            this.maxOutputTokens = maxOutputTokens;
        }

        public int getMaxToolCalls() {
            return maxToolCalls;
        }

        public void setMaxToolCalls(int maxToolCalls) {
            this.maxToolCalls = maxToolCalls;
        }

        public int getToolResultMaxChars() {
            return toolResultMaxChars;
        }

        public void setToolResultMaxChars(int toolResultMaxChars) {
            this.toolResultMaxChars = toolResultMaxChars;
        }

        public String getBaseSystemPrompt() {
            return baseSystemPrompt;
        }

        public void setBaseSystemPrompt(String baseSystemPrompt) {
            this.baseSystemPrompt = baseSystemPrompt;
        }

        public Map<String, Mode> getModes() {
            return modes == null ? Map.of() : modes;
        }

        public void setModes(Map<String, Mode> modes) {
            this.modes = modes;
        }
    }

    public static class Mode {
        private List<String> tools = new ArrayList<>();
        private boolean thinking;
        private String model = "";
        private String promptAppend = "";

        public List<String> getTools() {
            return tools == null ? List.of() : tools;
        }

        public void setTools(List<String> tools) {
            this.tools = tools;
        }

        public boolean isThinking() {
            return thinking;
        }

        public void setThinking(boolean thinking) {
            this.thinking = thinking;
        }

        public String getModel() {
            return model;
        }

        public void setModel(String model) {
            this.model = model;
        }

        public String getPromptAppend() {
            return promptAppend;
        }

        public void setPromptAppend(String promptAppend) {
            this.promptAppend = promptAppend;
        }
    }

    public static class Security {
        private int loginRateLimitPerMinute = 10;
        private int rotateRateLimitPerMinute = 2;
        private String allowedOrigins = "http://localhost:5173";
        private String rotateAllowedIps = "";
        private String jwtSecret = "dev-only-change-me-0123456789abcdef0123456789abcdef";
        private int jwtExpireHours = 168;

        public int getLoginRateLimitPerMinute() {
            return loginRateLimitPerMinute;
        }

        public void setLoginRateLimitPerMinute(int loginRateLimitPerMinute) {
            this.loginRateLimitPerMinute = loginRateLimitPerMinute;
        }

        public int getRotateRateLimitPerMinute() {
            return rotateRateLimitPerMinute;
        }

        public void setRotateRateLimitPerMinute(int rotateRateLimitPerMinute) {
            this.rotateRateLimitPerMinute = rotateRateLimitPerMinute;
        }

        public String getAllowedOrigins() {
            return allowedOrigins;
        }

        public void setAllowedOrigins(String allowedOrigins) {
            this.allowedOrigins = allowedOrigins;
        }

        public String getRotateAllowedIps() {
            return rotateAllowedIps;
        }

        public void setRotateAllowedIps(String rotateAllowedIps) {
            this.rotateAllowedIps = rotateAllowedIps;
        }

        public String getJwtSecret() {
            return jwtSecret;
        }

        public void setJwtSecret(String jwtSecret) {
            this.jwtSecret = jwtSecret;
        }

        public int getJwtExpireHours() {
            return jwtExpireHours;
        }

        public void setJwtExpireHours(int jwtExpireHours) {
            this.jwtExpireHours = jwtExpireHours;
        }
    }
}
