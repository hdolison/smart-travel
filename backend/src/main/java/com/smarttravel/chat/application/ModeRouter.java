package com.smarttravel.chat.application;

import com.smarttravel.chat.domain.ChatMode;
import com.smarttravel.chat.domain.port.ToolCatalogPort;
import com.smarttravel.config.AppProperties;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

@Component
public class ModeRouter {

    private static final List<ChatMode> PROMPT_ORDER = List.of(
            ChatMode.DEEP_THINKING, ChatMode.SMART_SEARCH, ChatMode.SMART_TRAVEL,
            ChatMode.EXPERT_TEAM, ChatMode.KNOWLEDGE);

    private final AppProperties properties;
    private final ToolCatalogPort toolCatalog;

    public ModeRouter(AppProperties properties, ToolCatalogPort toolCatalog) {
        this.properties = properties;
        this.toolCatalog = toolCatalog;
    }

    public ModePlan resolve(List<String> rawModes) {
        List<ChatMode> modes = parse(rawModes);
        if (modes.contains(ChatMode.KNOWLEDGE) && modes.contains(ChatMode.SMART_TRAVEL)) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR,
                    "知识库问答与智能出行不能同时开启");
        }
        if (modes.contains(ChatMode.KNOWLEDGE) && modes.contains(ChatMode.EXPERT_TEAM)) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR,
                    "知识库问答与多助手协作不能同时开启");
        }
        if (modes.contains(ChatMode.SMART_TRAVEL) && modes.contains(ChatMode.EXPERT_TEAM)) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR,
                    "智能出行与多助手协作不能同时开启");
        }
        if (modes.contains(ChatMode.KNOWLEDGE) && !properties.getKnowledge().isEnabled()) {
            throw new DomainException(ErrorCode.KNOWLEDGE_DISABLED, "知识库功能未开启");
        }
        Set<String> available = toolCatalog.availableToolNames();
        Set<String> toolNames = new LinkedHashSet<>();
        boolean thinking = false;
        String model = properties.getAgent().getDefaultModel();

        for (ChatMode mode : modes) {
            AppProperties.Mode config = properties.getAgent().getModes().get(mode.name());
            if (config == null) {
                continue;
            }
            toolNames.addAll(config.getTools());
            thinking = thinking || config.isThinking();
            if (mode == ChatMode.DEEP_THINKING && config.getModel() != null && !config.getModel().isBlank()) {
                model = config.getModel().trim();
            }
        }

        toolNames.retainAll(available);
        boolean searchFallback = modes.contains(ChatMode.SMART_SEARCH)
                && !available.contains("deepseek_web_search");
        boolean travelMode = modes.contains(ChatMode.SMART_TRAVEL)
                || modes.contains(ChatMode.EXPERT_TEAM);
        boolean travelKitAvailable = travelMode && available.contains("search_spots");
        boolean knowledgeAvailable = modes.contains(ChatMode.KNOWLEDGE)
                && available.contains("knowledge_search");

        String prompt = composePrompt(modes, travelKitAvailable);
        return new ModePlan(List.copyOf(modes), Set.copyOf(toolNames), thinking, model,
                prompt, searchFallback, travelKitAvailable, knowledgeAvailable);
    }

    private List<ChatMode> parse(List<String> rawModes) {
        if (rawModes == null || rawModes.isEmpty()) {
            return List.of();
        }
        EnumSet<ChatMode> modes = EnumSet.noneOf(ChatMode.class);
        for (String raw : rawModes) {
            ChatMode mode = ChatMode.from(raw)
                    .orElseThrow(() -> new DomainException(ErrorCode.VALIDATION_ERROR,
                            "未知能力模式: " + raw));
            modes.add(mode);
        }
        List<ChatMode> ordered = new ArrayList<>();
        for (ChatMode mode : ChatMode.values()) {
            if (modes.contains(mode)) {
                ordered.add(mode);
            }
        }
        return ordered;
    }

    private String composePrompt(List<ChatMode> modes, boolean travelKitAvailable) {
        StringBuilder prompt = new StringBuilder(properties.getAgent().getBaseSystemPrompt().trim());
        prompt.append("\n当前日期：").append(LocalDate.now()).append("。");
        prompt.append("\n只调用本轮提供的工具；工具不可用时明确说明并给出可行替代方案。");

        for (ChatMode mode : PROMPT_ORDER) {
            if (!modes.contains(mode)) {
                continue;
            }
            AppProperties.Mode config = properties.getAgent().getModes().get(mode.name());
            if (config != null && config.getPromptAppend() != null && !config.getPromptAppend().isBlank()) {
                prompt.append("\n\n[").append(mode.name()).append("]\n")
                        .append(config.getPromptAppend().trim());
            }
        }

        if (modes.contains(ChatMode.EXPERT_TEAM)) {
            AppProperties.Mode travelConfig = properties.getAgent().getModes().get(ChatMode.SMART_TRAVEL.name());
            if (travelConfig != null && travelConfig.getPromptAppend() != null
                    && !travelConfig.getPromptAppend().isBlank()) {
                prompt.append("\n\n[").append(ChatMode.SMART_TRAVEL.name()).append("]\n")
                        .append(travelConfig.getPromptAppend().trim());
            }
        }

        if (modes.contains(ChatMode.SMART_TRAVEL) || modes.contains(ChatMode.EXPERT_TEAM)) {
            if (travelKitAvailable) {
                prompt.append("\nchina-travel-kit 是 alpha 数据，只覆盖 8 个城市；票价为 null 时不要猜测。");
            } else {
                prompt.append("\nchina-travel-kit 当前不可用：不要编造景点/门票数据，改用联网搜索或高德地点检索并说明限制。");
            }
            if (modes.contains(ChatMode.SMART_SEARCH)) {
                prompt.append("\n工具未返回具体票价/报价时，可先调用 deepseek_web_search 查询价格；"
                        + "仍无结果要明确说明未获取到报价，不要估算。");
            } else {
                prompt.append("\n工具未返回具体票价/报价时，明确说明未获取到报价，"
                        + "并提示用户开启「智能搜索」可查询价格或预算信息。");
            }
        }
        if (modes.isEmpty()) {
            prompt.append("\n本轮未开启任何能力：不要声称能查询实时天气、路线、景点门票或联网信息。");
        }
        return prompt.toString();
    }
}
