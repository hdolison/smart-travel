package com.smarttravel.auth.infrastructure;

import com.smarttravel.auth.domain.UserAccountStore;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;

@Component
public class MyBatisUserAccountStore implements UserAccountStore {

    private final UserAccountMapper mapper;

    public MyBatisUserAccountStore(UserAccountMapper mapper) {
        this.mapper = mapper;
    }

    @Override
    public void upsertLogin(String userId, String nickname) {
        mapper.upsertLogin(userId, nickname, LocalDateTime.now());
    }

    @Override
    public boolean onboardingSeen(String userId) {
        Integer value = mapper.selectOnboardingSeen(userId);
        return value != null && value != 0;
    }

    @Override
    public void markOnboardingSeen(String userId) {
        mapper.markOnboardingSeen(userId);
    }
}
