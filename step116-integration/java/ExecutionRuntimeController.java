package com.rollingstone.platform.employee.runtime;

import com.fasterxml.jackson.databind.JsonNode;
import com.rollingstone.platform.core.ApiResponse;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.web.CorrelationFilter;
import com.rollingstone.platform.observability.AuditLogger;
import jakarta.servlet.http.HttpServletRequest;
import java.util.*;
import javax.sql.DataSource;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
@Profile("quartz")
@RequestMapping("/api/v1/employee-runtime")
@PreAuthorize("hasAuthority('ROLE_ai-employee.execute')")
public class ExecutionRuntimeController {
    private final JdbcTemplate jdbc;
    private final TransactionTemplate tx;
    private final boolean enabled;
    private final String client;
    private final String subject;
    private static final String JOINS = """
        FROM execution_run x JOIN employee_responsibility a ON a.id=x.assignment_id
        JOIN ai_employee e ON e.id=a.employee_id
        JOIN responsibility_definition r ON r.id=a.responsibility_id
        JOIN execution_schedule s ON s.id=x.schedule_id AND s.assignment_id=a.id
        JOIN employee_execution_limit l ON l.employee_id=e.id
        WHERE e.employee_code='AI-EMP-001' AND ((r.handler_key='live_replenishment' AND r.execution_mode='OBSERVE') OR (r.handler_key='autonomous_purchase' AND r.execution_mode='TRANSACT'))
        """;
    private static final String ENABLED = " AND e.status='ACTIVE' AND e.automation_enabled=1 AND a.enabled=1 AND r.enabled=1 AND s.enabled=1 AND l.max_tool_calls>=1 AND (r.handler_key<>'autonomous_purchase' OR NOT EXISTS (SELECT 1 FROM execution_run prev WHERE prev.assignment_id=a.id AND prev.status='FAILED')) ";
    public ExecutionRuntimeController(JdbcTemplate jdbc, DataSource ds,
           @Value("${rollingstone.employee.dispatch-enabled:false}") boolean enabled,
           @Value("${rollingstone.employee.pilot-client:}") String client,
           @Value("${rollingstone.employee.pilot-subject:}") String subject) {
        this.jdbc=jdbc; this.tx=new TransactionTemplate(new DataSourceTransactionManager(ds)); this.enabled=enabled; this.client=client; this.subject=subject;
        String database=jdbc.queryForObject("SELECT DATABASE()",String.class);
        if(database==null || !database.matches("employee_step116_test_[0-9a-f]{10}") ||
            !client.matches("step116-runtime-[0-9a-f]{10}") || subject.isBlank())
            throw new IllegalStateException("Pilot runtime requires isolated database and dedicated identity");
    }
    private void actor(Jwt jwt) {
        if(jwt==null || !client.equals(jwt.getClaimAsString("azp")) || !subject.equals(jwt.getSubject()))
            throw new org.springframework.security.access.AccessDeniedException("Pilot actor denied");
    }
    private static BusinessException conflict() { return new BusinessException(BusinessException.Kind.CONFLICT,"Execution not available or lease expired"); }
    @PostMapping("/claim")
    public ApiResponse<?> claim(@AuthenticationPrincipal Jwt jwt,HttpServletRequest req) {
        actor(jwt);
        Map<String,Object> result=tx.execute(st -> {
            // Expired runs are failed. Never automatically replay an uncertain purchasing occurrence.
            jdbc.update("""
                UPDATE execution_run x JOIN employee_responsibility a ON a.id=x.assignment_id
                JOIN ai_employee e ON e.id=a.employee_id JOIN responsibility_definition r ON r.id=a.responsibility_id
                SET x.status='FAILED',x.finished_at=UTC_TIMESTAMP(6),x.error_code='LEASE_EXPIRED',
                    x.lease_owner=NULL,x.lease_expires_at=NULL,x.version=x.version+1
                WHERE e.employee_code='AI-EMP-001' AND r.handler_key IN ('live_replenishment','autonomous_purchase')
                  AND x.status='RUNNING' AND x.lease_expires_at<=UTC_TIMESTAMP(6)
                """);
            if (!enabled) return Map.of();
            var rows=jdbc.queryForList("SELECT x.id,x.run_code,x.correlation_id,x.fencing_token,a.max_runtime_seconds,r.responsibility_code " + JOINS + ENABLED +
                " AND x.status='QUEUED' AND x.attempt_count<a.max_attempts AND EXISTS (SELECT 1 FROM employee_outbox o WHERE o.run_id=x.id AND o.event_type='EMPLOYEE_RUN_QUEUED' AND o.status='PENDING' AND o.available_at<=UTC_TIMESTAMP(6)) ORDER BY x.created_at,x.id LIMIT 1 FOR UPDATE OF x SKIP LOCKED");
            if(rows.isEmpty()) return Map.of();
            var row=rows.getFirst(); long id=((Number)row.get("id")).longValue();
            int seconds=Math.min(240,((Number)row.get("max_runtime_seconds")).intValue());
            if(jdbc.update("UPDATE execution_run SET status='RUNNING',started_at=UTC_TIMESTAMP(6),lease_owner=?,lease_expires_at=TIMESTAMPADD(SECOND,?,UTC_TIMESTAMP(6)),attempt_count=attempt_count+1,fencing_token=fencing_token+1,version=version+1 WHERE id=? AND status='QUEUED'",jwt.getSubject(),seconds,id)!=1) throw conflict();
            if(jdbc.update("UPDATE employee_outbox SET status='PUBLISHED',published_at=UTC_TIMESTAMP(6),attempts=attempts+1 WHERE run_id=? AND event_type='EMPLOYEE_RUN_QUEUED' AND status='PENDING'",id)!=1) throw conflict();
            String code=row.get("run_code").toString();
            AuditLogger.event("employee-runtime.claim",jwt.getSubject(),code,"SUCCESS");
            return Map.of("runCode",code,"correlationId",row.get("correlation_id"),"fencingToken",((Number)row.get("fencing_token")).longValue()+1,"leaseSeconds",seconds,"responsibility",row.get("responsibility_code"));
        });
        return ApiResponse.ok(result,CorrelationFilter.id(req));
    }
    public record Completion(long fencingToken, String status, JsonNode result) {}
    public record Lease(long fencingToken) {}
    @PostMapping("/{runCode}/check")
    public ApiResponse<?> checkLease(@PathVariable UUID runCode,@RequestBody Lease body,@AuthenticationPrincipal Jwt jwt,HttpServletRequest req) {
        actor(jwt);
        if(!enabled || body.fencingToken()<1 || jdbc.queryForObject("SELECT COUNT(*) " + JOINS + ENABLED +
            " AND x.run_code=? AND x.status='RUNNING' AND x.fencing_token=? AND x.lease_owner=? AND x.lease_expires_at>UTC_TIMESTAMP(6)",Long.class,runCode.toString(),body.fencingToken(),jwt.getSubject())!=1L) throw conflict();
        return ApiResponse.ok(Map.of("valid",true),CorrelationFilter.id(req));
    }
    @PostMapping("/{runCode}/complete")
    public ApiResponse<?> complete(@PathVariable UUID runCode,@RequestBody Completion body,@AuthenticationPrincipal Jwt jwt,HttpServletRequest req) {
        actor(jwt);
        if(body.status()==null || !Set.of("SUCCEEDED","FAILED","BLOCKED","AWAITING_APPROVAL").contains(body.status()) || body.result()==null || !body.result().isObject() || body.result().toString().length()>100000 || body.fencingToken()<1)
            throw new BusinessException(BusinessException.Kind.INVALID,"Invalid completion payload");
        String code=runCode.toString();
        String result=tx.execute(st -> {
            var rows=jdbc.queryForList("SELECT x.id,x.status,x.fencing_token,x.lease_owner,r.responsibility_code, (x.lease_expires_at>UTC_TIMESTAMP(6)) AS valid_lease " + JOINS + " AND x.run_code=? FOR UPDATE OF x",code);
            if(rows.isEmpty()) throw conflict();
            var row=rows.getFirst(); long id=((Number)row.get("id")).longValue();
            if(!"RUNNING".equals(row.get("status")) || !jwt.getSubject().equals(row.get("lease_owner")) || ((Number)row.get("fencing_token")).longValue()!=body.fencingToken()) throw conflict();
            String status=body.status();
            if("LIVE_REPLENISHMENT".equals(row.get("responsibility_code")) && !Set.of("SUCCEEDED","FAILED").contains(status)) throw conflict();
            int changed=jdbc.update("UPDATE execution_run SET status=?,finished_at=UTC_TIMESTAMP(6),lease_owner=NULL,lease_expires_at=NULL,error_code=?,outcome_summary=?,version=version+1 WHERE id=? AND status='RUNNING' AND lease_expires_at>UTC_TIMESTAMP(6)",status,"FAILED".equals(status)?"HANDLER_FAILED":null,"Step 116 pilot result: "+status,id);
            if(changed!=1) throw conflict();
            jdbc.update("INSERT INTO execution_checkpoint(run_id,sequence_no,checkpoint_type,state_data) VALUES (?,1,?,?)",id,"PILOT_RESULT",body.result().toString());
            return status;
        });
        AuditLogger.event("employee-runtime.complete",jwt.getSubject(),code,result);
        return ApiResponse.ok(Map.of("status",result),CorrelationFilter.id(req));
    }
    @PostMapping("/{runCode}/approval-observed")
    public ApiResponse<?> approvalObserved(@PathVariable UUID runCode,@RequestBody Completion body,@AuthenticationPrincipal Jwt jwt,HttpServletRequest req) {
        actor(jwt);
        if(!"SUCCEEDED".equals(body.status()) || body.result()==null || !body.result().isObject() || body.result().toString().length()>100000 ||
            !"HUMAN_APPROVED_ISSUED".equals(body.result().path("authorization").asText()) ||
            !"ISSUED".equals(body.result().path("status").asText())) throw new BusinessException(BusinessException.Kind.INVALID,"Invalid approval observation");
        tx.executeWithoutResult(st -> {
            var rows=jdbc.queryForList("SELECT x.id,x.status,x.fencing_token,r.responsibility_code " + JOINS + " AND x.run_code=? FOR UPDATE OF x",runCode.toString());
            if(rows.isEmpty()) throw conflict(); var row=rows.getFirst();
            if(!"AUTONOMOUS_PURCHASE".equals(row.get("responsibility_code")) || !"AWAITING_APPROVAL".equals(row.get("status")) || ((Number)row.get("fencing_token")).longValue()!=body.fencingToken()) throw conflict();
            long id=((Number)row.get("id")).longValue();
            var pending=jdbc.queryForList("SELECT JSON_UNQUOTE(JSON_EXTRACT(state_data,'$.result.approvalRequestId')) AS approval_id,JSON_UNQUOTE(JSON_EXTRACT(state_data,'$.result.poNumber')) AS po_number FROM execution_checkpoint WHERE run_id=? AND sequence_no=1",id);
            if(pending.size()!=1 || pending.getFirst().get("approval_id")==null || pending.getFirst().get("po_number")==null ||
                !pending.getFirst().get("approval_id").toString().equals(body.result().path("approvalRequestId").asText()) ||
                !pending.getFirst().get("po_number").toString().equals(body.result().path("poNumber").asText()) ||
                body.result().path("requiredApprovals").asInt(0)<1 || body.result().path("approvalsReceived").asInt(0)<body.result().path("requiredApprovals").asInt(0)) throw conflict();
            if(jdbc.update("UPDATE execution_run SET status='SUCCEEDED',finished_at=UTC_TIMESTAMP(6),outcome_summary='Human approval observed in procurement service',version=version+1 WHERE id=? AND status='AWAITING_APPROVAL'",id)!=1) throw conflict();
            jdbc.update("INSERT INTO execution_checkpoint(run_id,sequence_no,checkpoint_type,state_data) VALUES (?,2,'APPROVAL_OBSERVED',?)",id,body.result().toString());
        });
        return ApiResponse.ok(Map.of("status","SUCCEEDED"),CorrelationFilter.id(req));
    }

}
