package com.smarttravel.auth.domain;

public interface UserAccountStore {

    void upsertLogin(String userId, String nickname);

    boolean onboardingSeen(String userId);

    void markOnboardingSeen(String userId);
}
