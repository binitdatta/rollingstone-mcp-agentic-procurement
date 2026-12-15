package com.rollingstone.platform.procurement.transaction;

import java.math.BigDecimal;
import java.util.List;

/** Pure deterministic authorization rules. Eligibility is not purchase authorization. */
public final class AuthorityRules {
    private AuthorityRules() {}
    public enum Risk { CLEAR, REVIEW, HIGH, BLOCK }
    public enum Decision { AUTONOMOUS_ELIGIBLE, HUMAN_APPROVAL, BLOCK }
    public record Tier(long quantity, BigDecimal amount) {
        public Tier {
            if (quantity <= 0 || amount == null || amount.signum() <= 0 || amount.scale() > 2)
                throw new IllegalArgumentException("Invalid authority threshold");
        }
        boolean covers(long q, BigDecimal a) { return q <= quantity && a.compareTo(amount) <= 0; }
    }
    public record Policy(String currency, String uom, Tier autonomous, Tier manager, Tier director, boolean executiveAllowed) {
        public Policy {
            if (currency == null || !currency.matches("[A-Z]{3}") || uom == null || !uom.matches("[A-Z0-9]{1,12}") || autonomous == null || manager == null || director == null)
                throw new IllegalArgumentException("Invalid authority policy");
            if (autonomous.quantity >= manager.quantity || manager.quantity >= director.quantity || autonomous.amount.compareTo(manager.amount) >= 0 || manager.amount.compareTo(director.amount) >= 0)
                throw new IllegalArgumentException("Authority tiers must be strictly increasing");
        }
    }
    public record Result(Decision decision, int rank, long aggregateQuantity, BigDecimal aggregateAmount, String reason) {}
    public static final List<String> ROLES = List.of("procurement.approve", "procurement.manager.approve", "procurement.director.approve", "procurement.executive.approve");
    public static Result evaluate(Policy p, String currency, String uom, long quantity, BigDecimal amount, long priorQuantity, BigDecimal priorAmount, Risk risk) {
        if(p == null || !p.currency.equals(currency) || !p.uom.equals(uom) || quantity <= 0 || amount == null || amount.signum() <= 0 || amount.scale()>2 || priorQuantity<0 || priorAmount==null || priorAmount.signum()<0 || priorAmount.scale()>2 || risk==null)
            throw new IllegalArgumentException("Invalid or incompatible authority evidence");
        long total=Math.addExact(quantity,priorQuantity); BigDecimal value=amount.add(priorAmount);
        if(risk==Risk.BLOCK) return new Result(Decision.BLOCK,3,total,value,"RISK_BLOCK");
        int threshold=p.autonomous.covers(total,value)?0:p.manager.covers(total,value)?1:p.director.covers(total,value)?2:3;
        int rank=Math.max(threshold,risk==Risk.HIGH?2:risk==Risk.REVIEW?1:0);
        if(rank==3 && !p.executiveAllowed) return new Result(Decision.BLOCK,rank,total,value,"EXECUTIVE_DISABLED");
        return new Result(rank==0?Decision.AUTONOMOUS_ELIGIBLE:Decision.HUMAN_APPROVAL,rank,total,value,rank>threshold?"RISK_ESCALATION":priorQuantity>0||priorAmount.signum()>0?"AGGREGATE_THRESHOLD":"TRANSACTION_THRESHOLD");
    }
    public static String requiredRole(Result r,String baseline) {
        int floor=ROLES.indexOf(baseline);
        if(floor<0 || r.decision==Decision.BLOCK) throw new IllegalArgumentException("Unknown or blocked approval authority");
        return ROLES.get(Math.max(floor,r.rank));
    }
}
