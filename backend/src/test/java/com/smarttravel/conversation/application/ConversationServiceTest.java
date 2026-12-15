package com.smarttravel.conversation.application;

import com.smarttravel.conversation.domain.ConversationGroupRecord;
import com.smarttravel.conversation.domain.ConversationRecord;
import com.smarttravel.conversation.domain.ConversationStore;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class ConversationServiceTest {

    private ConversationStore store;
    private ConversationService service;

    @BeforeEach
    void setUp() {
        store = mock(ConversationStore.class);
        service = new ConversationService(store);
    }

    @Test
    void createsGroupWithTrimmedNameAndRejectsDuplicate() {
        ConversationGroupRecord created = new ConversationGroupRecord(7L, "u1", "周末出行", LocalDateTime.now());
        when(store.findGroupByName("u1", "周末出行")).thenReturn(Optional.empty());
        when(store.createGroup("u1", "周末出行")).thenReturn(created);

        assertThat(service.createGroup("u1", "  周末出行  ").name()).isEqualTo("周末出行");

        when(store.findGroupByName("u1", "周末出行")).thenReturn(Optional.of(created));
        assertThatThrownBy(() -> service.createGroup("u1", "周末出行"))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.CONFLICT);
    }

    @Test
    void rejectsBlankOrOversizedNames() {
        assertThatThrownBy(() -> service.createGroup("u1", "   "))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.VALIDATION_ERROR);
        assertThatThrownBy(() -> service.createGroup("u1", "x".repeat(31)))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.VALIDATION_ERROR);

        ConversationRecord record = conversation(1L, "旧标题", null);
        when(store.findOwned(1L, "u1")).thenReturn(Optional.of(record));
        assertThatThrownBy(() -> service.renameConversation(1L, "u1", " "))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.VALIDATION_ERROR);
        assertThatThrownBy(() -> service.renameConversation(1L, "u1", "x".repeat(61)))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.VALIDATION_ERROR);
        verify(store, never()).updateTitle(anyLong(), anyString(), anyString());
    }

    @Test
    void renamesConversationWithTrimmedTitle() {
        ConversationRecord before = conversation(1L, "旧标题", null);
        ConversationRecord after = conversation(1L, "长沙五日游", null);
        when(store.findOwned(1L, "u1")).thenReturn(Optional.of(before), Optional.of(after));

        ConversationRecord result = service.renameConversation(1L, "u1", "  长沙五日游 ");

        assertThat(result.title()).isEqualTo("长沙五日游");
        verify(store).updateTitle(1L, "u1", "长沙五日游");
    }

    @Test
    void renameGroupAllowsOwnNameAndRejectsOtherDuplicate() {
        ConversationGroupRecord group = new ConversationGroupRecord(7L, "u1", "周末出行", LocalDateTime.now());
        ConversationGroupRecord other = new ConversationGroupRecord(8L, "u1", "出差", LocalDateTime.now());
        when(store.findGroupOwned(7L, "u1")).thenReturn(Optional.of(group));

        when(store.findGroupByName("u1", "周末出行")).thenReturn(Optional.of(group));
        when(store.renameGroup(7L, "u1", "周末出行")).thenReturn(Optional.of(group));
        assertThat(service.renameGroup(7L, "u1", "周末出行").name()).isEqualTo("周末出行");

        when(store.findGroupByName("u1", "出差")).thenReturn(Optional.of(other));
        assertThatThrownBy(() -> service.renameGroup(7L, "u1", "出差"))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.CONFLICT);
    }

    @Test
    void deleteGroupRequiresOwnershipAndClearsMembers() {
        when(store.findGroupOwned(9L, "u1")).thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.deleteGroup(9L, "u1"))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.NOT_FOUND);
        verify(store, never()).clearGroupMembers(anyLong(), anyString());
        verify(store, never()).deleteGroup(anyLong(), anyString());

        ConversationGroupRecord group = new ConversationGroupRecord(7L, "u1", "周末出行", LocalDateTime.now());
        when(store.findGroupOwned(7L, "u1")).thenReturn(Optional.of(group));
        service.deleteGroup(7L, "u1");
        verify(store).clearGroupMembers(7L, "u1");
        verify(store).deleteGroup(7L, "u1");
    }

    @Test
    void moveConversationValidatesTargetGroupOwnership() {
        ConversationRecord record = conversation(1L, "杭州", null);
        when(store.findOwned(1L, "u1")).thenReturn(Optional.of(record));
        when(store.findGroupOwned(5L, "u1")).thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.moveConversation(1L, "u1", 5L))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.NOT_FOUND);
        verify(store, never()).updateGroup(anyLong(), anyString(), anyLong());

        ConversationRecord moved = conversation(1L, "杭州", null);
        when(store.findOwned(1L, "u1")).thenReturn(Optional.of(record), Optional.of(moved));
        service.moveConversation(1L, "u1", null);
        verify(store).updateGroup(1L, "u1", null);
        verify(store, never()).findGroupOwned(null, "u1");
    }

    private static ConversationRecord conversation(Long id, String title, Long groupId) {
        return new ConversationRecord(id, "u1", title, List.of(), null, null, null, groupId,
                LocalDateTime.now());
    }
}
