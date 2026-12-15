package com.smarttravel.chat.infrastructure;

import java.net.InetAddress;
import java.net.URI;
import java.net.UnknownHostException;

final class UrlSafety {

    private UrlSafety() {
    }

    static String validate(String rawUrl) {
        try {
            URI uri = URI.create(rawUrl);
            String scheme = uri.getScheme();
            if (scheme == null || !(scheme.equalsIgnoreCase("http") || scheme.equalsIgnoreCase("https"))) {
                return "只允许 http/https 链接";
            }
            if (uri.getUserInfo() != null) {
                return "链接不能包含用户名或密码";
            }
            String host = uri.getHost();
            if (host == null || host.isBlank()) {
                return "链接缺少 host";
            }
            if (host.equalsIgnoreCase("localhost") || host.endsWith(".localhost")) {
                return "不允许访问本机地址";
            }
            InetAddress address = InetAddress.getByName(host);
            if (address.isAnyLocalAddress() || address.isLoopbackAddress()
                    || address.isLinkLocalAddress() || address.isSiteLocalAddress()) {
                return "不允许访问内网地址";
            }
            return null;
        } catch (IllegalArgumentException | UnknownHostException ex) {
            return "链接格式不正确或无法解析";
        }
    }
}
