package com.smarttravel.auth.api;

import com.smarttravel.auth.application.AuthService;
import com.smarttravel.shared.security.ClientIpResolver;
import com.smarttravel.shared.security.CurrentUser;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/auth")
public class AuthController {

    private final AuthService authService;

    public AuthController(AuthService authService) {
        this.authService = authService;
    }

    @PostMapping("/login")
    public LoginResponse login(@Valid @RequestBody LoginRequest request, HttpServletRequest servletRequest) {
        return authService.login(request.userId(), request.secret(), ClientIpResolver.resolve(servletRequest));
    }

    @GetMapping("/me")
    public MeResponse me() {
        return authService.me(CurrentUser.requireUserId());
    }

    @PostMapping("/onboarding")
    public ResponseEntity<Void> completeOnboarding() {
        authService.completeOnboarding(CurrentUser.requireUserId());
        return ResponseEntity.noContent().build();
    }
}
