package com.rollingstone.platform.employee.scheduler;

import org.quartz.*;
import org.springframework.context.ApplicationContext;

@DisallowConcurrentExecution
public class EmployeeResponsibilityJob implements Job {
    @Override
    public void execute(JobExecutionContext context) throws JobExecutionException {
        try {
            ApplicationContext app = (ApplicationContext) context.getScheduler().getContext().get("applicationContext");
            app.getBean(EmployeeScheduleEngine.class).enqueue(
                Long.parseLong(context.getMergedJobDataMap().getString("scheduleId")),
                context.getScheduledFireTime().toInstant());
        } catch (Exception ex) {
            throw new JobExecutionException(ex, false);
        }
    }
}
