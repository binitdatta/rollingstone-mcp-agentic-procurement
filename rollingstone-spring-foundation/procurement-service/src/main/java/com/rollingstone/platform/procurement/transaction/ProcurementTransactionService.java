package com.rollingstone.platform.procurement.transaction;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.rollingstone.platform.core.BusinessException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.LocalDate;
import java.util.*;
import java.util.function.Supplier;

@Service
@ConditionalOnProperty(name="rollingstone.procurement.transactions.enabled", havingValue="true")
@Transactional(isolation=Isolation.READ_COMMITTED)
public class ProcurementTransactionService {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final Set<String> allowedActors;
    private final boolean doaEnabled;
    private final boolean issuanceEnabled;
    @Value("${rollingstone.procurement.approvals.enabled:false}") private boolean approvalsEnabled;
    @Value("${rollingstone.procurement.approvals.allowed-humans:}") private String humanActors;
    public ProcurementTransactionService(JdbcTemplate db,ObjectMapper json,
          @Value("${rollingstone.procurement.transactions.allowed-actors:}") String clients,
          @Value("${rollingstone.procurement.doa.enabled:true}") boolean doaEnabled,
          @Value("${rollingstone.procurement.issuance.enabled:false}") boolean issuanceEnabled) {
        this.db=db; this.json=json; this.doaEnabled=doaEnabled; this.issuanceEnabled=issuanceEnabled;
        if (issuanceEnabled) {
            String database=db.queryForObject("SELECT DATABASE()",String.class);
            if(!doaEnabled || database==null || !database.matches("procurement_step113_test_[0-9a-f]{10}"))
                throw new IllegalStateException("Step 113 issuance restricted to isolated acceptance databases");
        }
        this.allowedActors=new HashSet<>();
        for(String value:clients.split(",")) if(!value.isBlank()) {
            if(!value.matches("[A-Za-z0-9._-]{1,100}=[A-Za-z0-9._:-]{1,150}")) throw new IllegalStateException("Invalid transactional actor mapping");
            allowedActors.add(value);
        }
        if (!doaEnabled) {
            String database=db.queryForObject("SELECT DATABASE()",String.class);
            if(database==null || !database.matches("procurement_step(109|110)_test_[0-9a-f]{10}"))
                throw new IllegalStateException("DOA cannot be disabled outside isolated Step 109/110 acceptance databases");
        }
        if (allowedActors.isEmpty()) throw new IllegalStateException("Configure explicit transactional client=subject allowlist");
    }
    public record Draft(String offerCode,int quantity,LocalDate requiredBy,String justification,String decisionReference) {}
    private record Actor(String subject,String client) {}
    private Actor actor(Jwt jwt) {
        // Step 109 supports explicitly allowlisted machine clients only. Never infer a human actor.
        if (jwt==null || !allowedActors.contains(jwt.getClaimAsString("azp")+"="+jwt.getSubject()) || jwt.getSubject()==null ||
            !jwt.getSubject().matches("[A-Za-z0-9._:-]{1,150}")) throw new AccessDeniedException("Transactional client not allowed");
        return new Actor(jwt.getSubject(),jwt.getClaimAsString("azp"));
    }
    private static BusinessException conflict(String message) { return new BusinessException(BusinessException.Kind.CONFLICT,message); }
    private static BusinessException invalid(String message) { return new BusinessException(BusinessException.Kind.INVALID,message); }
    private static String checkedCode(String value,int max) {
        try { return ProcurementRules.code(value,max); } catch(IllegalArgumentException ex) { throw invalid(ex.getMessage()); }
    }
    private static String str(Map<String,Object> row,String key) { return Objects.toString(row.get(key),""); }
    private static long id(Map<String,Object> row,String key) { return ((Number)row.get(key)).longValue(); }
    private static int integer(Map<String,Object> row,String key) { return Math.toIntExact(id(row,key)); }
    private static BigDecimal decimal(Map<String,Object> row,String key) { return new BigDecimal(str(row,key)); }
    private static LocalDate date(Map<String,Object> row,String key) { return LocalDate.parse(str(row,key)); }
    private static boolean yes(Map<String,Object> row,String key) {
        Object v=row.get(key); return Boolean.TRUE.equals(v) || (v instanceof Number n && n.intValue()==1);
    }
    private Map<String,Object> one(String sql,Object... args) {
        var rows=db.queryForList(sql,args); if(rows.size()!=1) throw conflict("Required business reference missing or ambiguous"); return rows.getFirst();
    }
    private Map<String,Object> resource(String sql,Object... args) {
        var rows=db.queryForList(sql,args);
        if(rows.size()!=1) throw new BusinessException(BusinessException.Kind.NOT_FOUND,"Requisition not found");
        return rows.getFirst();
    }
    private void changed(int count) { if(count!=1) throw conflict("Concurrent modification or invalid lifecycle state"); }
    private String serialize(Object value) {
        try { return json.writeValueAsString(value); } catch(Exception ex) { throw new IllegalStateException("JSON serialization failed",ex); }
    }
    private String digest(Object value) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(serialize(value).getBytes(StandardCharsets.UTF_8))); }
        catch(Exception ex) { throw new IllegalStateException("Hash generation failed",ex); }
    }
    private Map<String,Object> decode(String value) {
        try { return json.readerFor(new TypeReference<LinkedHashMap<String,Object>>(){}).with(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS).readValue(value); }
        catch(Exception ex) { throw new IllegalStateException("Stored response is invalid",ex); }
    }
    private LocalDate today() { return db.queryForObject("SELECT UTC_DATE()",LocalDate.class); }
    private static String number(String prefix) { return prefix+UUID.randomUUID().toString().replace("-",""); }
    private Map<String,Object> command(Actor actor,String key,String operation,Object input,String correlation,Supplier<Map<String,Object>> work) {
        checkedCode(key,100); String hash=digest(input);
        // The no-op duplicate UPDATE acquires a row lock; no locking JOIN over read-only tables.
        db.update("INSERT INTO procurement_command(actor_subject,operation,idempotency_key,request_hash,correlation_id) VALUES(?,?,?,?,?) ON DUPLICATE KEY UPDATE idempotency_key=idempotency_key",actor.subject,operation,key,hash,correlation);
        var row=one("SELECT request_hash,response_json FROM procurement_command WHERE actor_subject=? AND operation=? AND idempotency_key=?",actor.subject,operation,key);
        if(!hash.equals(str(row,"request_hash"))) throw conflict("Idempotency key reused with different request");
        if(row.get("response_json")!=null) return decode(str(row,"response_json"));
        var response=work.get();
        changed(db.update("UPDATE procurement_command SET response_json=? WHERE actor_subject=? AND operation=? AND idempotency_key=? AND response_json IS NULL",serialize(response),actor.subject,operation,key));
        return response;
    }
    private void guard(String warehouse,String sku) {
        db.update("INSERT INTO procurement_write_guard(warehouse_code,product_sku) VALUES(?,?) ON DUPLICATE KEY UPDATE product_sku=product_sku",warehouse,sku);
    }
    private Map<String,Object> offer(String code,boolean lock) {
        return one("SELECT offer_code,warehouse_code,product_sku,product_name,uom,supplier_code,supplier_name,supplier_sku,contract_number,currency,unit_price,minimum_qty,order_multiple,max_order_qty,lead_days,valid_from,valid_to,enabled,approved_by,evidence_ref,version FROM procurement_sourcing_offer WHERE offer_code=?"+(lock?" FOR SHARE":""),code);
    }
    private String offerHash(Map<String,Object> offer) {
        // Convert JDBC-specific types to stable textual representations; stable key ordering.
        var canonical=new TreeMap<String,String>(); offer.forEach((k,v)->canonical.put(k,Objects.toString(v,"")));
        return digest(canonical);
    }
    private BigDecimal validateOffer(Map<String,Object> o,int qty,LocalDate required,LocalDate today) {
        if(!yes(o,"enabled") || str(o,"approved_by").isBlank() || str(o,"evidence_ref").isBlank()) throw conflict("Sourcing offer not approved or enabled");
        try {
            ProcurementRules.quantity(qty,integer(o,"minimum_qty"),integer(o,"order_multiple"),integer(o,"max_order_qty"));
            ProcurementRules.delivery(today,required,date(o,"valid_from"),date(o,"valid_to"),integer(o,"lead_days"));
            return ProcurementRules.amount(qty,decimal(o,"unit_price"));
        } catch(IllegalArgumentException ex) { throw conflict(ex.getMessage()); }
    }
    private void noDuplicate(String warehouse,String sku,long own) {
        Long count=db.queryForObject("""
            SELECT COUNT(*) FROM purchase_requisition r JOIN purchase_requisition_line l ON l.requisition_id=r.id
            WHERE r.warehouse_code=? AND l.product_sku=? AND r.id<>? AND r.status IN ('DRAFT','SUBMITTED')
            """,Long.class,warehouse,sku,own);
        Long orders=db.queryForObject("""
            SELECT COUNT(*) FROM purchase_order p JOIN purchase_order_line l ON l.purchase_order_id=p.id
            WHERE p.warehouse_code=? AND l.product_sku=? AND p.status IN ('DRAFT','PENDING_APPROVAL','APPROVED')
            """,Long.class,warehouse,sku);
        if(count==null || orders==null || count>0 || orders>0) throw conflict("Existing active procurement for warehouse and SKU");
        if(issuanceEnabled && db.queryForObject("SELECT COUNT(*) FROM purchase_order p JOIN purchase_order_line l ON l.purchase_order_id=p.id WHERE p.warehouse_code=? AND l.product_sku=? AND p.status IN ('ISSUED','PARTIALLY_RECEIVED') AND l.ordered_qty>l.received_qty",Long.class,warehouse,sku)>0)
            throw conflict("Outstanding issued procurement exists; reassess after receipt");
    }
    private void audit(Actor a,String operation,String resource,String before,String after,String key,String correlation,Map<String,Object> evidence) {
        changed(db.update("INSERT INTO procurement_transaction_audit(actor_subject,authorized_client,operation,resource_ref,previous_status,new_status,correlation_id,idempotency_key,evidence,created_at) VALUES(?,?,?,?,?,?,?,?,?,UTC_TIMESTAMP(6))",a.subject,a.client,operation,resource,before,after,correlation,key,serialize(evidence)));
    }
    private Map<String,Object> req(String number,Actor a) {
        return resource("SELECT id,requisition_number,warehouse_code,status,required_by,requested_by,version,justification FROM purchase_requisition WHERE requisition_number=? AND requested_by=? AND requester_type='AI'",number,a.subject);
    }
    private Map<String,Object> line(long req) {
        return one("SELECT id,product_sku,product_name,uom,requested_qty,estimated_unit_price,estimated_amount FROM purchase_requisition_line WHERE requisition_id=?",req);
    }
    private void reqState(Map<String,Object> r,String target,String expected) {
        if(!expected.equals(str(r,"status"))) throw conflict("Requisition is not in the required state");
        changed(db.update("UPDATE purchase_requisition SET status=?,version=version+1,updated_at=UTC_TIMESTAMP(6) WHERE id=? AND version=? AND status=?",target,id(r,"id"),id(r,"version"),expected));
    }
    private Map<String,Object> budget(String warehouse,String currency,LocalDate today) {
        return one("SELECT id FROM procurement_budget WHERE warehouse_code=? AND currency=? AND status='OPEN' AND ? BETWEEN period_start AND period_end",warehouse,currency,today);
    }
    private void lockBudget(long budgetId) {
        // Actual budget row X-lock via version update, not a configuration-table SELECT FOR UPDATE.
        changed(db.update("UPDATE procurement_budget SET version=version+1 WHERE id=?",budgetId));
    }
    @PreAuthorize("hasAuthority('ROLE_procurement.draft')")
    public Map<String,Object> draft(Jwt jwt,String key,Draft input,String correlation) {
        Actor a=actor(jwt);
        return command(a,key,"DRAFT",input,correlation,()->{
            var first=offer(input.offerCode,false); guard(str(first,"warehouse_code"),str(first,"product_sku"));
            var o=offer(input.offerCode,true);
            if(!offerHash(first).equals(offerHash(o))) throw conflict("Sourcing offer changed; retry assessment");
            BigDecimal amount=validateOffer(o,input.quantity,input.requiredBy,today());
            noDuplicate(str(o,"warehouse_code"),str(o,"product_sku"),0);
            String number=number("PR-");
            changed(db.update("INSERT INTO purchase_requisition(requisition_number,warehouse_code,status,priority,requested_by,requester_type,justification,required_by,created_at,updated_at,correlation_id) VALUES(?,?,'DRAFT','NORMAL',?,'AI',?,?,UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),?)",number,str(o,"warehouse_code"),a.subject,input.justification,input.requiredBy,correlation));
            long rid=id(req(number,a),"id");
            changed(db.update("INSERT INTO purchase_requisition_line(requisition_id,line_number,product_sku,product_name,uom,requested_qty,estimated_unit_price) VALUES(?,1,?,?,?,?,?)",rid,str(o,"product_sku"),str(o,"product_name"),str(o,"uom"),input.quantity,decimal(o,"unit_price")));
            changed(db.update("INSERT INTO procurement_requisition_source(requisition_id,offer_code,offer_hash,decision_reference) VALUES(?,?,?,?)",rid,input.offerCode,offerHash(o),input.decisionReference));
            var result=new LinkedHashMap<String,Object>(); result.put("requisitionNumber",number);result.put("status","DRAFT");result.put("quantity",input.quantity);result.put("estimatedAmount",amount);result.put("currency",str(o,"currency"));result.put("offerCode",input.offerCode);result.put("decisionReference",input.decisionReference);result.put("authorization","NOT_AUTHORIZED");result.put("correlationId",correlation);
            audit(a,"DRAFT",number,null,"DRAFT",key,correlation,result); return result;
        });
    }
    private record AuthorityEvaluation(long policyId, int version, AuthorityRules.Result result, String role, Map<String,Object> evidence) {}
    private AuthorityEvaluation authority(Actor actor, Map<String,Object> offer, int qty, BigDecimal amount, String baseRole, LocalDate day) {
        // Actor-wide serialization, independent of warehouse/SKU and idempotency key.
        var p=one("SELECT * FROM procurement_doa_policy WHERE actor_subject=? AND enabled=1 AND effective_from<=? AND (effective_to IS NULL OR effective_to>=?) FOR SHARE",actor.subject,day,day);
        if(str(p,"approved_by").isBlank() || str(p,"evidence_ref").isBlank()) throw conflict("Unapproved authority policy");
        String currency=str(offer,"currency"),uom=str(offer,"uom");
        // Include every submitted order in the preceding 24h, even if subsequently cancelled,
        // plus older unclosed exposure. Count full quantities for partially received orders conservatively.
        var exposure=db.queryForList("""
            SELECT p.currency,l.uom,COALESCE(SUM(l.ordered_qty),0) AS qty,COALESCE(SUM(l.line_amount),0) AS amount
            FROM purchase_order p JOIN purchase_order_line l ON l.purchase_order_id=p.id
            WHERE BINARY p.created_by=? AND p.creator_type='AI' AND p.status<>'DRAFT'
              AND (p.created_at>=UTC_TIMESTAMP(6)-INTERVAL 24 HOUR OR p.status IN ('PENDING_APPROVAL','APPROVED','ISSUED','PARTIALLY_RECEIVED'))
            GROUP BY p.currency,l.uom
            """,actor.subject);
        long priorQty=0; BigDecimal priorAmount=BigDecimal.ZERO.setScale(2);
        try {
            for(var row:exposure) {
                if(!currency.equals(str(row,"currency")) || !uom.equals(str(row,"uom"))) throw conflict("Mixed currency or UOM exposure requires review before submission");
                priorQty=Math.addExact(priorQty,decimal(row,"qty").longValueExact());
                priorAmount=priorAmount.add(decimal(row,"amount"));
            }
            var policy=new AuthorityRules.Policy(str(p,"currency"),str(p,"uom"),
                new AuthorityRules.Tier(id(p,"autonomous_qty"),decimal(p,"autonomous_amount")),
                new AuthorityRules.Tier(id(p,"manager_qty"),decimal(p,"manager_amount")),
                new AuthorityRules.Tier(id(p,"director_qty"),decimal(p,"director_amount")),yes(p,"executive_allowed"));
            var risks=db.queryForList("SELECT risk,offer_version,valid_until,reviewed_by,evidence_ref FROM procurement_doa_risk WHERE offer_code=? FOR SHARE",str(offer,"offer_code"));
            var risk=AuthorityRules.Risk.REVIEW;
            Map<String,Object> riskEvidence=Map.of("status","MISSING_OR_STALE","risk","REVIEW");
            if(risks.size()==1) {
                var record=risks.getFirst();
                var valid=db.queryForObject("SELECT COUNT(*) FROM procurement_doa_risk WHERE offer_code=? AND offer_version=? AND valid_until>UTC_TIMESTAMP(6)",Long.class,str(offer,"offer_code"),id(offer,"version"));
                // A recorded HIGH/BLOCK cannot be downgraded merely by expiring.
                if(Set.of("BLOCK","HIGH").contains(str(record,"risk")) || (valid!=null && valid==1 && !str(record,"reviewed_by").isBlank() && !str(record,"evidence_ref").isBlank())) {
                    risk=AuthorityRules.Risk.valueOf(str(record,"risk"));
                    riskEvidence=new TreeMap<>(); for(var entry:record.entrySet()) riskEvidence.put(entry.getKey(),Objects.toString(entry.getValue(),""));
                }
            }
            var evaluated=AuthorityRules.evaluate(policy,currency,uom,qty,amount,priorQty,priorAmount,risk);
            if(evaluated.decision()==AuthorityRules.Decision.BLOCK) throw conflict("DOA blocked: "+evaluated.reason());
            String role=AuthorityRules.requiredRole(evaluated,baseRole);
            Map<String,Object> evidence=new LinkedHashMap<>();
            var snapshot=new TreeMap<String,String>();p.forEach((k,v)->snapshot.put(k,Objects.toString(v,"")));
            evidence.put("policy",snapshot);evidence.put("riskEvidence",riskEvidence);evidence.put("offerCode",str(offer,"offer_code"));evidence.put("offerVersion",id(offer,"version"));
            evidence.put("currency",currency);evidence.put("uom",uom);evidence.put("quantity",qty);evidence.put("amount",amount);
            evidence.put("priorQuantity",priorQty);evidence.put("priorAmount",priorAmount);evidence.put("aggregateQuantity",evaluated.aggregateQuantity());evidence.put("aggregateAmount",evaluated.aggregateAmount());
            evidence.put("decision",evaluated.decision().name());evidence.put("reason",evaluated.reason());evidence.put("baseRole",baseRole);evidence.put("requiredRole",role);
            evidence.put("authorization","NOT_AUTHORIZED");evidence.put("exposureRule","ROLLING_24H_PLUS_OLDER_OPEN_FULL_QUANTITY");
            return new AuthorityEvaluation(id(p,"id"),integer(p,"policy_version"),evaluated,role,evidence);
        } catch(IllegalArgumentException | ArithmeticException ex) { throw conflict("Invalid authority evidence or thresholds"); }
    }
    @PreAuthorize("hasAuthority('ROLE_procurement.submit')")
    public Map<String,Object> submit(Jwt jwt,String key,String number,String correlation) {
        Actor a=actor(jwt);checkedCode(number,40);
        return command(a,key,"SUBMIT",number,correlation,()->{
            var initial=req(number,a);var initialLine=line(id(initial,"id"));guard(str(initial,"warehouse_code"),str(initialLine,"product_sku"));
            var r=req(number,a); long rid=id(r,"id");var l=line(rid);
            reqState(r,"CONVERTED","DRAFT");
            noDuplicate(str(r,"warehouse_code"),str(l,"product_sku"),rid);
            var source=one("SELECT offer_code,offer_hash,decision_reference FROM procurement_requisition_source WHERE requisition_id=?",rid);
            var o=offer(str(source,"offer_code"),true);
            if(!str(source,"offer_hash").equals(offerHash(o)) || !str(r,"warehouse_code").equals(str(o,"warehouse_code")) ||
               !str(l,"product_sku").equals(str(o,"product_sku")) || !str(l,"uom").equals(str(o,"uom")) || decimal(l,"estimated_unit_price").compareTo(decimal(o,"unit_price"))!=0)
               throw conflict("Approved sourcing evidence changed; create a new draft");
            LocalDate day=today(),required=date(r,"required_by"); int qty=integer(l,"requested_qty");
            BigDecimal amount=validateOffer(o,qty,required,day);
            if(amount.compareTo(decimal(l,"estimated_amount"))!=0) throw conflict("Requisition amount mismatch");
            String warehouse=str(r,"warehouse_code"),currency=str(o,"currency");
            if(doaEnabled) db.update("INSERT INTO procurement_doa_guard(actor_subject) VALUES(?) ON DUPLICATE KEY UPDATE actor_subject=actor_subject",a.subject);
            long bid=id(budget(warehouse,currency,day),"id");lockBudget(bid);
            if(bid!=id(budget(warehouse,currency,day),"id")) throw conflict("Budget changed");
            var available=decimal(one("SELECT available_amount FROM v_procurement_budget_availability WHERE id=?",bid),"available_amount");
            try { ProcurementRules.sufficient(available,amount); } catch(IllegalArgumentException ex) { throw conflict(ex.getMessage()); }
            var policy=one("SELECT id,required_role,required_approvals,prohibit_self_approval FROM approval_policy WHERE currency=? AND enabled=1 AND effective_from<=? AND (effective_to IS NULL OR effective_to>=?) AND min_amount<=? AND (max_amount IS NULL OR max_amount>?) FOR SHARE",currency,day,day,amount,amount);
            if(!yes(policy,"prohibit_self_approval") || integer(policy,"required_approvals")<1 || str(policy,"required_role").isBlank()) throw conflict("Unsafe approval policy");
            AuthorityEvaluation evaluation=doaEnabled?authority(a,o,qty,amount,str(policy,"required_role"),day):null;
            String effectiveRole=evaluation==null?str(policy,"required_role"):evaluation.role();
            String po=number("PO-");
            changed(db.update("INSERT INTO purchase_order(po_number,requisition_id,budget_id,supplier_code,supplier_name,contract_number,warehouse_code,currency,status,created_by,creator_type,business_justification,order_date,expected_delivery_date,created_at,updated_at,correlation_id,idempotency_key) VALUES(?,?,?,?,?,?,?,?,'PENDING_APPROVAL',?,'AI',?,?,?,UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),?,?)",po,rid,bid,str(o,"supplier_code"),str(o,"supplier_name"),str(o,"contract_number"),warehouse,currency,a.subject,str(r,"justification"),day,required,correlation,digest(List.of(a.subject,"SUBMIT",key))));
            long pid=id(one("SELECT id FROM purchase_order WHERE po_number=?",po),"id");
            changed(db.update("INSERT INTO purchase_order_line(purchase_order_id,requisition_id,requisition_line_id,line_number,product_sku,supplier_sku,product_name,uom,ordered_qty,unit_price) VALUES(?,?,?,1,?,?,?,?,?,?)",pid,rid,id(l,"id"),str(o,"product_sku"),str(o,"supplier_sku"),str(o,"product_name"),str(o,"uom"),qty,decimal(o,"unit_price")));
            // No human approval record is fabricated for autonomous issuance.
            List<Map<String,Object>> grants=List.of();
            if(issuanceEnabled && approvalsEnabled && evaluation!=null && evaluation.result().decision()==AuthorityRules.Decision.AUTONOMOUS_ELIGIBLE
                    && "procurement.approve".equals(effectiveRole) && integer(policy,"required_approvals")==1) {
                grants=db.queryForList("SELECT id,approved_by,evidence_ref FROM procurement_issuance_grant WHERE doa_policy_id=? AND doa_policy_version=? AND approval_policy_id=? AND offer_code=? AND offer_version=? AND enabled=1 AND valid_until>UTC_TIMESTAMP(6) AND approved_by<>'' AND evidence_ref<>'' FOR SHARE",evaluation.policyId(),evaluation.version(),id(policy,"id"),str(o,"offer_code"),id(o,"version"));
            }
            if(IssuanceRules.autonomous(issuanceEnabled,approvalsEnabled,evaluation==null?null:evaluation.result().decision(),effectiveRole,integer(policy,"required_approvals"),grants.size())) {
                changed(db.update("INSERT INTO procurement_doa_evaluation(purchase_order_id,policy_id,policy_version,actor_subject,correlation_id,decision,required_role,evidence,evaluated_at) VALUES(?,?,?,?,?,?,?,?,UTC_TIMESTAMP(6))",pid,evaluation.policyId(),evaluation.version(),a.subject,correlation,evaluation.result().decision().name(),effectiveRole,serialize(evaluation.evidence())));
                var grant=grants.getFirst();
                var issued=new LinkedHashMap<String,Object>();issued.put("requisitionNumber",number);issued.put("poNumber",po);issued.put("status","ISSUED");issued.put("authorization","AUTONOMOUS_ISSUED");issued.put("doaDecision",evaluation.result().decision().name());issued.put("doaEvidence",evaluation.evidence());issued.put("committedAmount",amount);issued.put("currency",currency);issued.put("correlationId",correlation);issued.put("grantId",id(grant,"id"));issued.put("grantEvidence",str(grant,"evidence_ref"));issued.put("grantApprovedBy",str(grant,"approved_by"));
                history(pid,null,"PENDING_APPROVAL",a,"Submission evaluated for delegated issuance",correlation);
                issue(pid,"PENDING_APPROVAL",a,"AI","AUTONOMOUS",issued,correlation);
                audit(a,"SUBMIT",number,"DRAFT","ISSUED",key,correlation,issued);return issued;
            }
            changed(db.update("INSERT INTO approval_request(purchase_order_id,policy_id,request_round,status,submitted_by,submitted_at,amount_snapshot,required_role_snapshot,required_approvals_snapshot,prohibit_self_approval_snapshot) VALUES(?,?,1,'PENDING',?,UTC_TIMESTAMP(6),?,?,?,TRUE)",pid,id(policy,"id"),a.subject,amount,effectiveRole,integer(policy,"required_approvals")));
            long approval=id(one("SELECT id FROM approval_request WHERE purchase_order_id=? AND request_round=1",pid),"id");
            history(pid,null,"PENDING_APPROVAL",a,"Submitted for human approval",correlation);
            var result=new LinkedHashMap<String,Object>();result.put("requisitionNumber",number);result.put("poNumber",po);result.put("status","PENDING_APPROVAL");result.put("approvalRequestId",approval);result.put("reservedAmount",amount);result.put("currency",currency);result.put("requiredRole",effectiveRole);result.put("requiredApprovals",integer(policy,"required_approvals"));result.put("authorization","NOT_AUTHORIZED");result.put("correlationId",correlation);
            if(evaluation!=null) {
                changed(db.update("INSERT INTO procurement_doa_evaluation(purchase_order_id,policy_id,policy_version,actor_subject,correlation_id,decision,required_role,evidence,evaluated_at) VALUES(?,?,?,?,?,?,?,?,UTC_TIMESTAMP(6))",pid,evaluation.policyId(),evaluation.version(),a.subject,correlation,evaluation.result().decision().name(),effectiveRole,serialize(evaluation.evidence())));
                result.put("doaDecision",evaluation.result().decision().name());result.put("doaEvidence",evaluation.evidence());
            }
            if(approvalsEnabled) approvalEvent(approval,"APPROVAL_REQUESTED",correlation,result);
            audit(a,"SUBMIT",number,"DRAFT","PENDING_APPROVAL",key,correlation,result); return result;
        });
    }
    private void issue(long pid,String previous,Actor a,String actorType,String mode,Map<String,Object> evidence,String correlation) {
        changed(db.update("UPDATE purchase_order SET status='ISSUED',issued_at=UTC_TIMESTAMP(6),version=version+1,updated_at=UTC_TIMESTAMP(6) WHERE id=? AND status=? AND issued_at IS NULL",pid,previous));
        changed(db.update("INSERT INTO purchase_order_status_history(purchase_order_id,previous_status,new_status,changed_by,actor_type,reason,changed_at,correlation_id) VALUES(?,?,'ISSUED',?,?,?,UTC_TIMESTAMP(6),?)",pid,previous,a.subject,actorType,mode+" authorized internal issuance",correlation));
        changed(db.update("INSERT INTO procurement_issuance_outbox(purchase_order_id,event_id,authorization_mode,actor_subject,correlation_id,payload,created_at) VALUES(?,?,?,?,?,?,UTC_TIMESTAMP(6))",pid,UUID.randomUUID().toString(),mode,a.subject,correlation,serialize(evidence)));
    }
    private void history(long pid,String previous,String next,Actor a,String reason,String correlation) {
        changed(db.update("INSERT INTO purchase_order_status_history(purchase_order_id,previous_status,new_status,changed_by,actor_type,reason,changed_at,correlation_id) VALUES(?,?,?,?,'AI',?,UTC_TIMESTAMP(6),?)",pid,previous,next,a.subject,reason,correlation));
    }
    @PreAuthorize("hasAuthority('ROLE_procurement.submit')")
    public Map<String,Object> cancel(Jwt jwt,String key,String number,String correlation) {
        Actor a=actor(jwt);checkedCode(number,40);
        return command(a,key,"CANCEL",number,correlation,()->{
            var initial=req(number,a);var initialLine=line(id(initial,"id"));guard(str(initial,"warehouse_code"),str(initialLine,"product_sku"));
            var r=req(number,a);long rid=id(r,"id"); String previous=str(r,"status");
            // Only Step-109-owned requisitions may be cancelled here.
            one("SELECT requisition_id FROM procurement_requisition_source WHERE requisition_id=?",rid);
            var result=new LinkedHashMap<String,Object>();result.put("requisitionNumber",number);result.put("status","CANCELLED");result.put("authorization","NOT_AUTHORIZED");result.put("correlationId",correlation);
            if(previous.equals("DRAFT")) {reqState(r,"CANCELLED","DRAFT");result.put("releasedAmount",BigDecimal.ZERO.setScale(2));}
            else if(previous.equals("CONVERTED")) {
                var p=one("SELECT id,po_number,budget_id,status,version FROM purchase_order WHERE requisition_id=?",rid);
                if(!"PENDING_APPROVAL".equals(str(p,"status"))) throw conflict("Only pending approval orders may be cancelled");
                long pid=id(p,"id");lockBudget(id(p,"budget_id"));
                var approval=one("SELECT id,amount_snapshot FROM approval_request WHERE purchase_order_id=? AND status='PENDING' AND request_round=1",pid);
                reqState(r,"CANCELLED","CONVERTED");
                changed(db.update("UPDATE purchase_order SET status='CANCELLED',version=version+1,updated_at=UTC_TIMESTAMP(6) WHERE id=? AND status='PENDING_APPROVAL' AND version=?",pid,id(p,"version")));
                changed(db.update("UPDATE approval_request SET status='CANCELLED',decided_at=UTC_TIMESTAMP(6) WHERE id=? AND status='PENDING'",id(approval,"id")));
                history(pid,"PENDING_APPROVAL","CANCELLED",a,"Cancelled before approval",correlation);
                result.put("poNumber",str(p,"po_number"));result.put("releasedAmount",decimal(approval,"amount_snapshot"));
                if(approvalsEnabled) approvalEvent(id(approval,"id"),"APPROVAL_CANCELLED",correlation,result);
            } else throw conflict("Requisition cannot be cancelled from current state");
            audit(a,"CANCEL",number,previous,"CANCELLED",key,correlation,result);return result;
        });
    }

    private Actor human(Jwt jwt) {
        if(!approvalsEnabled || !doaEnabled || jwt==null || jwt.getSubject()==null ||
           !jwt.getSubject().matches("[A-Za-z0-9._:-]{1,150}") ||
           jwt.getClaimAsString("preferred_username")==null ||
           jwt.getClaimAsString("preferred_username").startsWith("service-account-") ||
           !Arrays.asList(humanActors.split(",")).contains(jwt.getClaimAsString("azp")+"="+jwt.getSubject()) ||
           allowedActors.stream().anyMatch(v->v.endsWith("="+jwt.getSubject())))
            throw new AccessDeniedException("Explicit human actor required");
        return new Actor(jwt.getSubject(),jwt.getClaimAsString("azp"));
    }
    private Set<String> humanRoles(Jwt jwt) {
        Map<String,Object> realm=jwt.getClaimAsMap("realm_access");
        Set<String> roles=new HashSet<>();
        if(realm!=null && realm.get("roles") instanceof Collection<?> c)
            for(Object r:c) if(r instanceof String role) roles.add(role);
        return roles;
    }
    private String effectiveRole(Map<String,Object> ar) {
        var rows=db.queryForList("SELECT next_role FROM procurement_approval_escalation WHERE approval_request_id=? ORDER BY id DESC LIMIT 1",id(ar,"id"));
        return rows.isEmpty()?str(ar,"required_role_snapshot"):str(rows.getFirst(),"next_role");
    }
    private void approvalEvent(long request,String type,String correlation,Map<String,Object> data) {
        changed(db.update("INSERT INTO procurement_approval_outbox(event_id,approval_request_id,event_type,payload,correlation_id,created_at) VALUES(?,?,?,?,?,UTC_TIMESTAMP(6))",UUID.randomUUID().toString(),request,type,serialize(data),correlation));
    }
    @PreAuthorize("hasAnyAuthority('ROLE_procurement.approve','ROLE_procurement.manager.approve','ROLE_procurement.director.approve','ROLE_procurement.executive.approve')")
    public List<Map<String,Object>> approvalInbox(Jwt jwt) {
        Actor a=human(jwt); Set<String> roles=humanRoles(jwt);
        var rows=db.queryForList("""
            SELECT a.id,a.purchase_order_id,a.required_role_snapshot,a.required_approvals_snapshot,a.amount_snapshot,
                   a.submitted_at,p.po_number,p.currency,p.warehouse_code,p.supplier_code,p.business_justification
            FROM approval_request a JOIN purchase_order p ON p.id=a.purchase_order_id
            WHERE a.status='PENDING' AND p.status='PENDING_APPROVAL'
              AND BINARY a.submitted_by<>? AND BINARY p.created_by<>?
            ORDER BY a.id LIMIT 200
            """,a.subject,a.subject);
        List<Map<String,Object>> result=new ArrayList<>();
        for(var row:rows) {
            String role=effectiveRole(row);
            if(roles.contains(role)) {row.put("effectiveRole",role);row.put("approvalsReceived",db.queryForObject("SELECT COUNT(*) FROM approval_history WHERE approval_request_id=? AND decision='APPROVED'",Long.class,id(row,"id")));result.add(row);}
        }
        return result;
    }
    @PreAuthorize("hasAnyAuthority('ROLE_procurement.approve','ROLE_procurement.manager.approve','ROLE_procurement.director.approve','ROLE_procurement.executive.approve')")
    public Map<String,Object> decideApproval(Jwt jwt,long requestId,String key,String action,String comment,String correlation) {
        Actor a=human(jwt); Set<String> roles=humanRoles(jwt);
        if(requestId<=0) throw invalid("Invalid approval request");
        final ApprovalRules.Action operation; final String reason;
        try {operation=ApprovalRules.Action.valueOf(action);reason=ProcurementRules.text(comment,1000);}catch(RuntimeException ex){throw invalid("Invalid approval decision or comment");}
        return command(a,key,"HUMAN_APPROVAL",List.of(requestId,action,reason),correlation,()->{
            var initial=one("SELECT p.budget_id FROM approval_request ar JOIN purchase_order p ON p.id=ar.purchase_order_id WHERE ar.id=?",requestId);
            lockBudget(id(initial,"budget_id")); // same serialization boundary as submission and cancellation
            var ar=one("SELECT * FROM approval_request WHERE id=?",requestId);
            var p=one("SELECT * FROM purchase_order WHERE id=?",id(ar,"purchase_order_id"));
            if(!"PENDING".equals(str(ar,"status")) || !"PENDING_APPROVAL".equals(str(p,"status")) || !yes(ar,"prohibit_self_approval_snapshot")) throw conflict("Approval is not pending or policy is unsafe");
            if(id(p,"budget_id")!=id(initial,"budget_id")) throw conflict("Budget changed");
            if(!roles.contains(effectiveRole(ar)) || a.subject.equals(str(ar,"submitted_by")) || a.subject.equals(str(p,"created_by"))) throw new AccessDeniedException("Required approval role and separation of duties");
            int votes=db.queryForObject("SELECT COUNT(*) FROM approval_history WHERE approval_request_id=? AND decision='APPROVED'",Integer.class,requestId);
            boolean voted=db.queryForObject("SELECT COUNT(*) FROM approval_history WHERE approval_request_id=? AND BINARY decided_by=?",Long.class,requestId,a.subject)>0;
            String role=effectiveRole(ar);
            final ApprovalRules.Outcome outcome;
            try {outcome=ApprovalRules.decide(role,roles,a.subject,str(ar,"submitted_by"),str(p,"created_by"),integer(ar,"required_approvals_snapshot"),votes,voted,operation);}
            catch(IllegalArgumentException ex){throw conflict(ex.getMessage());}
            long pid=id(p,"id");
            BigDecimal amount=decimal(ar,"amount_snapshot");
            if(amount.signum()<=0 || amount.compareTo(decimal(one("SELECT order_amount FROM v_purchase_order_summary WHERE id=?",pid),"order_amount"))!=0) throw conflict("Approval amount changed");
            if(operation==ApprovalRules.Action.APPROVE) {
                var b=one("SELECT status,available_amount,period_start,period_end FROM v_procurement_budget_availability WHERE id=?",id(p,"budget_id"));
                if(!"OPEN".equals(str(b,"status")) || decimal(b,"available_amount").signum()<0 || today().isBefore(date(b,"period_start")) || today().isAfter(date(b,"period_end"))) throw conflict("Budget unavailable for approval");
                // The original authority snapshot is immutable; a revoked or superseded policy requires a fresh submission.
                var eval=one("SELECT policy_id,policy_version,actor_subject FROM procurement_doa_evaluation WHERE purchase_order_id=?",pid);
                var currentPolicy=one("SELECT id,policy_version FROM procurement_doa_policy WHERE actor_subject=? AND enabled=1 AND effective_from<=UTC_DATE() AND (effective_to IS NULL OR effective_to>=UTC_DATE()) FOR SHARE",str(eval,"actor_subject"));
                if(id(currentPolicy,"id")!=id(eval,"policy_id") || id(currentPolicy,"policy_version")!=id(eval,"policy_version")) throw conflict("Authority policy changed; cancel and reassess");
                // Do not approve if the curated sourcing evidence has changed since the draft.
                var source=one("SELECT offer_code,offer_hash FROM procurement_requisition_source WHERE requisition_id=?",id(p,"requisition_id"));
                var offer=offer(str(source,"offer_code"),true);
                if(!str(source,"offer_hash").equals(offerHash(offer))) throw conflict("Sourcing changed; cancel and reassess");
                // Risk may be elevated after submission. A changed prohibition must block approval.
                var poLine=one("SELECT ordered_qty FROM purchase_order_line WHERE purchase_order_id=?",pid);
                if(validateOffer(offer,integer(poLine,"ordered_qty"),date(p,"expected_delivery_date"),today()).compareTo(amount)!=0) throw conflict("Offer amount changed");
                var riskRows=db.queryForList("SELECT risk,offer_version,valid_until FROM procurement_doa_risk WHERE offer_code=? FOR SHARE",str(source,"offer_code"));
                Long clear=db.queryForObject("SELECT COUNT(*) FROM procurement_doa_risk WHERE offer_code=? AND offer_version=? AND risk='CLEAR' AND valid_until>UTC_TIMESTAMP(6) AND reviewed_by<>'' AND evidence_ref<>''",Long.class,str(source,"offer_code"),id(offer,"version"));
                if((clear==null || clear!=1) && AuthorityRules.ROLES.indexOf(role)<1) throw conflict("Escalate to manager before approval");
                if(riskRows.stream().anyMatch(x->"BLOCK".equals(str(x,"risk")))) throw conflict("Sourcing risk prohibits approval");
                if(riskRows.stream().anyMatch(x->"HIGH".equals(str(x,"risk"))) && AuthorityRules.ROLES.indexOf(role)<2) throw conflict("Escalate to director before approval");
            }
            String next=outcome.status();
            if(operation==ApprovalRules.Action.ESCALATE) {
                changed(db.update("INSERT INTO procurement_approval_escalation(approval_request_id,previous_role,next_role,actor_subject,comment_text,correlation_id,created_at) VALUES(?,?,?,?,?,?,UTC_TIMESTAMP(6))",requestId,role,outcome.role(),a.subject,reason,correlation));
            } else {
                changed(db.update("INSERT INTO approval_history(approval_request_id,decision,decided_by,actor_type,decision_comment,decided_at,correlation_id) VALUES(?,?,?,'HUMAN',?,UTC_TIMESTAMP(6),?)",requestId,operation==ApprovalRules.Action.APPROVE?"APPROVED":"REJECTED",a.subject,reason,correlation));
            }
            if(!"PENDING".equals(next)) {
                changed(db.update("UPDATE approval_request SET status=?,decided_at=UTC_TIMESTAMP(6) WHERE id=? AND status='PENDING'",next,requestId));
                changed(db.update("UPDATE purchase_order SET status=?,version=version+1,updated_at=UTC_TIMESTAMP(6) WHERE id=? AND status='PENDING_APPROVAL' AND version=?",next,pid,id(p,"version")));
                changed(db.update("INSERT INTO purchase_order_status_history(purchase_order_id,previous_status,new_status,changed_by,actor_type,reason,changed_at,correlation_id) VALUES(?,'PENDING_APPROVAL',?,?,'HUMAN',?,UTC_TIMESTAMP(6),?)",pid,next,a.subject,reason,correlation));
            }
            var result=new LinkedHashMap<String,Object>();result.put("approvalRequestId",requestId);result.put("poNumber",str(p,"po_number"));result.put("status",next);result.put("requiredRole",outcome.role());result.put("approvalsReceived",outcome.approvals());result.put("requiredApprovals",integer(ar,"required_approvals_snapshot"));result.put("amount",amount);result.put("currency",str(p,"currency"));result.put("authorization","APPROVED".equals(next)?"HUMAN_APPROVED_NOT_ISSUED":"NOT_AUTHORIZED");result.put("correlationId",correlation);
            result.put("comment",reason);result.put("actorSubject",a.subject);result.put("decision",action);
            if(issuanceEnabled && "APPROVED".equals(next)) {
                result.put("status","ISSUED");result.put("authorization","HUMAN_APPROVED_ISSUED");
                issue(pid,"APPROVED",a,"HUMAN","HUMAN_QUORUM",result,correlation);
            }
            approvalEvent(requestId,operation==ApprovalRules.Action.ESCALATE?"APPROVAL_ESCALATED":"APPROVED".equals(next)?"APPROVAL_COMPLETED":"REJECTED".equals(next)?"APPROVAL_REJECTED":"APPROVAL_VOTE_RECORDED",correlation,result);
            audit(a,"HUMAN_APPROVAL",str(p,"po_number"),"PENDING",str(result,"status"),key,correlation,result);
            return result;
        });
    }
}
