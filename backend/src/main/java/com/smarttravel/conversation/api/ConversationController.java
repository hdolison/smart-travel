package com.smarttravel.conversation.api;

import com.smarttravel.conversation.application.ConversationService;
import com.smarttravel.conversation.domain.ConversationGroupRecord;
import com.smarttravel.conversation.domain.ConversationRecord;
import com.smarttravel.conversation.domain.MessageRecord;
import com.smarttravel.shared.api.PageResponse;
import com.smarttravel.shared.security.CurrentUser;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/v1/conversations")
public class ConversationController {

    private final ConversationService conversationService;

    public ConversationController(ConversationService conversationService) {
        this.conversationService = conversationService;
    }

    @GetMapping
    public PageResponse<ConversationSummary> list(@RequestParam(defaultValue = "1") int page,
                                                  @RequestParam(defaultValue = "20") int size) {
        PageResponse<ConversationRecord> result =
                conversationService.list(CurrentUser.requireUserId(), page, size);
        return PageResponse.of(result.page(), result.size(), result.total(), result.items().stream()
                .map(ConversationController::toSummary)
                .toList());
    }

    @GetMapping("/{id}/messages")
    public PageResponse<MessageDto> messages(@PathVariable Long id,
                                             @RequestParam(defaultValue = "1") int page,
                                             @RequestParam(defaultValue = "50") int size) {
        PageResponse<MessageRecord> result =
                conversationService.messages(id, CurrentUser.requireUserId(), page, size);
        return PageResponse.of(result.page(), result.size(), result.total(), result.items().stream()
                .map(ConversationController::toDto)
                .toList());
    }

    @DeleteMapping("/{id}")
    public void delete(@PathVariable Long id) {
        conversationService.delete(id, CurrentUser.requireUserId());
    }

    @PatchMapping("/{id}/title")
    public ConversationSummary rename(@PathVariable Long id,
                                      @Valid @RequestBody RenameConversationRequest request) {
        ConversationRecord record = conversationService.renameConversation(
                id, CurrentUser.requireUserId(), request.title());
        return toSummary(record);
    }

    @PatchMapping("/{id}/group")
    public ConversationSummary move(@PathVariable Long id,
                                    @RequestBody MoveConversationRequest request) {
        ConversationRecord record = conversationService.moveConversation(
                id, CurrentUser.requireUserId(), request.groupId());
        return toSummary(record);
    }

    @GetMapping("/groups")
    public List<ConversationGroupDto> groups() {
        return conversationService.listGroups(CurrentUser.requireUserId()).stream()
                .map(ConversationController::toDto)
                .toList();
    }

    @PostMapping("/groups")
    public ConversationGroupDto createGroup(@Valid @RequestBody GroupNameRequest request) {
        return toDto(conversationService.createGroup(CurrentUser.requireUserId(), request.name()));
    }

    @PatchMapping("/groups/{groupId}")
    public ConversationGroupDto renameGroup(@PathVariable Long groupId,
                                            @Valid @RequestBody GroupNameRequest request) {
        return toDto(conversationService.renameGroup(groupId, CurrentUser.requireUserId(), request.name()));
    }

    @DeleteMapping("/groups/{groupId}")
    public void deleteGroup(@PathVariable Long groupId) {
        conversationService.deleteGroup(groupId, CurrentUser.requireUserId());
    }

    private static ConversationSummary toSummary(ConversationRecord record) {
        return new ConversationSummary(record.id(), record.title(), record.modes(), record.groupId(),
                record.updatedAt());
    }

    private static ConversationGroupDto toDto(ConversationGroupRecord record) {
        return new ConversationGroupDto(record.id(), record.name(), record.createdAt());
    }

    private static MessageDto toDto(MessageRecord record) {
        return new MessageDto(record.id(), record.seq(), record.role(), record.content(),
                record.thinking(), record.modes(), record.toolCalls(), record.citations(), record.totalTokens(),
                record.status(), record.createdAt());
    }
}
