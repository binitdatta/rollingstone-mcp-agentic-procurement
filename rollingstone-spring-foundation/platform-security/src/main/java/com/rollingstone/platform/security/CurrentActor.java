package com.rollingstone.platform.security;

import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
public final class CurrentActor {
 private CurrentActor(){}
 public static String subject(){var a=SecurityContextHolder.getContext().getAuthentication();if(a instanceof JwtAuthenticationToken j && a.isAuthenticated())return j.getToken().getSubject();throw new IllegalStateException("Authenticated JWT required");}
}
