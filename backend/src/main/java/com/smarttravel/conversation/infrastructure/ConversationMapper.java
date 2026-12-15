package com.smarttravel.conversation.infrastructure;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Select;

@Mapper
public interface ConversationMapper extends BaseMapper<ConversationEntity> {

    @Select("SELECT COALESCE(MAX(seq), 0) + 1 FROM chat_message WHERE conversation_id = #{conversationId}")
    int nextSeq(Long conversationId);
}
