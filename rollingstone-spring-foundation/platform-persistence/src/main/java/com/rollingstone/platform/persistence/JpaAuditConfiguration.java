package com.rollingstone.platform.persistence;

import org.springframework.context.annotation.Configuration;
import org.springframework.data.jpa.repository.config.EnableJpaAuditing;
@Configuration(proxyBeanMethods=false)
@EnableJpaAuditing(auditorAwareRef="platformAuditor")
public class JpaAuditConfiguration {}
