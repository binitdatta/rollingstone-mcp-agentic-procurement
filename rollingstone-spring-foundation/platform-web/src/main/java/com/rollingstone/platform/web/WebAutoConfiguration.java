package com.rollingstone.platform.web;

import org.springframework.boot.autoconfigure.AutoConfiguration; import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean; import org.springframework.core.Ordered;
import io.swagger.v3.oas.models.OpenAPI; import io.swagger.v3.oas.models.Components; import io.swagger.v3.oas.models.security.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
@AutoConfiguration
public class WebAutoConfiguration {
 @Bean FilterRegistrationBean<CorrelationFilter> correlationFilter(){var r=new FilterRegistrationBean<>(new CorrelationFilter());r.setOrder(Ordered.HIGHEST_PRECEDENCE+10);return r;}
 @Bean @ConditionalOnMissingBean ApiErrors apiErrors(){return new ApiErrors();}
 @Bean @ConditionalOnMissingBean OpenAPI platformOpenApi(){return new OpenAPI().components(new Components().addSecuritySchemes("bearer",new SecurityScheme().type(SecurityScheme.Type.HTTP).scheme("bearer").bearerFormat("JWT"))).addSecurityItem(new SecurityRequirement().addList("bearer"));}
}
