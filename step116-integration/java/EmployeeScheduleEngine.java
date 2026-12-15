package com.rollingstone.platform.employee.scheduler;

import java.sql.Timestamp;
import java.time.Instant;
import java.time.ZoneId;
import java.util.*;
import javax.sql.DataSource;
import org.quartz.*;
import org.quartz.impl.matchers.GroupMatcher;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.ApplicationContext;
import org.springframework.context.annotation.Profile;
import org.springframework.context.event.EventListener;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

@Component
@Profile("quartz")
@EnableScheduling
public class EmployeeScheduleEngine {
    private static final Logger LOG = LoggerFactory.getLogger(EmployeeScheduleEngine.class);
    private static final String GROUP = "employee-pilot";
    private static final String ELIGIBLE = """
        FROM execution_schedule s
        JOIN employee_responsibility a ON a.id=s.assignment_id
        JOIN responsibility_definition r ON r.id=a.responsibility_id
        JOIN ai_employee e ON e.id=a.employee_id
        JOIN employee_execution_limit l ON l.employee_id=e.id
        WHERE e.status='ACTIVE' AND e.automation_enabled=1
          AND r.enabled=1 AND a.enabled=1 AND s.enabled=1
          AND ((r.execution_mode='OBSERVE' AND r.handler_key='live_replenishment')
            OR (r.execution_mode='TRANSACT' AND r.handler_key='autonomous_purchase'))
          AND l.max_tool_calls>=1 AND e.employee_code='AI-EMP-001'
          AND (r.handler_key<>'autonomous_purchase' OR NOT EXISTS (SELECT 1 FROM execution_run prev WHERE prev.assignment_id=a.id AND prev.status='FAILED'))
        """;
    private final Scheduler scheduler;
    private final JdbcTemplate jdbc;
    private final TransactionTemplate tx;
    private final ApplicationContext app;
    private final boolean dispatchEnabled;
    private final boolean probeEnabled;
    private volatile boolean ready;

    public EmployeeScheduleEngine(Scheduler scheduler, JdbcTemplate jdbc, DataSource dataSource,
            ApplicationContext app,
            @Value("${rollingstone.employee.dispatch-enabled:false}") boolean dispatchEnabled,
            @Value("${rollingstone.employee.probe-enabled:false}") boolean probeEnabled) {
        this.scheduler=scheduler; this.jdbc=jdbc; this.app=app;
        this.tx=new TransactionTemplate(new DataSourceTransactionManager(dataSource));
        this.dispatchEnabled=dispatchEnabled; this.probeEnabled=probeEnabled;
        String database=jdbc.queryForObject("SELECT DATABASE()",String.class);
        if(database==null || !database.matches("employee_step116_test_[0-9a-f]{10}"))
            throw new IllegalStateException("Step 116 pilot scheduler requires its isolated database");
    }

    @EventListener(ApplicationReadyEvent.class)
    public synchronized void start() throws SchedulerException {
        scheduler.getContext().put("applicationContext", app);
        reconcile();
        JobKey probe = JobKey.jobKey("jdbc-probe", "infrastructure");
        if (probeEnabled) {
            if (!scheduler.checkExists(probe)) {
                JobDetail job = JobBuilder.newJob(SchedulerProbeJob.class).withIdentity(probe).build();
                Trigger trigger = TriggerBuilder.newTrigger().withIdentity("jdbc-probe", "infrastructure")
                    .startNow().withSchedule(SimpleScheduleBuilder.simpleSchedule().withIntervalInSeconds(60)
                        .repeatForever().withMisfireHandlingInstructionNextWithRemainingCount()).build();
                scheduler.scheduleJob(job, trigger);
            }
        } else if (scheduler.checkExists(probe)) {
            scheduler.deleteJob(probe);
        }
        if (probeEnabled || dispatchEnabled) scheduler.start();
        ready=true;
        LOG.info("Employee scheduler ready: dispatchEnabled={} probeEnabled={}", dispatchEnabled, probeEnabled);
    }

    @Scheduled(fixedDelay=30000)
    public synchronized void refresh() throws SchedulerException {
        if (ready) reconcile();
    }

