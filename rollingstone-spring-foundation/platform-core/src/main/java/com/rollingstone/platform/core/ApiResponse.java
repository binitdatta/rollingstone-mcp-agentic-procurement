package com.rollingstone.platform.core;

import java.time.Instant;
public record ApiResponse<T>(boolean success, T data, Instant timestamp, String correlationId) {
 public static <T> ApiResponse<T> ok(T data,String id){return new ApiResponse<>(true,data,Instant.now(),id);}
}
