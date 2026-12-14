package com.rollingstone.platform.security;

import com.rollingstone.platform.web.CorrelationFilter;
import com.fasterxml.jackson.databind.ObjectMapper; import jakarta.servlet.http.*; import java.io.IOException;
import org.springframework.boot.autoconfigure.AutoConfiguration; import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
import org.springframework.context.annotation.Bean; import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity; import org.springframework.security.config.annotation.method.configuration.EnableMethodSecurity;
import org.springframework.security.config.http.SessionCreationPolicy; import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationConverter;
import org.springframework.security.oauth2.server.resource.web.BearerTokenAuthenticationEntryPoint;
import org.springframework.security.oauth2.server.resource.web.access.BearerTokenAccessDeniedHandler;
import org.springframework.core.env.Environment; import org.springframework.util.StringUtils;
@AutoConfiguration
@EnableWebSecurity @EnableMethodSecurity
public class SecurityAutoConfiguration {
 @Bean @ConditionalOnMissingBean SecurityFilterChain platformChain(HttpSecurity http,ObjectMapper mapper,Environment env) throws Exception {
  if(!StringUtils.hasText(env.getProperty("spring.security.oauth2.resourceserver.jwt.issuer-uri")) || !StringUtils.hasText(env.getProperty("spring.security.oauth2.resourceserver.jwt.audiences[0]")))throw new IllegalStateException("Configure JWT issuer-uri and audiences[0]");
  var converter=new JwtAuthenticationConverter();converter.setJwtGrantedAuthoritiesConverter(new RealmAuthorities());
  var entry=new BearerTokenAuthenticationEntryPoint();var denied=new BearerTokenAccessDeniedHandler();
  org.springframework.security.web.AuthenticationEntryPoint e=(req,res,ex)->{entry.commence(req,res,ex);problem(mapper,req,res,401,"Unauthorized");};
  org.springframework.security.web.access.AccessDeniedHandler d=(req,res,ex)->{denied.handle(req,res,ex);problem(mapper,req,res,403,"Forbidden");};
  http.csrf(c->c.disable()).sessionManagement(s->s.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
   .authorizeHttpRequests(a->a.requestMatchers("/actuator/health","/actuator/health/liveness","/actuator/health/readiness").permitAll()
    .requestMatchers("/actuator/prometheus","/actuator/info").hasAuthority("ROLE_platform.monitor").requestMatchers("/actuator/**").denyAll().requestMatchers("/v3/api-docs/**","/swagger-ui/**","/swagger-ui.html").authenticated().anyRequest().authenticated())
   .exceptionHandling(x->x.authenticationEntryPoint(e).accessDeniedHandler(d))
   .oauth2ResourceServer(o->o.jwt(j->j.jwtAuthenticationConverter(converter)).authenticationEntryPoint(e).accessDeniedHandler(d));
  return http.build();
 }
 private void problem(ObjectMapper mapper,HttpServletRequest req,HttpServletResponse res,int status,String title)throws IOException{
  res.setStatus(status);res.setContentType("application/problem+json");var body=new java.util.LinkedHashMap<String,Object>();body.put("type","about:blank");body.put("title",title);body.put("status",status);body.put("correlationId",CorrelationFilter.id(req));mapper.writeValue(res.getOutputStream(),body);
 }
}
