package com.rollingstone.platform.procurement.transaction;

import java.util.Set;
/** Pure approval lifecycle rules. Exact role membership; no implicit hierarchy. */
public final class ApprovalRules {
    private ApprovalRules() {}
    public enum Action { APPROVE, REJECT, ESCALATE }
    public record Outcome(String status, String role, int approvals) {}
    public static Outcome decide(String requiredRole, Set<String> roles, String actor, String submitter,
                                 String creator, int quorum, int votes, boolean alreadyVoted, Action action) {
        int rank=AuthorityRules.ROLES.indexOf(requiredRole);
        if(rank<0 || roles==null || !roles.contains(requiredRole) || actor==null || actor.isBlank() ||
           actor.equals(submitter) || actor.equals(creator) || quorum<1 || votes<0 || votes>=quorum || alreadyVoted || action==null)
            throw new IllegalArgumentException("Invalid approval authority, quorum or separation of duties");
        return switch(action) {
            case APPROVE -> new Outcome(votes+1==quorum?"APPROVED":"PENDING",requiredRole,votes+1);
            case REJECT -> new Outcome("REJECTED",requiredRole,votes);
            case ESCALATE -> {
                if(votes!=0 || rank==AuthorityRules.ROLES.size()-1) throw new IllegalArgumentException("Escalation requires zero votes and a higher role");
                yield new Outcome("PENDING",AuthorityRules.ROLES.get(rank+1),0);
            }
        };
    }
}