    private void reconcile() throws SchedulerException {
        Set<JobKey> desired = new HashSet<>();
        if (dispatchEnabled) {
            for (Map<String,Object> row : jdbc.queryForList("SELECT s.id,s.schedule_type,s.interval_seconds,s.cron_expression,s.time_zone,s.misfire_policy " + ELIGIBLE)) {
                String id = row.get("id").toString();
                JobKey key = JobKey.jobKey(id,GROUP);
                TriggerKey triggerKey = TriggerKey.triggerKey(id,GROUP);
                String signature = row.toString();
                Trigger previous = scheduler.getTrigger(triggerKey);
                desired.add(key);
                if (previous != null && signature.equals(previous.getJobDataMap().getString("signature"))) continue;
                ScheduleBuilder<?> schedule;
                boolean fireOnce = "FIRE_ONCE".equals(row.get("misfire_policy"));
                if ("INTERVAL".equals(row.get("schedule_type"))) {
                    SimpleScheduleBuilder simple = SimpleScheduleBuilder.simpleSchedule()
                        .withIntervalInSeconds(((Number) row.get("interval_seconds")).intValue()).repeatForever();
                    schedule = fireOnce ? simple.withMisfireHandlingInstructionNowWithRemainingCount()
                        : simple.withMisfireHandlingInstructionNextWithRemainingCount();
                } else {
                    CronScheduleBuilder cron = CronScheduleBuilder.cronSchedule((String)row.get("cron_expression"))
                        .inTimeZone(TimeZone.getTimeZone(ZoneId.of((String)row.get("time_zone"))));
                    schedule = fireOnce ? cron.withMisfireHandlingInstructionFireAndProceed() : cron.withMisfireHandlingInstructionDoNothing();
                }
                Trigger trigger = TriggerBuilder.newTrigger().withIdentity(triggerKey).forJob(key)
                    .usingJobData("signature",signature).startNow().withSchedule(schedule).build();
                if (scheduler.checkExists(key)) {
                    if (previous != null) scheduler.rescheduleJob(triggerKey,trigger);
                    else scheduler.scheduleJob(trigger);
                } else {
                    JobDetail job = JobBuilder.newJob(EmployeeResponsibilityJob.class).withIdentity(key)
                        .usingJobData("scheduleId",id).build();
                    scheduler.scheduleJob(job,trigger);
                }
            }
        }
        for (JobKey key : scheduler.getJobKeys(GroupMatcher.jobGroupEquals(GROUP))) {
            if (!desired.contains(key)) scheduler.deleteJob(key);
        }
    }

    // Queue only. No external calls; pilot worker performs isolated operations.
    public synchronized void enqueue(long scheduleId, Instant scheduledFor) {
        if (!dispatchEnabled) return;
        String run = UUID.randomUUID().toString();
        String correlation = "alex-scheduled-" + run;
        String idem = "schedule:" + scheduleId + ":" + scheduledFor.toEpochMilli();
        try {
            tx.executeWithoutResult(status -> {
                int count = jdbc.update("""
                    INSERT INTO execution_run(run_code,assignment_id,schedule_id,trigger_type,scheduled_for,idempotency_key,correlation_id,status)
                    SELECT ?,a.id,s.id,'SCHEDULED',?,?,?,'QUEUED'
                    """ + ELIGIBLE + """
                    AND s.id=? AND (SELECT COUNT(*) FROM execution_run x
                      JOIN employee_responsibility xa ON xa.id=x.assignment_id
                      WHERE xa.employee_id=e.id AND x.created_at>=UTC_DATE()) < l.max_daily_runs
                    """, run,Timestamp.from(scheduledFor),idem,correlation,scheduleId);
                if (count==0) return;
                jdbc.update("""
                    INSERT INTO employee_outbox(event_code,run_id,event_type,aggregate_ref,payload)
                    SELECT ?,id,'EMPLOYEE_RUN_QUEUED',run_code,JSON_OBJECT('runCode',run_code,'correlationId',correlation_id)
                    FROM execution_run WHERE run_code=?
                    """,UUID.randomUUID().toString(),run);
                LOG.info("Queued employee run {} correlation={}",run,correlation);
            });
        } catch (DuplicateKeyException ex) {
            LOG.info("Duplicate or already-active scheduled run skipped: {}",idem);
        }
    }
}
