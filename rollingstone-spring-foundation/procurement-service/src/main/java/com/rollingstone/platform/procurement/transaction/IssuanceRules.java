package com.rollingstone.platform.procurement.transaction;

/** Eligibility alone is not authorization. Only an explicit, current, matching grant may waive
 * the lowest baseline single-human approval. All higher roles or quorums remain mandatory. */
public final class IssuanceRules {
    private IssuanceRules() {}
    public static boolean autonomous(boolean issuanceEnabled, boolean approvalsEnabled,
            AuthorityRules.Decision decision, String requiredRole, int requiredApprovals, int matchingGrants) {
        return issuanceEnabled && approvalsEnabled && decision==AuthorityRules.Decision.AUTONOMOUS_ELIGIBLE
            && "procurement.approve".equals(requiredRole) && requiredApprovals==1 && matchingGrants==1;
    }
}
