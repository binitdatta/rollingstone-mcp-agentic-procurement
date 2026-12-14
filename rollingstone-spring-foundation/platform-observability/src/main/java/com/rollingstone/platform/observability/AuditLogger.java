package com.rollingstone.platform.observability;

import org.slf4j.LoggerFactory;
import java.util.regex.Pattern;
public final class AuditLogger {
 private static final org.slf4j.Logger LOG=LoggerFactory.getLogger("rollingstone.business.audit");
 private static final Pattern SAFE=Pattern.compile("[A-Za-z0-9._:-]{1,128}");
 private AuditLogger(){}
 public static void event(String action,String subject,String resource,String outcome){LOG.info("action={} subject={} resource={} outcome={}",safe(action),safe(subject),safe(resource),safe(outcome));}
 private static String safe(String s){return s!=null&&SAFE.matcher(s).matches()?s:"REDACTED";}
}
