package com.rollingstone.platform.employee.scheduler;

import org.quartz.*;
import org.slf4j.LoggerFactory;

@DisallowConcurrentExecution
public class SchedulerProbeJob implements Job {
    @Override
    public void execute(JobExecutionContext context) {
        LoggerFactory.getLogger(SchedulerProbeJob.class).info(
            "PASS: PERSISTENT QUARTZ PROBE fired scheduledFor={} fireInstanceId={}",
            context.getScheduledFireTime(), context.getFireInstanceId());
    }
}
