package com.smarttravel.auth.infrastructure;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;
import org.apache.ibatis.annotations.Update;

import java.time.LocalDateTime;

@Mapper
public interface UserAccountMapper extends BaseMapper<UserAccountEntity> {

    @Insert("""
            INSERT INTO user_account(user_id, nickname, status, created_at, last_login_at)
            VALUES(#{userId}, #{nickname}, 1, #{now}, #{now})
            ON DUPLICATE KEY UPDATE
              nickname = COALESCE(#{nickname}, nickname),
              last_login_at = #{now}
            """)
    int upsertLogin(@Param("userId") String userId,
                    @Param("nickname") String nickname,
                    @Param("now") LocalDateTime now);

    @Select("SELECT onboarding_seen FROM user_account WHERE user_id = #{userId}")
    Integer selectOnboardingSeen(@Param("userId") String userId);

    @Update("UPDATE user_account SET onboarding_seen = 1 WHERE user_id = #{userId}")
    int markOnboardingSeen(@Param("userId") String userId);
}
