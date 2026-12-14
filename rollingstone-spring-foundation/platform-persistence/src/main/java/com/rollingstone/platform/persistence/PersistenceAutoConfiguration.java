package com.rollingstone.platform.persistence;

import com.rollingstone.platform.security.CurrentActor;

import org.springframework.boot.autoconfigure.AutoConfiguration;
import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
import org.springframework.context.annotation.Bean;
import org.springframework.data.domain.AuditorAware;

import java.util.Optional;

@AutoConfiguration
public class PersistenceAutoConfiguration {

 @Bean
 @ConditionalOnMissingBean
 public AuditorAware<String> platformAuditor() {

  return () -> {
   try {
    return Optional.ofNullable(CurrentActor.subject());
   } catch (IllegalStateException ex) {
    return Optional.empty();
   }
  };
 }
}