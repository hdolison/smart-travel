package com.smarttravel.auth.api;

import com.smarttravel.auth.application.AuthService;
import com.smarttravel.shared.security.ClientIpResolver;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/internal/access-key")
public class KeyRotationController {

    private final AuthService authService;

    public KeyRotationController(AuthService authService) {
        this.authService = authService;
    }

    @PostMapping("/rotate")
    public RotateKeyResponse rotate(@Valid @RequestBody RotateKeyRequest requestBody,
                                    HttpServletRequest request) {
        return authService.rotate(requestBody.accessKey(), ClientIpResolver.resolve(request));
    }
}
