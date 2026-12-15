package com.smarttravel.shared.error;

public class DomainException extends RuntimeException {

    private final ErrorCode errorCode;

    public DomainException(ErrorCode errorCode) {
        this(errorCode, errorCode.title(), null);
    }

    public DomainException(ErrorCode errorCode, String detail) {
        this(errorCode, detail, null);
    }

    public DomainException(ErrorCode errorCode, String detail, Throwable cause) {
        super(detail, cause);
        this.errorCode = errorCode;
    }

    public ErrorCode errorCode() {
        return errorCode;
    }
}
